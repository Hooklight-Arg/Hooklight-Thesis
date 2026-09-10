import asyncio
import logging
import os
import socket
from typing import Literal
from uuid import UUID

from fastapi import HTTPException

from .email_transport import capture_email_in_mailpit
from .models import LocalEmailCaptureRequest
from .runtime_config import is_local_environment


logger = logging.getLogger(__name__)
DeliveryResult = Literal["idle", "sent", "failed", "captured_unconfirmed"]


def local_delivery_worker_enabled() -> bool:
    return all(
        (
            is_local_environment(),
            os.getenv("HOOKLIGHT_EMAIL_TRANSPORT", "disabled").strip().lower() == "mailpit",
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
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no está configurada.")

    claim = _claim_due_delivery(database_url)
    if claim is None:
        return "idle"

    delivery_id = UUID(str(claim["delivery_id"]))
    try:
        payload = LocalEmailCaptureRequest(
            delivery_id=delivery_id,
            to_email=claim["email"],
            subject=claim["subject"],
            html_body=claim["html_body"],
            from_name=claim["sender_name"],
            from_email=claim["sender_email"],
        )
        capture_email_in_mailpit(payload, os.getenv("HOOKLIGHT_LOCAL_TRANSPORT_TOKEN", ""))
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
        )
    except Exception:
        logger.exception(
            "La entrega LOCAL %s fue capturada, pero no pudo confirmarse en la base de datos.",
            delivery_id,
        )
        return "captured_unconfirmed"

    return "sent"


async def run_local_delivery_worker(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            result = await asyncio.to_thread(process_one_due_local_delivery)
        except Exception:
            logger.exception("El worker LOCAL de entregas no pudo completar su ciclo.")
            result = "failed"

        delay = 0.05 if result == "sent" else local_delivery_poll_seconds()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
        except TimeoutError:
            continue


def _claim_due_delivery(database_url: str) -> dict[str, object] | None:
    import psycopg
    from psycopg.rows import dict_row

    owner = f"hooklight-local-worker:{socket.gethostname()}:{os.getpid()}"
    with psycopg.connect(database_url, row_factory=dict_row) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM hooklight_claim_due_campaign_delivery(NOW(), %s)", (owner,))
            return cursor.fetchone()


def _mark_delivery_sent(
    *,
    database_url: str,
    delivery_id: UUID,
    draft_id: UUID,
    user_id: UUID,
    campaign_id: str,
) -> None:
    import psycopg

    with psycopg.connect(database_url) as connection:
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
                  ON CONFLICT DO NOTHING
                  RETURNING delivery_id
                ), marked_delivery AS (
                  UPDATE campaign_deliveries
                  SET status = 'sent', sent_at = NOW(), failure_reason = NULL, updated_at = NOW()
                  WHERE id IN (SELECT delivery_id FROM sent_event)
                  RETURNING draft_id
                )
                UPDATE ai_campaign_drafts
                SET approval_status = 'sent'
                WHERE id = %s
                  AND id IN (SELECT draft_id FROM marked_delivery)
                RETURNING id
                """,
                (delivery_id, user_id, campaign_id, delivery_id, draft_id),
            )
            if cursor.fetchone() is None:
                raise RuntimeError("La entrega capturada no pudo confirmarse como enviada.")


def _mark_delivery_failed(database_url: str, delivery_id: UUID, reason: str) -> None:
    import psycopg

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE campaign_deliveries
                SET status = 'failed', failure_reason = %s, updated_at = NOW()
                WHERE id = %s AND status = 'claimed'
                """,
                (reason, delivery_id),
            )


def _safe_failure_reason(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        reason = str(exc.detail)
    else:
        reason = exc.__class__.__name__
    return reason.replace("\r", " ").replace("\n", " ")[:500]


def _enabled(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes"}
