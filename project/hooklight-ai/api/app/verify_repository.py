import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from .models import EmailAnalysisResponse


FREE_WINDOW_DAYS = 7
PLUS_DAILY_ABUSE_LIMIT = 120


class VerifyQuotaExceededError(RuntimeError):
    def __init__(self, message: str, retry_after_seconds: int):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class VerifyUsage:
    plan: str
    plus_expires_at: datetime | None
    remaining: int | None
    next_available_at: datetime | None


def visitor_hash(visitor_id: UUID) -> str:
    return hmac.new(_hash_secret(), str(visitor_id).encode("utf-8"), hashlib.sha256).hexdigest()


def content_hash(*parts: str) -> str:
    normalized = "\n".join(part.strip() for part in parts)
    return hmac.new(_hash_secret(), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def _hash_secret() -> bytes:
    secret = os.getenv("HOOKLIGHT_VERIFY_HASH_SECRET", "").strip()
    if not secret:
        secret = os.getenv("HOOKLIGHT_AUTH_SIGNING_SECRET", "").strip()
    if len(secret) < 16:
        raise RuntimeError("Verify requiere una clave de hash segura.")
    return secret.encode("utf-8")


def load_verify_usage(database_url: str, hashed_visitor: str) -> VerifyUsage:
    import psycopg

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            _ensure_account(cursor, hashed_visitor)
            return _usage_for_update(cursor, hashed_visitor, lock=False)


def save_verify_consultation(
    *,
    database_url: str,
    consultation_id: UUID,
    hashed_visitor: str,
    consultation_type: str,
    hashed_content: str,
    analysis: EmailAnalysisResponse,
) -> VerifyUsage:
    import psycopg

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            _ensure_account(cursor, hashed_visitor)
            usage = _usage_for_update(cursor, hashed_visitor, lock=True)
            _enforce_quota(usage)
            cursor.execute(
                """
                INSERT INTO verify_consultations (
                  id, visitor_hash, consultation_type, risk_level,
                  risk_score, signal_codes, content_hash
                ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                """,
                (
                    consultation_id,
                    hashed_visitor,
                    consultation_type,
                    analysis.risk_level,
                    analysis.risk_score,
                    json.dumps([reason.code for reason in analysis.reasons]),
                    hashed_content,
                ),
            )
            return _usage_for_update(cursor, hashed_visitor, lock=False)


def _ensure_account(cursor, hashed_visitor: str) -> None:
    cursor.execute(
        "INSERT INTO verify_accounts (visitor_hash) VALUES (%s) ON CONFLICT DO NOTHING",
        (hashed_visitor,),
    )


def _usage_for_update(cursor, hashed_visitor: str, *, lock: bool) -> VerifyUsage:
    cursor.execute(
        f"SELECT plan, plus_expires_at FROM verify_accounts WHERE visitor_hash = %s{' FOR UPDATE' if lock else ''}",
        (hashed_visitor,),
    )
    plan, plus_expires_at = cursor.fetchone()
    now = datetime.now(timezone.utc)
    active_plus = plan == "plus" and plus_expires_at is not None and plus_expires_at > now
    if active_plus:
        cursor.execute(
            "SELECT COUNT(*), MIN(created_at) FROM verify_consultations WHERE visitor_hash = %s AND created_at >= NOW() - INTERVAL '24 hours'",
            (hashed_visitor,),
        )
        used, oldest = cursor.fetchone()
        next_available = oldest + timedelta(hours=24) if used >= PLUS_DAILY_ABUSE_LIMIT else None
        return VerifyUsage("plus", plus_expires_at, None, next_available)

    cursor.execute(
        "SELECT MAX(created_at) FROM verify_consultations WHERE visitor_hash = %s",
        (hashed_visitor,),
    )
    latest = cursor.fetchone()[0]
    next_available = latest + timedelta(days=FREE_WINDOW_DAYS) if latest else None
    return VerifyUsage("free", None, 1 if next_available is None or next_available <= now else 0, next_available)


def _enforce_quota(usage: VerifyUsage) -> None:
    now = datetime.now(timezone.utc)
    if usage.plan == "free" and usage.remaining == 0 and usage.next_available_at:
        retry = max(1, int((usage.next_available_at - now).total_seconds()))
        raise VerifyQuotaExceededError("La consulta Gratis ya fue utilizada esta semana.", retry)
    if usage.plan == "plus" and usage.next_available_at is not None:
        raise VerifyQuotaExceededError("Se alcanzó el control antiabuso diario de Plus.", 86400)
