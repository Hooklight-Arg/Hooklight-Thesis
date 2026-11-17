from .admin_audit import connect as audited_connect
import json
import os
from contextlib import contextmanager
from uuid import uuid4

from .auth import AuthPrincipal
from .models import EmailAnalysisRequest, EmailAnalysisResponse, GuardStatusResponse
from .verify_repository import content_hash


class GuardRepositoryError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


def load_guard_status(principal: AuthPrincipal) -> GuardStatusResponse:
    from .entitlements import guard_permission
    permission_enabled=guard_permission(principal)
    from .analysis_activity import guard_activity
    activity=guard_activity(principal)
    from .internal_workspace import is_internal
    if is_internal(principal.organization_id):
        return GuardStatusResponse(activity=activity,available=permission_enabled,permission_enabled=permission_enabled,
            campaign_active=False,blocked_reason=None if permission_enabled else 'Guard está deshabilitado.')
    if principal.organization_id is None:
        return GuardStatusResponse(activity=activity,available=permission_enabled,permission_enabled=permission_enabled,
            campaign_active=False,blocked_reason=None if permission_enabled else 'Guard no está incluido en tu plan.')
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
        activity=activity,
        available=permission_enabled and not campaign_active,
        permission_enabled=permission_enabled,
        campaign_active=campaign_active,
        blocked_reason=blocked_reason,
    )


def save_guard_analysis(
    principal: AuthPrincipal,
    payload: EmailAnalysisRequest,
    analysis: EmailAnalysisResponse,
) -> None:
    from .entitlements import database,effective,require_product
    require_product(principal,'guard')
    if principal.support:
        from .internal_workspace import support_event
        support_event(principal,'Guard',{'risk_level':analysis.risk_level,'risk_score':analysis.risk_score})
        return
    from .email_evidence import fingerprint_metadata
    fingerprint = content_hash(payload.sender, payload.subject, payload.body, *payload.links, *payload.attachments,
                               *fingerprint_metadata(payload))
    if principal.organization_id is None:
        subscriber=effective(principal)['subscriber']
        with database() as c:
            c.execute('INSERT INTO personal_guard_analyses(id,subscriber_id,content_hash,risk_level,risk_score,analysis_details) VALUES(%s,%s,%s,%s,%s,%s::jsonb)',
                (uuid4(),subscriber['id'],fingerprint,analysis.risk_level,analysis.risk_score,analysis.model_dump_json()))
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
