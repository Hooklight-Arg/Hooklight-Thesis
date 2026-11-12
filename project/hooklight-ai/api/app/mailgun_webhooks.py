from .admin_audit import connect as audited_connect
import hashlib
import hmac
import os
import time
from datetime import datetime, timezone
from uuid import UUID

from .runtime_config import is_local_live_test_mode, mailgun_webhook_signing_key, live_test_allowlist


class MailgunWebhookError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def process_mailgun_webhook(payload: dict[str, object], *, now: int | None = None) -> dict[str, object]:
    if not is_local_live_test_mode():
        raise MailgunWebhookError("El webhook Mailgun esta deshabilitado fuera de local_live_test.", status_code=404)

    signature_block = payload.get("signature")
    if not isinstance(signature_block, dict):
        raise MailgunWebhookError("Firma Mailgun ausente.")
    timestamp = str(signature_block.get("timestamp") or "")
    token = str(signature_block.get("token") or "")
    provided_signature = str(signature_block.get("signature") or "")
    if not timestamp.isdigit() or not token or not provided_signature:
        raise MailgunWebhookError("Firma Mailgun incompleta.")
    reference = int(time.time()) if now is None else now
    if abs(reference - int(timestamp)) > 300:
        raise MailgunWebhookError("Firma Mailgun vencida.", status_code=401)

    signing_key = mailgun_webhook_signing_key()
    if len(signing_key) < 16:
        raise MailgunWebhookError("La firma Mailgun no esta configurada.", status_code=503)
    expected = hmac.new(signing_key.encode("utf-8"), f"{timestamp}{token}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, provided_signature):
        raise MailgunWebhookError("Firma Mailgun invalida.", status_code=401)

    event_data = payload.get("event-data")
    if not isinstance(event_data, dict):
        raise MailgunWebhookError("Evento Mailgun ausente.")
    provider_event_id = str(event_data.get("id") or "").strip()
    event_name = str(event_data.get("event") or "").strip().lower()
    variables = event_data.get("user-variables")
    if not isinstance(variables, dict):
        variables = {}
    delivery_value = str(variables.get("delivery_id") or "").strip()
    delivery_id: UUID | None = None
    try:
        if delivery_value:
            delivery_id = UUID(delivery_value)
    except ValueError:
        delivery_id = None
    if delivery_id is None:
        provider_message_id = _provider_message_id(event_data)
        if provider_message_id and provider_event_id:
            from .administrative_notifications import record_provider_receipt
            event_type=_event_type(event_name,event_data)
            signature_hash=hashlib.sha256(f'{timestamp}:{token}:{provided_signature}'.encode()).hexdigest()
            administrative=record_provider_receipt(provider_message_id,event_data.get('recipient'),provider_event_id,
                signature_hash,event_type,_event_time(event_data,reference))
            if administrative:return administrative
        delivery_id = _delivery_id_for_provider_message(provider_message_id)
    if delivery_id is None:
        # A provider webhook may arrive before n8n persists the accepted message-id.
        # Only retain signed metadata for the explicitly allowlisted recipient.
        if str(event_data.get('recipient') or '').lower() not in live_test_allowlist():
            return {"accepted": True, "recorded": False, "ignored_event": "unrelated_message"}
        event_type = _event_type(event_name, event_data)
        message_id = _provider_message_id(event_data)
        if not event_type or not message_id or not provider_event_id:
            return {"accepted": True, "recorded": False, "ignored_event": "uncorrelated_message"}
        signature_hash = hashlib.sha256(f"{timestamp}:{token}:{provided_signature}".encode()).hexdigest()
        return _queue_event(provider_event_id, signature_hash, message_id, event_type, _event_time(event_data, reference))
    if not provider_event_id:
        raise MailgunWebhookError("El evento no contiene identificador.")

    event_type = _event_type(event_name, event_data)
    if event_type is None:
        return {"accepted": True, "recorded": False, "ignored_event": event_name}

    signature_hash = hashlib.sha256(f"{timestamp}:{token}:{provided_signature}".encode("utf-8")).hexdigest()
    occurred_at = _event_time(event_data, reference)
    result = _record_event(provider_event_id, signature_hash, delivery_id, event_type, occurred_at)
    return {"accepted": True, "event_type": event_type, **result}


def _event_type(event_name: str, event_data: dict[str, object]) -> str | None:
    if event_name == "delivered":
        return "delivered"
    if event_name == "opened":
        return "open"
    if event_name == "clicked":
        return "click"
    if event_name in {"failed", "rejected"}:
        severity = str(event_data.get("severity") or "permanent").lower()
        if severity == "permanent" or event_name == "rejected":
            return "bounce"
    return None


def _queue_event(event_id, signature_hash, message_id, event_type, occurred_at):
    import psycopg
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        conn.execute("""INSERT INTO live_test_pending_webhooks
            (provider_event_id,signature_hash,provider_message_id,event_type,occurred_at)
            SELECT %s,%s,%s,%s,%s WHERE EXISTS (SELECT 1 FROM live_test_runs WHERE state='reserved')
              OR EXISTS (SELECT 1 FROM campaign_execution_units WHERE state IN ('dispatching','uncertain') AND payload->'configuration'->>'transport'='mailgun')
            ON CONFLICT DO NOTHING""", (event_id,signature_hash,message_id.strip('<>'),event_type,occurred_at))
    # Reconcile again in case completion won the race after the first lookup.
    delivery = _delivery_id_for_provider_message(message_id)
    if delivery:
        _record_event(event_id,signature_hash,delivery,event_type,occurred_at)
        reconcile_pending_webhooks(delivery,message_id)
    return {'accepted':True,'recorded':False,'pending_correlation':True}


def reconcile_pending_webhooks(delivery_id, message_id):
    import psycopg
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        rows=conn.execute("""SELECT provider_event_id,signature_hash,event_type,occurred_at
          FROM live_test_pending_webhooks WHERE provider_message_id=%s FOR UPDATE""", (message_id.strip('<>'),)).fetchall()
        for event_id,signature_hash,event_type,occurred_at in rows:
            conn.execute('SELECT * FROM hooklight_record_mailgun_webhook(%s,%s,%s,%s,%s)',
                (event_id,signature_hash,delivery_id,event_type,occurred_at))
            conn.execute('DELETE FROM live_test_pending_webhooks WHERE provider_event_id=%s',(event_id,))


def _event_time(event_data: dict[str, object], fallback: int) -> datetime:
    try:
        value = float(event_data.get("timestamp") or fallback)
    except (TypeError, ValueError):
        value = float(fallback)
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _provider_message_id(event_data: dict[str, object]) -> str:
    message = event_data.get("message")
    if not isinstance(message, dict):
        return ""
    headers = message.get("headers")
    if not isinstance(headers, dict):
        return ""
    return str(headers.get("message-id") or headers.get("message_id") or "").strip()[:500]


def _delivery_id_for_provider_message(provider_message_id: str) -> UUID | None:
    if not provider_message_id:
        return None
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise MailgunWebhookError("La base de datos no esta configurada.", status_code=503)
    try:
        import psycopg

        with audited_connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id
                    FROM campaign_deliveries
                    WHERE transport = 'mailgun'
                      AND trim(both '<>' from provider_message_id) = trim(both '<>' from %s)
                    LIMIT 1
                    """,
                    (provider_message_id,),
                )
                row = cursor.fetchone()
    except Exception as exc:
        raise MailgunWebhookError("No se pudo identificar la entrega Mailgun.", status_code=503) from exc
    return row[0] if row else None


def _record_event(
    provider_event_id: str,
    signature_hash: str,
    delivery_id: UUID,
    event_type: str,
    occurred_at: datetime,
) -> dict[str, object]:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise MailgunWebhookError("La base de datos no esta configurada.", status_code=503)
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM hooklight_record_mailgun_webhook(%s, %s, %s, %s, %s)",
                    (provider_event_id, signature_hash, delivery_id, event_type, occurred_at),
                )
                row = cursor.fetchone()
    except Exception as exc:
        raise MailgunWebhookError("No se pudo registrar el webhook Mailgun.", status_code=503) from exc
    if row is None:
        raise MailgunWebhookError("El evento no corresponde a una entrega live_test activa.", status_code=409)
    return {"recorded": bool(row["recorded"]), "campaign_id": row["campaign_id"]}
