"""Correos de formulario a empresas cliente (LOCAL, captura en Mailpit).

Dos tipos: «invitation» (empresa nueva, formulario completo) y «renewal»
(nueva simulación, formulario de renovación). Si la empresa es de un partner,
el correo sale con su nombre, su logo y su soporte; Hooklight queda al pie.
El remitente es siempre una dirección de Hooklight («{Partner} vía Hooklight»)
con Responder a el soporte del partner: no se suplanta el dominio del partner.
"""
import html
import os
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

HOOKLIGHT_EMAIL = 'soporte@hooklight.org'
ACCENT = '#086e61'


def public_web_url():
    from .runtime_config import is_local_environment
    return os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL', 'http://127.0.0.1:8765' if is_local_environment() else '').rstrip('/')


def partner_brand(cursor, portfolio_id):
    """Marca del partner leída con su propio contexto RLS (o None)."""
    if not portfolio_id:
        return None
    cursor.execute("""SELECT o.name, p.details FROM organizations o
                      LEFT JOIN partner_portfolio_profiles p ON p.organization_id = o.id
                      WHERE o.id = %s""", (str(portfolio_id),))
    row = cursor.fetchone() or {}
    details = row.get('details') or {}
    name = (details.get('legal_name') or row.get('name') or '').strip()
    if not name:
        return None
    return {'name': name, 'support_email': (details.get('support_email') or '').strip() or None,
            'phone': (details.get('phone') or '').strip() or None,
            'website': str(details.get('website') or '').strip() or None,
            'logo': details.get('logo') if str(details.get('logo') or '').startswith('data:image/') else None}


def _date(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if isinstance(value, datetime):
        return value.astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).strftime('%d/%m/%Y')
    return ''


def build(kind, *, contact_name, company, link, expires_at, partner=None, message=None):
    e = lambda text: html.escape(str(text or ''), quote=True)
    sender = partner['name'] if partner else 'Hooklight'
    if partner and partner.get('logo'):
        header = f'<img src="{e(partner["logo"])}" alt="{e(sender)}" style="max-height:56px;max-width:200px">'
    elif partner:
        header = f'<p style="font-size:20px;font-weight:700;margin:0">{e(sender)}</p>'
    else:
        from .client_report import report_logo
        logo, _ = report_logo()
        header = f'<img src="{e(logo)}" alt="Hooklight" width="145">' if logo else '<p style="font-size:20px;font-weight:700;margin:0">Hooklight</p>'
    company_text = company or 'tu empresa'
    if kind == 'invitation':
        subject = f'{sender}: formulario para coordinar una simulación de concientización'
        title = 'Formulario para coordinar una simulación'
        intro = (f'{e(sender)} te comparte el formulario para coordinar una simulación de concientización '
                 f'sobre phishing en {e(company_text)}. Ahí se cargan los datos de la empresa, las personas que van '
                 'a participar y el período autorizado. Al enviarlo queda la constancia de la autorización.')
    else:
        subject = f'Nueva simulación para {company_text}'
        title = f'Nueva simulación para {e(company_text)}'
        intro = (f'Como acordamos, te compartimos el formulario para coordinar una nueva simulación de '
                 f'concientización en {e(company_text)}. Trae los datos de la vez anterior: solo confirmás '
                 'lo que sigue igual y corregís lo que cambió. Al enviarlo se renueva la autorización.')
    quote = ''
    if message:
        quote = (f'<blockquote style="margin:16px 0;padding:12px 16px;border-left:3px solid {ACCENT};'
                 f'background:#f3f7f6;white-space:pre-line">{e(message)}</blockquote>')
    if partner:
        contact = ' · '.join(filter(None, [partner.get('support_email'), partner.get('phone')]))
        support = (f'<p>¿Dudas? Escribile a {e(sender)}'
                   + (f': {e(contact)}' if contact else ' respondiendo este correo') + '.</p>')
        sign = f'<p>Saludos,<br><strong>{e(sender)}</strong></p>'
    else:
        support = '<p>¿Dudas? Respondé este correo y te contestamos en menos de 24 hs.</p>'
        sign = '<p>Saludos,<br><strong>Equipo de Hooklight</strong></p>'
    web = public_web_url()
    footer = ('<p style="margin-top:28px;padding-top:14px;border-top:1px solid #e3e8ee;color:#8a94a6;font-size:12px">'
              f'Formulario gestionado por Hooklight · {HOOKLIGHT_EMAIL}'
              + (f' · <a href="{e(web)}" style="color:#8a94a6">{e(web)}</a>' if web else '') + '</p>')
    body = (
        '<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px;color:#1d2433;line-height:1.55">'
        + header + f'<h1 style="font-size:22px;margin:22px 0 12px">{title}</h1>'
        + f'<p>Hola, {e(contact_name or "equipo")}:</p><p>{intro}</p>' + quote
        + f'<p style="margin:22px 0"><a href="{e(link)}" style="background:{ACCENT};color:#fff;padding:12px 20px;'
          'border-radius:8px;text-decoration:none;display:inline-block;font-weight:700">Completar el formulario</a></p>'
        + f'<p style="font-size:14px;color:#4b5565">El enlace es personal y vence el {_date(expires_at)}.</p>'
        + support + sign + footer + '</div>'
    )
    return subject, body


def send(kind, *, to_email, contact_name, company, url, expires_at, partner=None, message=None):
    """Envía el correo y devuelve (enviado, destinatario). Nunca hace fallar la emisión del enlace."""
    from .email_transport import capture_email_in_mailpit
    from .models import LocalEmailCaptureRequest
    from .runtime_config import tracking_base_url

    recipient = (to_email or '').strip()
    if not recipient:
        return False, None
    link = tracking_base_url().rstrip('/') + url
    subject, body = build(kind, contact_name=contact_name, company=company, link=link,
                          expires_at=expires_at, partner=partner, message=message)
    reply_to = partner.get('support_email') if partner else None
    try:
        capture_email_in_mailpit(LocalEmailCaptureRequest(
            delivery_id=uuid4(), from_name=(f'{partner["name"]} vía Hooklight' if partner else 'Hooklight')[:160],
            from_email=HOOKLIGHT_EMAIL, reply_to=reply_to, to_email=recipient, subject=subject[:240], html_body=body),
            os.environ.get('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))
        return True, recipient
    except Exception:
        # Fuera de LOCAL/Mailpit no hay transporte: el enlace copiado sigue sirviendo.
        return False, recipient
