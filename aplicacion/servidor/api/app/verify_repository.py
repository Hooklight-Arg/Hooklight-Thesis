from .admin_audit import system_connect as audited_connect
import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from .auth import AuthPrincipal
from .runtime_config import privacy_hash_secret
from .models import EmailAnalysisResponse, VerifyPlanChangeRequest, VerifyPlanChangeResponse, VerifyQuotaResponse


# Legacy service helpers are not the HTTP quota authority (entitlements.quota is).
# Read the live Free plan here too, so direct legacy callers honor migrations.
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
    return privacy_hash_secret()


def load_verify_usage(database_url: str, hashed_visitor: str) -> VerifyUsage:
    import psycopg

    with audited_connect(database_url) as connection:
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

    with audited_connect(database_url) as connection:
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


def change_verify_plan(
    database_url: str,
    principal: AuthPrincipal,
    payload: VerifyPlanChangeRequest,
) -> VerifyPlanChangeResponse:
    hashed_visitor = visitor_hash(payload.visitor_id)
    import psycopg

    with audited_connect(database_url) as connection:
        with connection.cursor() as cursor:
            _ensure_account(cursor, hashed_visitor)
            cursor.execute(
                "SELECT plan FROM verify_accounts WHERE visitor_hash = %s FOR UPDATE",
                (hashed_visitor,),
            )
            previous_plan = cursor.fetchone()[0]
            if payload.action == "activate_plus":
                cursor.execute(
                    """
                    UPDATE verify_accounts SET plan = 'plus',
                      plus_expires_at = GREATEST(COALESCE(plus_expires_at, NOW()), NOW()) + INTERVAL '30 days',
                      updated_at = NOW()
                    WHERE visitor_hash = %s
                    RETURNING plus_expires_at
                    """,
                    (hashed_visitor,),
                )
                plus_expires_at = cursor.fetchone()[0]
                new_plan = "plus"
            else:
                cursor.execute(
                    "UPDATE verify_accounts SET plan = 'free', plus_expires_at = NULL, updated_at = NOW() WHERE visitor_hash = %s",
                    (hashed_visitor,),
                )
                plus_expires_at = None
                new_plan = "free"
            cursor.execute(
                """
                INSERT INTO verify_plan_changes (
                  id, visitor_hash, actor_user_id, actor_email, action,
                  previous_plan, new_plan, plus_expires_at, commercial_reference
                ) VALUES (%s, %s, %s::uuid, %s, %s, %s, %s, %s, %s)
                """,
                (
                    uuid4(), hashed_visitor, principal.user_id, principal.email, payload.action,
                    previous_plan, new_plan, plus_expires_at, payload.commercial_reference.strip(),
                ),
            )
            usage = _usage_for_update(cursor, hashed_visitor, lock=False)
            return VerifyPlanChangeResponse(
                visitor_hash_prefix=hashed_visitor[:12],
                quota=VerifyQuotaResponse(
                    plan=usage.plan,
                    remaining=usage.remaining,
                    plus_expires_at=usage.plus_expires_at,
                    next_available_at=usage.next_available_at,
                ),
                action=payload.action,
                commercial_reference=payload.commercial_reference.strip(),
            )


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

    cursor.execute("SELECT verify_limit,verify_window_hours FROM entitlement_plans WHERE code='free'")
    limit,hours=cursor.fetchone()
    cursor.execute('''SELECT count(*),(array_agg(created_at ORDER BY created_at DESC))[%s]
        FROM verify_consultations WHERE visitor_hash=%s AND created_at>now()-make_interval(hours=>%s)''',
        (limit,hashed_visitor,hours))
    used,renews_from=cursor.fetchone()
    next_available=renews_from+timedelta(hours=hours) if renews_from else None
    return VerifyUsage("free",None,max(0,limit-used),next_available)


def _enforce_quota(usage: VerifyUsage) -> None:
    now = datetime.now(timezone.utc)
    if usage.plan == "free" and usage.remaining == 0 and usage.next_available_at:
        retry = max(1, int((usage.next_available_at - now).total_seconds()))
        raise VerifyQuotaExceededError("Ya usaste las consultas de tu plan Gratis. Consultá cuándo se libera otra.", retry)
    if usage.plan == "plus" and usage.next_available_at is not None:
        raise VerifyQuotaExceededError("Se alcanzó el control antiabuso diario de Plus.", 86400)
