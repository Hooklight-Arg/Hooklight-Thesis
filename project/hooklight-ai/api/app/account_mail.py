"""Transactional account messages, independent of contact and campaigns."""
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

from .runtime_config import is_local_environment, read_secret


def configured_origin(name: str) -> str:
    value = os.getenv(name, "").strip().rstrip("/")
    if not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", value):
        return ""
    parsed = urlsplit(value)
    if parsed.scheme == "https" or (is_local_environment() and parsed.hostname in {"localhost", "127.0.0.1"}):
        return value
    return ""


def site_origin() -> str:
    return configured_origin("HOOKLIGHT_ACCOUNT_WEB_ORIGIN")


def mail_enabled() -> bool:
    if not site_origin():
        return False
    if is_local_environment():
        return os.getenv("HOOKLIGHT_ACCOUNT_MAIL_MODE") == "mailpit"
    return (
        os.getenv("HOOKLIGHT_ENVIRONMENT") == "production"
        and os.getenv("HOOKLIGHT_ACCOUNT_MAIL_MODE") == "smtp"
        and all(os.getenv("HOOKLIGHT_ACCOUNT_SMTP_" + key) for key in ("HOST", "USERNAME", "FROM"))
        and bool(os.getenv("HOOKLIGHT_ACCOUNT_SMTP_PASSWORD") or os.getenv("HOOKLIGHT_ACCOUNT_SMTP_PASSWORD_FILE"))
    )


def send_account_link(email: str, *, fragment: str, token: str, subject: str, instruction: str) -> None:
    url = f"{site_origin()}/#{fragment}={token}"
    send_account_message(email, subject=subject,
        text=f"{instruction}\n\n{url}\n\nEl enlace vence en 1 hora y sirve una sola vez.\n"
             "Si no lo pediste, podés ignorar este correo.\n")


def send_account_message(email: str, *, subject: str, text: str) -> None:
    """Shared verified TLS/SMTP transport for transactional account messages."""
    if not mail_enabled():
        raise ValueError("Account mail unavailable")
    message = EmailMessage()
    message["To"] = email
    message["Subject"] = subject
    message.set_content(text)
    if is_local_environment():
        host = os.getenv("HOOKLIGHT_MAILPIT_HOST", "mailpit").strip()
        if host not in {"mailpit", "127.0.0.1", "localhost", "::1"}:
            raise ValueError("Account mail in LOCAL requires Mailpit")
        message["From"] = "Hooklight <soporte@hooklight.org>"
        with smtplib.SMTP(host, int(os.getenv("HOOKLIGHT_MAILPIT_PORT", "1025")), timeout=10) as smtp:
            smtp.send_message(message)
        return

    message["From"] = os.environ["HOOKLIGHT_ACCOUNT_SMTP_FROM"]
    with smtplib.SMTP_SSL(os.environ["HOOKLIGHT_ACCOUNT_SMTP_HOST"],
                         int(os.getenv("HOOKLIGHT_ACCOUNT_SMTP_PORT", "465")),
                         timeout=10, context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["HOOKLIGHT_ACCOUNT_SMTP_USERNAME"],
                   read_secret("HOOKLIGHT_ACCOUNT_SMTP_PASSWORD", "HOOKLIGHT_ACCOUNT_SMTP_PASSWORD_FILE"))
        smtp.send_message(message)
