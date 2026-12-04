from .platform_settings import runtime_value
from .admin_audit import system_connect as audited_connect
import asyncio
import logging
import os
import socket
from typing import Literal
from uuid import UUID

from fastapi import HTTPException

from .email_transport import capture_email_in_mailpit, validate_campaign_sender
from .models import LocalEmailCaptureRequest
from .runtime_config import (
    is_local_environment,
    is_local_live_test_mode,
    is_local_safe_mode,
    live_test_allowlist,
)
from .local_tracking import render_local_delivery_html
from .operator_repository import audit_simulation_delivery


logger = logging.getLogger(__name__)
DeliveryResult = Literal["idle", "sent", "failed", "captured_unconfirmed", "uncertain"]


def local_delivery_worker_enabled() -> bool:
    return all(
        (
            is_local_environment(),
            is_local_safe_mode(),
            runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() == "mailpit",
            _enabled("HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED"),
        )
    )


def local_delivery_poll_seconds() -> float:
    try:
        value = float(os.getenv("HOOKLIGHT_LOCAL_DELIVERY_POLL_SECONDS", "2"))
    except ValueError:
        return 2.0
    return min(max(value, 0.25), 60.0)


def process_one_due_local_delivery() -> DeliveryResult:
    if not local_delivery_worker_enabled():
        return "idle"

    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no estÃ¡ configurada.")

    claim = _claim_due_delivery(database_url)
    if claim is None:
        return "idle"

    return _deliver_claim(database_url, claim)


def process_next_authorized_local_delivery(campaign_id: str, organization_id: str) -> DeliveryResult:
    """Capture one approved delivery immediately after explicit LOCAL activation."""
    if not local_delivery_worker_enabled():
        return "idle"
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no esta configurada.")
    claim = _claim_next_local_demo_delivery(database_url, campaign_id, organization_id)
    if claim is None:
        return "idle"
    return _deliver_claim(database_url, claim)


def process_next_orchestrated_delivery(campaign_id: str, organization_id: str) -> dict[str, object]:
    """Deliver exactly one item after n8n has orchestrated an approved activation."""
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no esta configurada.")
    _require_campaign_scope(database_url, campaign_id, organization_id)

    if is_local_safe_mode():
        if runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() != "mailpit":
            raise RuntimeError("local_safe exige Mailpit.")
        claim = _claim_next_local_demo_delivery(database_url, campaign_id, organization_id)
        if claim is None:
            return {"delivery": "idle", "transport": "mailpit"}
        return {"delivery": _deliver_claim(database_url, claim), "transport": "mailpit"}

    if is_local_live_test_mode():
        raise RuntimeError('El circuito real legado está cerrado. Usá aprobación, selección B08, agenda B09 y ejecución B10 desde Programación.')
    raise RuntimeError("Modo LOCAL desconocido.")


def _deliver_claim(database_url: str, claim: dict[str, object]) -> DeliveryResult:

    if claim.get('model')=='domain_v1':
        from .n8n_orchestrator import orchestrate_manifest_unit
        return str(orchestrate_manifest_unit(claim['unit']).get('delivery','idle'))

    delivery_id = UUID(str(claim["delivery_id"]))
    try:
        validate_campaign_sender(claim["sender_email"])
        payload = LocalEmailCaptureRequest(
            delivery_id=delivery_id,
            to_email=claim["email"],
            subject=claim["subject"],
            html_body=render_local_delivery_html(claim["html_body"], delivery_id),
            from_name=claim["sender_name"],
            from_email=claim["sender_email"],
        )
        capture_email_in_mailpit(payload, os.getenv("HOOKLIGHT_LOCAL_TRANSPORT_TOKEN", ""), simulation=True)
    except Exception as exc:
        _mark_delivery_failed(database_url, delivery_id, _safe_failure_reason(exc))
        logger.warning("La entrega LOCAL %s no pudo capturarse en Mailpit.", delivery_id)
        return "failed"

    try:
        _mark_delivery_sent(
            database_url=database_url,
            delivery_id=delivery_id,
            draft_id=UUID(str(claim["draft_id"])),
            user_id=UUID(str(claim["user_id"])),
            campaign_id=str(claim["campaign_id"]),
            transport="mailpit",
        )
    except Exception:
        logger.exception(
            "La entrega LOCAL %s fue capturada, pero no pudo confirmarse en la base de datos.",
            delivery_id,
        )
        return "captured_unconfirmed"

    return "sent"


def finalize_orchestrated_mailgun_delivery(
    delivery_id: UUID,
    *,
    organization_id: str,
    accepted: bool,
    provider_message_id: str | None,
    failure_reason: str | None,
) -> dict[str, object]:
    """Finalize the singleton delivery after n8n used its encrypted Mailgun credential."""
    if not is_local_live_test_mode():
        raise RuntimeError("La confirmacion Mailgun solo existe en local_live_test.")
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no esta configurada.")
    claim = _load_claimed_live_delivery(database_url, delivery_id, organization_id)
    if claim is None:
        raise RuntimeError("La entrega live_test no esta reservada para esta organizacion.")

    if not accepted:
        reason = (failure_reason or "Mailgun no confirmo el unico envio.").replace("\r", " ").replace("\n", " ")[:500]
        _mark_delivery_failed(database_url, delivery_id, reason)
        _complete_live_guard(database_url, delivery_id, "failed_or_uncertain", None)
        return {"delivery": "failed", "transport": "mailgun", "orchestrated_by": "n8n"}

    message_id = (provider_message_id or "").strip()[:500]
    if not message_id:
        raise RuntimeError("Mailgun acepto la operacion sin devolver un identificador.")
    try:
        _mark_delivery_sent(
            database_url=database_url,
            delivery_id=delivery_id,
            draft_id=UUID(str(claim["draft_id"])),
            user_id=UUID(str(claim["user_id"])),
            campaign_id=str(claim["campaign_id"]),
            transport="mailgun",
            provider_message_id=message_id,
        )
        _complete_live_guard(database_url, delivery_id, "accepted", message_id)
        from .mailgun_webhooks import reconcile_pending_webhooks
        reconcile_pending_webhooks(delivery_id, message_id)
        return {"delivery": "sent", "transport": "mailgun", "orchestrated_by": "n8n"}
    except Exception:
        _complete_live_guard(database_url, delivery_id, "accepted_unconfirmed", message_id)
        logger.exception("Mailgun acepto el envio %s, pero la base no pudo confirmarlo.", delivery_id)
        return {"delivery": "captured_unconfirmed", "transport": "mailgun", "orchestrated_by": "n8n"}


async def run_local_delivery_worker(stop_event: asyncio.Event) -> None:
    from .n8n_orchestrator import orchestrate_safe_tick
    while not stop_event.is_set():
        try:
            pending = await asyncio.to_thread(_safe_campaigns_due)
            result = await asyncio.to_thread(orchestrate_safe_tick) if pending else "idle"
        except Exception:
            logger.exception("El worker LOCAL de entregas no pudo completar su ciclo.")
            result = "failed"

        delay = 0.05 if result == "sent" else local_delivery_poll_seconds()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
        except TimeoutError:
            continue


def _claim_due_delivery(database_url: str) -> dict[str, object] | None:
    for campaign_id, organization_id in _safe_campaigns_due():
        claim = _claim_next_local_demo_delivery(database_url, campaign_id, organization_id)
        if claim is not None:
            return claim
    return None


_ACTIVE_ORGANIZATION = """NOT EXISTS (
    SELECT 1 FROM organization_classifications lifecycle
    WHERE lifecycle.organization_id = {organization_id}
      AND (lifecycle.archived OR lifecycle.deleted_at IS NOT NULL OR lifecycle.purged_at IS NOT NULL)
)"""


def _safe_campaigns_due() -> list[tuple[str, str]]:
    import psycopg
    if not local_delivery_worker_enabled():
        return []
    with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"]) as connection:
        return connection.execute(f"""
            SELECT c.id,c.organization_id::text FROM campaigns c
            WHERE c.execution_mode='local_safe' AND c.organization_id IS NOT NULL
              AND {_ACTIVE_ORGANIZATION.format(organization_id='c.organization_id')}
              AND c.activation_status='authorized' AND c.status IN ('scheduled','running')
              AND c.results_closed_at IS NULL
              AND (c.results_close_at <= NOW() OR EXISTS (
                SELECT 1 FROM campaign_deliveries d WHERE d.campaign_id=c.id
                  AND d.status='planned' AND d.scheduled_for <= NOW()) OR EXISTS (
                SELECT 1 FROM campaign_schedule_intentions i WHERE i.campaign_id=c.id AND i.scheduled_for<=NOW()
                  AND i.schedule_version=(SELECT max(version) FROM campaign_manifest_schedules WHERE campaign_id=c.id)
                  AND NOT EXISTS(SELECT 1 FROM campaign_execution_units u WHERE u.schedule_id=i.schedule_id
                    AND u.schedule_version=i.schedule_version AND u.intention_id=i.intention_id AND u.state<>'claimed')))
            ORDER BY c.first_scheduled_email_at LIMIT 50
        """).fetchall()


def _require_campaign_scope(database_url: str, campaign_id: str, organization_id: str) -> None:
    import psycopg
    from .runtime_config import hooklight_mode
    with audited_connect(database_url) as connection:
        connection.execute("SET LOCAL ROLE hooklight_rls_runtime")
        connection.execute("SELECT set_config('hooklight.organization_id',%s,true)", (organization_id,))
        row = connection.execute("SELECT execution_mode FROM campaigns WHERE id=%s", (campaign_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="La campana no existe en la organizacion seleccionada.")
        if row[0] != hooklight_mode():
            raise HTTPException(status_code=409, detail="La campana pertenece a otro modo de ejecucion.")


def _claim_next_local_demo_delivery(database_url: str, campaign_id: str, organization_id: str) -> dict[str, object] | None:
    import psycopg
    from psycopg.rows import dict_row

    owner = f"hooklight-local-activation:{socket.gethostname()}:{os.getpid()}"
    with audited_connect(database_url, row_factory=dict_row) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (organization_id,))
            cursor.execute('SELECT hooklight_requires_manifest_schedule(%s) AS required',(campaign_id,))
            if cursor.fetchone()['required']:
                from .campaign_execution import claim_manifest_execution,technical_principal
                # Scope detection is read-only; release this transaction before B10's ordered locks.
                result=claim_manifest_execution(technical_principal(organization_id),campaign_id)
                return {'model':'domain_v1','unit':result['unit']} if 'unit' in result else None
            cursor.execute("SELECT set_config('hooklight.execution_mode', 'local_safe', TRUE)")
            cursor.execute("SELECT * FROM hooklight_advance_campaign_schedule(NOW())")
            cursor.execute("""
                SELECT 1 FROM campaigns c JOIN organization_authorizations a
                  ON (a.id, a.organization_id) = (c.authorization_id, c.organization_id)
                WHERE c.id = %s AND c.organization_id = hooklight_current_organization_id()
                  AND a.authorization_confirmed AND NOW() BETWEEN a.allowed_start_date AND a.allowed_end_date
                FOR SHARE OF a
                """, (campaign_id,))
            if cursor.fetchone() is None:
                return None
            cursor.execute(
                "SELECT * FROM hooklight_claim_next_local_demo_delivery(%s, NOW(), %s)",
                (campaign_id, owner),
            )
            return cursor.fetchone()


def _claim_next_live_test_delivery(
    database_url: str,
    campaign_id: str,
    recipient_email: str,
) -> dict[str, object] | None:
    import psycopg
    from psycopg.rows import dict_row

    owner = f"hooklight-live-test:{socket.gethostname()}:{os.getpid()}"
    with audited_connect(database_url, row_factory=dict_row) as connection:
        with connection.cursor() as cursor:
            # A runtime restart or URL change must not replace the reviewed CTA.
            from .live_test import digest
            from .runtime_config import tracking_base_url
            cursor.execute('SELECT approved_content,delivery_id,reviewed_preview_hash FROM live_test_runs WHERE campaign_id=%s', (campaign_id,))
            reviewed=cursor.fetchone()
            if not reviewed or not reviewed['approved_content'] or not reviewed['delivery_id']:
                return None
            expected=digest({'campaign':campaign_id,'content':reviewed['approved_content'],
                'delivery':reviewed['delivery_id'],'url':tracking_base_url(),
                'html':render_local_delivery_html(reviewed['approved_content']['html_body'],reviewed['delivery_id'])})
            if expected != reviewed['reviewed_preview_hash']:
                return None
            cursor.execute(
                "SELECT * FROM hooklight_claim_repeatable_live_test(%s, %s, NOW(), %s)",
                (campaign_id, recipient_email, owner),
            )
            return cursor.fetchone()


def _load_claimed_live_delivery(
    database_url: str,
    delivery_id: UUID,
    organization_id: str,
) -> dict[str, object] | None:
    import psycopg
    from psycopg.rows import dict_row

    with audited_connect(database_url, row_factory=dict_row) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT delivery.id AS delivery_id, delivery.draft_id,
                       delivery.participant_id AS user_id,
                       delivery.campaign_id
                FROM campaign_deliveries delivery
                JOIN campaigns campaign ON campaign.id = delivery.campaign_id
                JOIN live_test_runs guard
                  ON guard.delivery_id = delivery.id AND guard.state = 'reserved'
                WHERE delivery.id = %s AND delivery.status = 'claimed'
                  AND campaign.organization_id = %s::uuid
                """,
                (delivery_id, organization_id),
            )
            return cursor.fetchone()


def _mark_delivery_sent(
    *,
    database_url: str,
    delivery_id: UUID,
    draft_id: UUID,
    user_id: UUID,
    campaign_id: str,
    transport: str = "mailpit",
    provider_message_id: str | None = None,
) -> None:
    import psycopg

    with audited_connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH sent_event AS (
                  INSERT INTO events (
                    delivery_id, user_id, campaign_id, event_type,
                    event_time, ip, user_agent, country
                  )
                  SELECT %s, %s, %s, 'sent', NOW(), '', 'hooklight-local-worker', ''
                  WHERE EXISTS (
                    SELECT 1 FROM campaign_deliveries
                    WHERE id = %s AND status = 'claimed'
                  )
                  AND EXISTS (
                    SELECT 1 FROM campaigns
                    WHERE id = %s AND status = 'running' AND is_active = TRUE
                      AND activation_status = 'authorized' AND tracking_status = 'open'
                      AND results_closed_at IS NULL
                  )
                  ON CONFLICT DO NOTHING
                  RETURNING delivery_id
                ), marked_delivery AS (
                  UPDATE campaign_deliveries
                  SET status = 'sent', sent_at = NOW(), failure_reason = NULL,
                      transport = %s, provider_message_id = %s, updated_at = NOW()
                  WHERE id IN (SELECT delivery_id FROM sent_event)
                  RETURNING draft_id, organization_id
                )
                UPDATE ai_campaign_drafts
                SET approval_status = 'sent'
                WHERE id = %s
                  AND id IN (SELECT draft_id FROM marked_delivery)
                RETURNING (SELECT organization_id FROM marked_delivery)
                """,
                (
                    delivery_id, user_id, campaign_id, delivery_id, campaign_id,
                    transport, provider_message_id, draft_id,
                ),
            )
            completed = cursor.fetchone()
            if completed is None:
                raise RuntimeError("La entrega capturada no pudo confirmarse como enviada.")
            audit_simulation_delivery(cursor, completed[0], campaign_id, delivery_id, transport=transport, outcome='sent')


def _mark_delivery_failed(database_url: str, delivery_id: UUID, reason: str) -> None:
    import psycopg

    with audited_connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE campaign_deliveries
                SET status = 'failed', failure_reason = %s, updated_at = NOW()
                WHERE id = %s AND status = 'claimed'
                """,
                (reason, delivery_id),
            )


def _complete_live_guard(
    database_url: str,
    delivery_id: UUID,
    outcome: str,
    provider_message_id: str | None,
) -> None:
    import psycopg

    with audited_connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE live_test_runs
                SET completed_at = NOW(), state = %s, provider_message_id = %s
                WHERE delivery_id = %s AND state = 'reserved'
                """,
                (outcome, provider_message_id, delivery_id),
            )


def _safe_failure_reason(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        reason = str(exc.detail)
    else:
        reason = exc.__class__.__name__
    return reason.replace("\r", " ").replace("\n", " ")[:500]


def _enabled(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes"}
