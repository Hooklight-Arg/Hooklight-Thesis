from .admin_audit import system_connect as audited_connect
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from math import ceil
from uuid import uuid4

from .auth import AuthPrincipal
from .models import EmailAnalysisRequest, EmailAnalysisResponse, GuardQuotaResponse, GuardStatusResponse
from .verify_repository import content_hash
from .subscription_addons import active_packs, balances, allocate


class GuardRepositoryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


GUARD_QUOTA_EXHAUSTED = 'Ya usaste todas tus revisiones de Guard. Consultá cuándo se libera una revisión.'


def personal_guard_quota(connection, subscription):
    plan = subscription['plan']
    limit, hours = plan.get('guard_limit'), plan.get('guard_window_hours')
    packs = active_packs(connection, subscription['subscriber']['id'], 'guard')
    if limit is None:
        return GuardQuotaResponse(**balances(None, packs))
    row = connection.execute('''
        SELECT count(*) AS used, min(created_at) AS oldest FROM (
            SELECT created_at FROM personal_guard_analyses
            WHERE subscriber_id=%s AND created_at > statement_timestamp()-make_interval(hours=>%s)
              AND NOT EXISTS(SELECT 1 FROM entitlement_addon_usage au WHERE au.product_code='guard' AND au.usage_id=personal_guard_analyses.id)
            ORDER BY created_at DESC LIMIT %s
        ) AS recent
    ''', (subscription['subscriber']['id'], hours, limit)).fetchone()
    breakdown = balances(max(0, limit-row['used']), packs,
                         row['oldest']+timedelta(hours=hours) if row['oldest'] else None)
    return GuardQuotaResponse(limit=limit+breakdown['addon_limit'], window_hours=hours,
        remaining=breakdown['base_remaining']+breakdown['addon_remaining'], **breakdown)


def require_guard_quota(quota):
    if quota and quota.remaining == 0:
        from .funnel_metrics import record_counter
        record_counter('limit', 'guard')
        retry = max(1, ceil((quota.next_renewal_at-datetime.now(timezone.utc)).total_seconds()))
        raise GuardRepositoryError(GUARD_QUOTA_EXHAUSTED, status_code=429, retry_after=retry)


def load_guard_status(principal: AuthPrincipal) -> GuardStatusResponse:
    from .entitlements import database, snapshot
    from .product_acquisition import guard_has_used
    with database() as connection:
        subscription = snapshot(connection, organization_id=principal.organization_id, user_id=principal.user_id)
        permission_enabled = 'guard' in subscription['products']
        has_used = guard_has_used(connection, principal, subscription)
        quota = None
        if permission_enabled:
            quota = (personal_guard_quota(connection, subscription) if principal.organization_id is None
                     else GuardQuotaResponse())
    from .analysis_activity import guard_activity
    activity=guard_activity(principal)
    from .internal_workspace import is_internal
    if is_internal(principal.organization_id):
        return GuardStatusResponse(has_used=has_used,activity=activity,available=permission_enabled,permission_enabled=permission_enabled,
            campaign_active=False,quota=quota,blocked_reason=None if permission_enabled else 'Guard está deshabilitado.')
    if principal.organization_id is None:
        blocked_reason = None
        if not permission_enabled:
            blocked_reason = 'Guard no está incluido en tu plan.'
        elif quota.remaining == 0:
            blocked_reason = GUARD_QUOTA_EXHAUSTED
        return GuardStatusResponse(has_used=has_used,activity=activity,available=blocked_reason is None,
            permission_enabled=permission_enabled,campaign_active=False,quota=quota,blocked_reason=blocked_reason)
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              COALESCE((SELECT email_analysis_enabled FROM organization_entitlements LIMIT 1), FALSE) AS permission_enabled,
              EXISTS (
                SELECT 1 FROM campaigns
                WHERE is_active = TRUE OR status = 'running'
              ) AS campaign_active
            """
        )

        row = cursor.fetchone()
    # The plan is authoritative; legacy projection is retained for old readers.
    campaign_active = bool(row["campaign_active"])
    blocked_reason = None
    if campaign_active:
        blocked_reason = "Guard permanece deshabilitado mientras Simulator tiene una campaña activa."
    elif not permission_enabled:
        blocked_reason = "Guard no está habilitado para esta cuenta u organización."
    return GuardStatusResponse(
        has_used=has_used,
        activity=activity,
        available=permission_enabled and not campaign_active,
        permission_enabled=permission_enabled,
        campaign_active=campaign_active,
        quota=quota,
        blocked_reason=blocked_reason,
    )


def save_guard_analysis(
    principal: AuthPrincipal,
    payload: EmailAnalysisRequest,
    analysis: EmailAnalysisResponse,
) -> None:
    from .entitlements import database,require_product,snapshot,lock_catalog
    if principal.organization_id is not None or principal.support:
        require_product(principal,'guard')
    if principal.support:
        from .internal_workspace import support_event
        support_event(principal,'Guard',{'risk_level':analysis.risk_level,'risk_score':analysis.risk_score})
        return
    from .email_evidence import fingerprint_metadata
    fingerprint = content_hash(payload.sender, payload.subject, payload.body, *payload.links, *payload.attachments,
                               *fingerprint_metadata(payload))
    if principal.organization_id is None:
        with database() as c:
            lock_catalog(c)
            subscriber = c.execute('SELECT id FROM entitlement_subscribers WHERE user_id=%s FOR UPDATE',
                                   (principal.user_id,)).fetchone()
            subscription = snapshot(c, user_id=principal.user_id)
            if not subscriber or 'guard' not in subscription['products']:
                raise GuardRepositoryError('Guard no está incluido en tu plan.', status_code=403)
            available = personal_guard_quota(c, subscription)
            require_guard_quota(available)
            packs = active_packs(c, subscriber['id'], 'guard')
            analysis_id = uuid4()
            c.execute('''INSERT INTO personal_guard_analyses
                (id,subscriber_id,content_hash,risk_level,risk_score,analysis_details,created_at)
                VALUES(%s,%s,%s,%s,%s,%s::jsonb,clock_timestamp())''',
                (analysis_id,subscriber['id'],fingerprint,analysis.risk_level,analysis.risk_score,analysis.model_dump_json()))
            allocate(c, 'guard', analysis_id, available.base_remaining, packs)
        return
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            INSERT INTO email_ai_analyses (
              id, organization_id, analyzed_by, sender, subject, body_hash,
              risk_level, risk_score, suggested_action, reasons, analysis_details
            ) VALUES (%s, %s::uuid, %s, NULL, NULL, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            """,
            (
                uuid4(), principal.organization_id, principal.user_id, fingerprint,
                analysis.risk_level, analysis.risk_score, analysis.suggested_action,
                json.dumps([
                    reason.model_dump()
                    for reason in analysis.reasons
                ], ensure_ascii=False),
                analysis.model_dump_json(),
            ),
        )
        from .internal_workspace import audit,is_internal
        if is_internal(principal.organization_id):
            cursor.execute('RESET ROLE')
            audit(cursor.connection,principal,'operator_used_product','Guard')


def set_guard_authorization(principal: AuthPrincipal, *, enabled: bool, reason: str) -> GuardStatusResponse:
    from .entitlements import prevent_legacy_guard_write
    prevent_legacy_guard_write(principal)
    with _organization_cursor(principal) as cursor:
        cursor.execute("SELECT EXISTS (SELECT 1 FROM campaigns WHERE is_active = TRUE OR status = 'running') AS active")
        campaign_active = bool(cursor.fetchone()["active"])
        if enabled and campaign_active:
            raise GuardRepositoryError(
                "Guard no puede habilitarse mientras Simulator tiene una campaña activa.",
                status_code=409,
            )
        cursor.execute(
            """
            INSERT INTO organization_entitlements (
              organization_id, email_analysis_enabled, enabled_at, enabled_by, notes, updated_at
            ) VALUES (%s::uuid, %s, CASE WHEN %s THEN NOW() ELSE NULL END, %s::uuid, %s, NOW())
            ON CONFLICT (organization_id) DO UPDATE SET
              email_analysis_enabled = EXCLUDED.email_analysis_enabled,
              enabled_at = EXCLUDED.enabled_at,
              enabled_by = EXCLUDED.enabled_by,
              notes = EXCLUDED.notes,
              updated_at = NOW()
            """,
            (principal.organization_id, enabled, enabled, principal.user_id, reason),
        )
        cursor.execute(
            """
            INSERT INTO security_audit_logs (
              id, organization_id, actor_user_id, actor_email, actor_role,
              action, resource_type, resource_id, details
            ) VALUES (%s, %s::uuid, %s::uuid, %s, %s, %s, 'guard_authorization', %s, %s::jsonb)
            """,
            (
                uuid4(), principal.organization_id, principal.user_id, principal.email, principal.role,
                "guard_enabled" if enabled else "guard_disabled", principal.organization_id,
                json.dumps({"reason": reason}, ensure_ascii=False),
            ),
        )
    return load_guard_status(principal)


@contextmanager
def _organization_cursor(principal: AuthPrincipal):
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise GuardRepositoryError("La base de datos de Guard no está configurada.")
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                cursor.execute("SELECT set_config('hooklight.actor_user_id', %s, TRUE)", (principal.user_id,))
                yield cursor
    except GuardRepositoryError:
        raise
    except Exception as exc:
        raise GuardRepositoryError("No se pudo operar Guard para la organización.") from exc
