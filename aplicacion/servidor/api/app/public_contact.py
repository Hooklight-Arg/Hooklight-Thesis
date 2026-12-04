"""Public acquisition leads and fixed-recipient server-side contact mail."""

import base64
import http.client
import os
import re
import secrets
import smtplib
from email.message import EmailMessage
from html import escape
from html.parser import HTMLParser
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, TypeAdapter, ValidationError, field_validator, model_validator
from psycopg import Error as DatabaseError
from starlette.concurrency import run_in_threadpool

from .rate_limit import rate_limit
from .runtime_config import is_local_environment, read_secret
from .admin_audit import system_connect as connect
from .auth import AuthPrincipal, require_authenticated_user
from .partner_commercial import ReferralFields
from .subscription_addons import AddonSelection, PackCount


router = APIRouter()
limited = rate_limit(namespace="public-contact", limit=5, window_seconds=3600, private=True)
MAX_BODY = 20_000
address = TypeAdapter(EmailStr)

TOPICS = {
    "plus": "Plus",
    "pro": "Pro",
    "partner_referred": "Partner Referido",
    "partner_reseller": "Partner Revendedor",
    "verify": "Revisar un mensaje, enlace o comprobante",
    "guard": "Conocer la extensión para Gmail",
    "simulator": "Hacer una simulación en mi organización",
    "academy": "Practicar con Academy",
    "partner": "Ofrecer Hooklight a mis clientes",
    "privacy": "Una consulta sobre mis datos",
    "other": "Otra consulta",
}


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.blocked = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.blocked = tag

    def handle_endtag(self, tag):
        if tag == self.blocked:
            self.blocked = None

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def plain_text(value: str) -> str:
    parser = _PlainText()
    parser.feed(value)
    parser.close()
    # Escaping residual angle brackets also covers malformed/encoded markup.
    text = "".join(parser.parts)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return escape(text, quote=False).strip()


class ContactRequest(ReferralFields):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=100)
    email: EmailStr = Field(max_length=254)
    need: Literal["plus", "pro", "verify", "guard", "simulator", "academy", "partner", "partner_referred", "partner_reseller", "privacy", "other"]
    pro_size: int | None = Field(default=None, strict=True, ge=1, le=1_000_000)
    message: str = Field(min_length=10, max_length=2000)
    privacy_accepted: Literal[True]
    website: str = Field(default="", max_length=200)
    addon_selection: dict[str, PackCount] = Field(default_factory=dict, max_length=2)

    @field_validator('addon_selection')
    @classmethod
    def addon_counts(cls, value):
        if any(type(count) is not int or not 1 <= count <= 100 for count in value.values()):
            raise ValueError('Las cantidades deben ser enteras de 1 a 100.')
        return value

    @field_validator("name", "email", mode="before")
    @classmethod
    def no_header_injection(cls, value):
        if isinstance(value, str) and any(char in value for char in "\r\n\x00"):
            raise ValueError("El nombre y el correo deben ocupar una sola línea.")
        return value

    @field_validator("name", "message", mode="before")
    @classmethod
    def sanitize(cls, value):
        return plain_text(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def size_requires_pro(self):
        if self.pro_size is not None and self.need != "pro":
            raise ValueError("La cantidad de personas corresponde al plan Pro.")
        return self


def _database():
    url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not url:
        raise ValueError("Contact database is not configured")
    return connect(url, connect_timeout=3)


def save_lead(payload: ContactRequest, client_user_id=None) -> str:
    lead_id = str(uuid4())
    with _database() as connection:
        if payload.addon_selection:
            from psycopg.rows import dict_row
            with connection.cursor(row_factory=dict_row) as cursor:
                AddonSelection.validate_selection(cursor, payload.addon_selection)
        connection.execute("""
            INSERT INTO public_contact_leads
                (id, name, email, need, pro_size, message, privacy_accepted)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (lead_id, payload.name, str(payload.email), payload.need, payload.pro_size,
              payload.message, payload.privacy_accepted))
        if payload.addon_selection:
            from psycopg.types.json import Jsonb
            connection.execute('UPDATE public_contact_leads SET addon_selection=%s WHERE id=%s',
                               (Jsonb(payload.addon_selection), lead_id))
        if payload.referral_code:
            from psycopg.rows import dict_row
            from .partner_commercial import bind_lead, bind_client
            with connection.cursor(row_factory=dict_row) as cursor:
                bind_lead(cursor, lead_id, payload.referral_code)
                if client_user_id:
                    bind_client(cursor,client_user_id,payload.referral_code,'contact')
    return lead_id


def mark_delivery(lead_id: str, status: str) -> None:
    with _database() as connection:
        connection.execute("""
            UPDATE public_contact_leads SET delivery_status = %s,
                delivered_at = CASE WHEN %s = 'sent' THEN now() ELSE NULL END
            WHERE id = %s
        """, (status, status, lead_id))


@router.get("/v1/public/contact/profile")
def contact_profile(response: Response, principal: AuthPrincipal = Depends(require_authenticated_user)):
    response.headers["Cache-Control"] = "no-store"
    try:
        with _database() as connection:
            row = connection.execute("SELECT display_name FROM app_users WHERE id = %s",
                                     (principal.user_id,)).fetchone()
    except (DatabaseError, ValueError):
        raise HTTPException(503, "No pudimos consultar tus datos de contacto.") from None
    return {"name": plain_text(row[0] or "") if row else "", "email": principal.email}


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
    recipient = "hooklightar@gmail.com"
    local = is_local_environment()
    default_sender = "contacto@hooklight.org" if local else ""
    sender = address.validate_python(os.getenv("HOOKLIGHT_CONTACT_FROM", default_sender).strip())
    subject = "Consulta recibida desde el sitio de Hooklight"
    content = (
        f"Nombre: {payload.name}\nCorreo: {payload.email}\n"
        f"Consulta: {TOPICS[payload.need]}\n"
        + (f"Add-ons solicitados: {payload.addon_selection}\nActivación pendiente del equipo de Hooklight.\n" if payload.addon_selection else "")
        + (f"Código de Partner de origen: {payload.referral_code}\n" if payload.referral_code else "")
        + (f"Tamaño elegido: { {10: 'hasta 10', 50: '11–50', 100: '51–100'}.get(payload.pro_size, payload.pro_size)} personas\n" if payload.pro_size else "")
        + f"\n{payload.message}"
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
        authorization = request.headers.get('authorization')
        if payload.referral_code and authorization:
            principal = await run_in_threadpool(require_authenticated_user, authorization)
            if principal.email.lower() == str(payload.email).lower():
                lead_id = await run_in_threadpool(save_lead, payload, principal.user_id)
            else:
                lead_id = await run_in_threadpool(save_lead, payload)
        else:
            lead_id = await run_in_threadpool(save_lead, payload)
    except (DatabaseError, ValueError):
        raise HTTPException(503, "Por ahora no pudimos guardar tu consulta. Volvé a intentar.") from None
    try:
        await run_in_threadpool(deliver, payload)
    except (OSError, ValueError, http.client.HTTPException, smtplib.SMTPException):
        try:
            await run_in_threadpool(mark_delivery, lead_id, "failed")
        except (DatabaseError, ValueError):
            pass  # The durable pending lead remains available for review.
        raise HTTPException(503, "Por ahora no pudimos enviar tu consulta. Volvé a intentar.") from None
    try:
        await run_in_threadpool(mark_delivery, lead_id, "sent")
    except (DatabaseError, ValueError):
        raise HTTPException(503, "No pudimos confirmar el envío de tu consulta. Volvé a intentar.") from None
    return {"received": True}
