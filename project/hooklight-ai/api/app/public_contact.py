"""Fixed-recipient contact mail, independent of campaign queues and storage."""

import base64
import http.client
import os
import re
import secrets
import smtplib
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from .rate_limit import rate_limit
from .runtime_config import is_local_environment, read_secret


router = APIRouter()
limited = rate_limit(namespace="public-contact", limit=5, window_seconds=3600, private=True)
MAX_BODY = 20_000
address = TypeAdapter(EmailStr)

TOPICS = {
    "verify": "Revisar un mensaje, enlace o comprobante",
    "guard": "Conocer la extensión para Gmail",
    "simulator": "Hacer una simulación en mi organización",
    "academy": "Practicar con Academy",
    "partner": "Ofrecer Hooklight a mis clientes",
    "privacy": "Una consulta sobre mis datos",
    "other": "Otra consulta",
}


class ContactRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    need: Literal["verify", "guard", "simulator", "academy", "partner", "privacy", "other"]
    message: str = Field(min_length=10, max_length=2000)
    privacy_accepted: Literal[True]
    website: str = Field(default="", max_length=200)


def _mailgun(fields: dict[str, str]) -> None:
    domain = os.getenv("HOOKLIGHT_CONTACT_MAILGUN_DOMAIN", "").strip().lower()
    key = read_secret("HOOKLIGHT_CONTACT_MAILGUN_API_KEY", "HOOKLIGHT_CONTACT_MAILGUN_API_KEY_FILE")
    region = os.getenv("HOOKLIGHT_CONTACT_MAILGUN_REGION", "us").strip().lower()
    if not key or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?\.[a-z]{2,}", domain):
        raise ValueError("Mailgun contact configuration is incomplete")
    hosts = {"us": "api.mailgun.net", "eu": "api.eu.mailgun.net"}
    if region not in hosts:
        raise ValueError("Invalid Mailgun contact region")
    boundary = secrets.token_hex(16)
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        for name, value in fields.items()
    ]
    body = ("".join(parts) + f"--{boundary}--\r\n").encode()
    auth = base64.b64encode(f"api:{key}".encode()).decode("ascii")
    conn = http.client.HTTPSConnection(hosts[region], timeout=10)
    try:
        conn.request("POST", f"/v3/{domain}/messages", body, {
            "Authorization": "Basic " + auth,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        })
        with conn.getresponse() as response:
            if not 200 <= response.status < 300:
                raise OSError("Mailgun rejected the contact message")
    finally:
        conn.close()


def deliver(payload: ContactRequest) -> None:
    recipient = address.validate_python(os.getenv("HOOKLIGHT_CONTACT_TO", "hooklightar@gmail.com").strip())
    local = is_local_environment()
    default_sender = "contacto@hooklight.org" if local else ""
    sender = address.validate_python(os.getenv("HOOKLIGHT_CONTACT_FROM", default_sender).strip())
    subject = "Consulta recibida desde el sitio de Hooklight"
    content = (
        f"Nombre: {payload.name}\nCorreo: {payload.email}\n"
        f"Consulta: {TOPICS[payload.need]}\n\n{payload.message}"
    )
    if not local:
        if os.getenv("HOOKLIGHT_ENVIRONMENT", "").strip().lower() != "production":
            raise ValueError("Contact delivery unavailable in this environment")
        _mailgun({"from": sender, "to": recipient, "h:Reply-To": str(payload.email),
                  "subject": subject, "text": content})
        return

    host = os.getenv("HOOKLIGHT_MAILPIT_HOST", "mailpit").strip()
    if host not in {"mailpit", "127.0.0.1", "localhost", "::1"}:
        raise ValueError("Contact capture requires Mailpit")
    port = int(os.getenv("HOOKLIGHT_MAILPIT_PORT", "1025"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid Mailpit port")
    message = EmailMessage()
    message["From"], message["To"] = sender, recipient
    message["Reply-To"], message["Subject"] = str(payload.email), subject
    message.set_content(content)
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        smtp.send_message(message)


@router.post("/v1/public/contact", status_code=202, dependencies=[Depends(limited)])
async def contact(request: Request) -> dict[str, bool]:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "El formulario requiere un envío en formato JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(body) > MAX_BODY:
            raise HTTPException(413, "El mensaje es demasiado largo.")
        body.extend(chunk)
    try:
        payload = ContactRequest.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Revisá los datos y aceptá la política de privacidad.") from None
    if payload.website:
        raise HTTPException(400, "No pudimos aceptar el envío.")
    try:
        await run_in_threadpool(deliver, payload)
    except (OSError, ValueError, http.client.HTTPException, smtplib.SMTPException):
        raise HTTPException(503, "Por ahora no pudimos enviar tu consulta. Volvé a intentar.") from None
    return {"received": True}
