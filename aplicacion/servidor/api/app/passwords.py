import base64
import hashlib
import hmac
import re
import secrets
from functools import lru_cache
from pathlib import Path


SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

# Regla única para toda contraseña que elige una persona (login, activación, recupero, cambio, altas).
MIN_LENGTH = 8
MAX_LENGTH = 128
RULE = "Al menos 8 caracteres, con letras y números"
LEAKED_MESSAGE = "Esa contraseña aparece en filtraciones conocidas y es fácil de adivinar. Elegí otra."
LEAKED_LIST = Path(__file__).with_name("data") / "contrasenas_filtradas.txt"


@lru_cache(maxsize=1)
def leaked_passwords() -> frozenset[str]:
    """Lista local versionada (sin servicios externos): anda offline y es testeable."""
    with LEAKED_LIST.open(encoding="utf-8") as stream:
        return frozenset(line.strip() for line in stream if line.strip() and not line.startswith("#"))


def is_leaked(password: str) -> bool:
    return password.casefold() in leaked_passwords()


def hash_password(password: str, *, enforce_policy: bool = True) -> str:
    # enforce_policy=False solo para cuentas de sistema cuya contraseña llega de la instalación (semilla de defensa).
    if enforce_policy:
        validate_password(password)
    elif not password or len(password) > MAX_LENGTH:
        raise ValueError("La contraseña no es válida")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return "$".join(
        (
            "scrypt",
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            _encode(salt),
            _encode(digest),
        )
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, raw_n, raw_r, raw_p, raw_salt, raw_digest = encoded.split("$")
        if algorithm != "scrypt":
            return False
        n, r, p = int(raw_n), int(raw_r), int(raw_p)
        if (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P):
            return False
        salt = _decode(raw_salt)
        expected = _decode(raw_digest)
        supplied = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected)
        )
        return hmac.compare_digest(expected, supplied)
    except (ValueError, TypeError, UnicodeError):
        return False


def validate_password(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"La contraseña debe tener al menos {MIN_LENGTH} caracteres, con letras y números")
    if len(password) > MAX_LENGTH:
        raise ValueError(f"La contraseña no puede superar {MAX_LENGTH} caracteres")
    if not re.search(r"[^\W\d_]", password) or not re.search(r"\d", password):
        raise ValueError("La contraseña tiene que combinar letras y números")
    if is_leaked(password):
        raise ValueError(LEAKED_MESSAGE)


def hash_password_for_request(password: str) -> str:
    """Para los endpoints: si no cumple la regla, vuelve un 422 con el motivo en vez de un error 500."""
    from fastapi import HTTPException
    try:
        return hash_password(password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
