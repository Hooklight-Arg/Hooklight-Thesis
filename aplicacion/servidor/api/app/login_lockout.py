"""Bloqueo temporal y escalonado por cuenta ante intentos fallidos de ingreso.

Complementa el freno por IP (rate_limit): protege la CUENTA aunque el atacante cambie de IP.
Cada 5 intentos fallidos sobre la misma cuenta la bloquea por 3, luego 5, 10 y 15 minutos.
El bloqueo es temporal (nunca permanente, para no habilitar un DoS): vence solo y el ingreso
correcto borra el historial. Tras 24 horas sin fallos el escalón vuelve a cero.
La clave es un hash de «ámbito:correo», así que tampoco revela si la cuenta existe.
"""
import hashlib
import os
from datetime import datetime, timezone
from math import ceil

import psycopg
from fastapi import HTTPException
from .admin_audit import SYSTEM_ROLE_OPTION

FAILURES_PER_STEP = 5
STEPS_MINUTES = (3, 5, 10, 15)
RESET_AFTER = "24 hours"


def _key(scope: str, email: str) -> bytes:
    return hashlib.sha256(f"{scope}:{email.strip().lower()}".encode("utf-8")).digest()


def _connect():
    return psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"], autocommit=True, connect_timeout=5, options=SYSTEM_ROLE_OPTION)


def step_minutes(level: int) -> int:
    return STEPS_MINUTES[min(max(level, 1), len(STEPS_MINUTES)) - 1]


def _wait_text(seconds: int) -> str:
    minutes, rest = divmod(max(1, seconds), 60)
    parts = [f"{minutes} minuto" + ("s" if minutes != 1 else "")] if minutes else []
    if rest:
        parts.append(f"{rest} segundo" + ("s" if rest != 1 else ""))
    return " y ".join(parts)


def locked_error(seconds: int, headers: dict | None = None) -> HTTPException:
    return HTTPException(
        429,
        "Por seguridad, la cuenta quedó bloqueada unos minutos por varios intentos fallidos. "
        f"Volvé a intentar en {_wait_text(seconds)}.",
        headers={**(headers or {}), "Retry-After": str(max(1, seconds))},
    )


def ensure_unlocked(scope: str, email: str, *, headers: dict | None = None) -> None:
    try:
        with _connect() as c:
            row = c.execute("SELECT locked_until FROM login_lockouts WHERE key=%s AND locked_until > now()",
                            (_key(scope, email),)).fetchone()
    except psycopg.Error as exc:
        raise HTTPException(503, "No pudimos verificar el acceso. Volvé a intentar.", headers=headers) from exc
    if row:
        seconds = ceil((row[0] - datetime.now(timezone.utc)).total_seconds())
        raise locked_error(seconds, headers)


def register_failure(scope: str, email: str) -> int | None:
    """Suma un fallo; si completa un escalón, bloquea. Devuelve los segundos de bloqueo o None."""
    key = _key(scope, email)
    with _connect() as c, c.transaction():
        failures, level = c.execute(f"""
            INSERT INTO login_lockouts(key, failures, level, last_failure_at) VALUES (%s, 1, 0, now())
            ON CONFLICT (key) DO UPDATE SET
              level = CASE WHEN login_lockouts.last_failure_at < now() - interval '{RESET_AFTER}' THEN 0 ELSE login_lockouts.level END,
              failures = CASE WHEN login_lockouts.last_failure_at < now() - interval '{RESET_AFTER}' THEN 1 ELSE login_lockouts.failures + 1 END,
              last_failure_at = now()
            RETURNING failures, level""", (key,)).fetchone()
        if failures < FAILURES_PER_STEP:
            return None
        level += 1
        minutes = step_minutes(level)
        c.execute("""UPDATE login_lockouts SET failures=0, level=%s, locked_until=now() + make_interval(mins => %s)
                     WHERE key=%s""", (level, minutes, key))
        return minutes * 60


def register_success(scope: str, email: str) -> None:
    with _connect() as c:
        c.execute("DELETE FROM login_lockouts WHERE key=%s", (_key(scope, email),))


def purge_expired(connection) -> None:
    connection.execute(f"DELETE FROM login_lockouts WHERE last_failure_at < now() - interval '{RESET_AFTER}' "
                       "AND (locked_until IS NULL OR locked_until < now())")
