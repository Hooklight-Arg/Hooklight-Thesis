from .platform_settings import runtime_value
import hmac
import os
import smtplib
from email.headerregistry import Address
from email.message import EmailMessage

from fastapi import HTTPException, status

from .generation_context import TECHNICAL_SENDER
from .models import LocalEmailCaptureRequest, LocalEmailCaptureResponse


def validate_campaign_sender(sender_email: str) -> None:
    if not sender_email.isascii() or sender_email.lower() != TECHNICAL_SENDER:
        raise HTTPException(status_code=422, detail="Remitente técnico de campaña fuera del transporte autorizado de Hooklight.")


def capture_email_in_mailpit(
    payload: LocalEmailCaptureRequest,
    provided_token: str | None,
    *,
    simulation: bool = False,
) -> LocalEmailCaptureResponse:
    environment = os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip().lower()
    transport = runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower()
    expected_token = os.getenv("HOOKLIGHT_LOCAL_TRANSPORT_TOKEN", "").strip()
    if environment != "local" or transport != "mailpit":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="El transporte de captura LOCAL esta deshabilitado.",
        )
    if len(expected_token) < 16 or not provided_token or not hmac.compare_digest(expected_token, provided_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token de transporte LOCAL invalido.")

    host = os.getenv("HOOKLIGHT_MAILPIT_HOST", "mailpit").strip() or "mailpit"
    try:
        port = int(os.getenv("HOOKLIGHT_MAILPIT_PORT", "1025"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="El puerto de Mailpit no es valido.") from exc
    if not 1 <= port <= 65535:
        raise HTTPException(status_code=503, detail="El puerto de Mailpit no es valido.")

    message = EmailMessage()
    message["From"] = Address(display_name=payload.from_name, addr_spec=str(payload.from_email))
    message["To"] = str(payload.to_email)
    message["Subject"] = payload.subject
    if payload.reply_to:
        message["Reply-To"] = str(payload.reply_to)
    if simulation:
        message["X-Hooklight-Simulation"] = "true"
    message["X-Hooklight-Delivery-ID"] = str(payload.delivery_id)
    message["X-Hooklight-Transport"] = "mailpit-local-capture"
    message.set_content("Este mensaje HTML fue capturado por Mailpit para una prueba LOCAL de Hooklight.")
    message.add_alternative(payload.html_body, subtype="html")

    try:
        with smtplib.SMTP(host=host, port=port, timeout=10) as smtp:
            smtp.send_message(message, from_addr=str(payload.from_email), to_addrs=[str(payload.to_email)])
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=502, detail="Mailpit no pudo capturar el mensaje LOCAL.") from exc

    return LocalEmailCaptureResponse(captured=True, delivery_id=payload.delivery_id)
