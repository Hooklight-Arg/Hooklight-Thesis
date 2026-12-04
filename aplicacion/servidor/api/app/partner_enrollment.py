"""B4 · Inscripción de partners por invitación de Hooklight (migración 093).

Circuito LOCAL, como las invitaciones de empresas (B2):
1. Hooklight (administración de plataforma) carga el correo de un interesado: se emite un
   enlace personal de 7 días y sale el correo de invitación.
2. El interesado completa la inscripción (mismo diseño y lógica que el formulario
   institucional) y acepta los Términos del Programa de Partners.
3. Hooklight aprueba o rechaza. Al aprobar se crean la organización partner (perfil,
   suscripción «Clientes» y revisión aprobada con la función canónica) y su administrador,
   sin contraseña.
4. Sale la bienvenida con el enlace de activación (7 días, un solo uso): el administrador
   elige su contraseña y entra al panel Partner.

Los enlaces viajan en el fragmento (#) de la URL, así el token no llega a los registros del
servidor; en la base solo se guarda su huella SHA-256.
"""
import base64
import hashlib
import html
import json
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import EmailStr, Field, SecretStr, field_validator

from .auth import AuthPrincipal, require_platform_admin_access
from .domain_contracts import Contract
from .password_recovery import PrivateInputRoute
from .rate_limit import rate_limit
from .partner_commercial import TERMS as COMMERCIAL_TERMS
from typing import Literal

STATIC = Path(__file__).with_name('static')
from .partner_documents import TERMS_VERSION  # una sola fuente para la página, el PDF y la constancia
INVITE_DAYS = 7
ACTIVATION_DAYS = 7
PAGE_SIZE = 25
INVITE_PATH = '/partner/inscripcion#invite='
ACTIVATION_PATH = '/partner/activar#token='
TERMS_PATH = '/partner/inscripcion/terminos'
TOKEN_PATTERN = r'^[A-Za-z0-9_-]{43}$'
HEADERS = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}
UNAVAILABLE = ('Esta invitación ya no está disponible: venció, ya se usó o fue retirada. '
               'Si necesitás ayuda, escribí a soporte@hooklight.org.')
ACTIVATION_INVALID = 'El enlace de activación venció o ya fue usado. Pedile a Hooklight uno nuevo.'
REVIEW_REASON = 'Partner aprobado desde la inscripción del Programa de Partners.'

router = APIRouter(route_class=PrivateInputRoute)
limit_public = rate_limit(namespace='partner-enrollment', limit=60, window_seconds=600)


def _trim(value):
    return (value.strip() or None) if isinstance(value, str) else value


# ---------------------------------------------------------------- contratos

class InviteInput(Contract):
    contact_email: EmailStr = Field(max_length=254)
    contact_name: str | None = Field(default=None, max_length=160)
    message: str | None = Field(default=None, max_length=2000)

    @field_validator('contact_name', 'message', mode='before')
    @classmethod
    def trim(cls, value):
        return _trim(value)


class DecisionInput(Contract):
    note: str | None = Field(default=None, max_length=1000)

    @field_validator('note', mode='before')
    @classmethod
    def trim(cls, value):
        return _trim(value)


class RejectInput(Contract):
    note: str = Field(min_length=10, max_length=1000)

    @field_validator('note', mode='before')
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value


class TokenInput(Contract):
    token: str = Field(pattern=TOKEN_PATTERN, repr=False)


class ApplicationInput(TokenInput):
    partner_type: Literal['referred', 'reseller']
    legal_name: str = Field(min_length=2, max_length=180)
    cuit: str | None = Field(default=None, max_length=20)
    website: str | None = Field(default=None, max_length=200)
    industry: str | None = Field(default=None, max_length=120)
    country: str = Field(min_length=2, max_length=80)
    province: str = Field(min_length=1, max_length=120)
    department: str = Field(min_length=1, max_length=120)
    locality: str = Field(min_length=1, max_length=120)
    logo: str | None = Field(default=None, max_length=2796236)
    contact_name: str = Field(min_length=2, max_length=160)
    contact_role: str = Field(min_length=2, max_length=120)
    contact_email: EmailStr = Field(max_length=254)
    contact_phone: str | None = Field(default=None, max_length=50)
    accepts_terms: bool
    declares_authority: bool

    @field_validator('legal_name', 'cuit', 'website', 'industry', 'country', 'province', 'department', 'locality',
                     'logo', 'contact_name', 'contact_role', 'contact_phone', mode='before')
    @classmethod
    def trim(cls, value):
        return _trim(value)


class ActivationInput(TokenInput):
    new_password: SecretStr = Field(max_length=128)
    confirmation: SecretStr = Field(max_length=128)


# ---------------------------------------------------------------- infraestructura

def _local():
    from .runtime_config import is_local_environment, local_login_enabled
    if not (is_local_environment() and local_login_enabled()):
        raise HTTPException(404, 'La inscripción de partners está disponible en LOCAL.')


@contextmanager
def _db():
    from psycopg.rows import dict_row
    from .admin_audit import system_connect as connect
    url = os.getenv('HOOKLIGHT_DATABASE_URL', '').strip()
    if not url:
        raise HTTPException(503, 'La base de datos no está configurada.')
    with connect(url, row_factory=dict_row) as c:
        yield c


def _actor(c, principal):
    """Revalida en la base que quien opera sigue siendo administración de plataforma."""
    if principal.token_kind != 'user':
        raise HTTPException(403, 'Se requiere una sesión de usuario.')
    row = c.execute("""SELECT public.hooklight_platform_role(id) AS role, email,
        COALESCE(NULLIF(display_name, ''), email) AS name FROM app_users WHERE id = %s""",
        (principal.user_id,)).fetchone()
    if not row or row['role'] != 'platform_admin':
        raise HTTPException(403, 'Se requiere administración de plataforma.')
    return row


def _new_token():
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode('ascii')).hexdigest()


def _digest(token):
    return hashlib.sha256(token.encode('ascii')).digest()


def _audit(c, actor, user_id, action, enrollment_id, details, organization_id=None):
    c.execute("""INSERT INTO security_audit_logs(id, organization_id, actor_user_id, actor_email, actor_role,
        action, resource_type, resource_id, details)
        VALUES (%s, %s, %s, %s, 'platform_admin', %s, 'partner_enrollment', %s, %s::jsonb)""",
        (uuid4(), organization_id, user_id, actor['email'], action, str(enrollment_id),
         json.dumps(details, ensure_ascii=False)))


def _partner_activity(c, organization_id, user_id, email, role, action, enrollment_id, details):
    c.execute("""INSERT INTO partner_audit_logs(id, partner_organization_id, actor_user_id, actor_email, actor_role,
        action, resource_type, resource_id, details)
        VALUES (%s, %s, %s, %s, %s, %s, 'partner_enrollment', %s, %s::jsonb)""",
        (uuid4(), organization_id, user_id, email, role, action, enrollment_id,
         json.dumps(details, ensure_ascii=False)))


def _status(row):
    if row['decision'] == 'approved':
        return 'active' if row['activated_at'] else 'approved'
    if row['decision'] == 'rejected':
        return 'rejected'
    if row['submitted_at']:
        return 'submitted'
    if row['revoked_at']:
        return 'revoked'
    if row['expired']:
        return 'expired'
    return 'sent' if row['emailed'] else 'created'


def _present(row):
    status = _status(row)
    return {
        'id': str(row['id']), 'contact_email': row['contact_email'], 'contact_name': row['contact_name'],
        'message': row['message'], 'created_at': row['created_at'], 'created_by_name': row['created_by_name'],
        'expires_at': row['expires_at'], 'emailed': row['emailed'], 'submitted_at': row['submitted_at'],
        'application': row['application'], 'terms_version': row['terms_version'],
        'decided_at': row['decided_at'], 'decided_by_name': row['decided_by_name'], 'decision_note': row['decision_note'],
        'organization_id': str(row['organization_id']) if row['organization_id'] else None,
        'organization_name': row['organization_name'], 'admin_email': row['admin_email'],
        'activation_sent_at': row['activation_sent_at'], 'activated_at': row['activated_at'], 'status': status,
        'can_resend': status in {'created', 'sent', 'expired'},
        'can_revoke': status in {'created', 'sent', 'expired'},
        'can_decide': status == 'submitted',
        'can_resend_activation': status == 'approved',
    }


# ---------------------------------------------------------------- correos

def _date(value):
    if isinstance(value, datetime):
        return value.astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).strftime('%d/%m/%Y')
    return ''


def _e(text):
    return html.escape(str(text or ''), quote=True)


def _send(to_email, subject, title, paragraphs, button, link, notes, before='', after=''):
    """Correo de Hooklight con el mismo estilo que los de formularios (captura en Mailpit, LOCAL).
    Nunca hace fallar la operación: si no se pudo enviar, devuelve False y se puede reenviar."""
    from .client_emails import ACCENT, HOOKLIGHT_EMAIL, public_web_url
    from .client_report import report_logo
    from .email_transport import capture_email_in_mailpit
    from .models import LocalEmailCaptureRequest
    from .runtime_config import tracking_base_url
    logo, _ = report_logo()
    url = tracking_base_url().rstrip('/') + link
    web = public_web_url()
    body = (
        '<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px;color:#1d2433;line-height:1.55">'
        + f'<img src="{_e(logo)}" alt="Hooklight" width="145">'
        + f'<h1 style="font-size:22px;margin:22px 0 12px">{_e(title)}</h1>'
        + ''.join(f'<p>{paragraph}</p>' for paragraph in paragraphs) + before
        + f'<p style="margin:22px 0"><a href="{_e(url)}" style="background:{ACCENT};color:#fff;padding:12px 20px;'
          f'border-radius:8px;text-decoration:none;display:inline-block;font-weight:700">{_e(button)}</a></p>'
        + after + ''.join(f'<p style="font-size:14px;color:#4b5565">{note}</p>' for note in notes)
        + '<p>Saludos,<br><strong>Equipo de Hooklight</strong></p>'
        + '<p style="margin-top:28px;padding-top:14px;border-top:1px solid #e3e8ee;color:#8a94a6;font-size:12px">'
        + f'Programa de Partners de Hooklight · {HOOKLIGHT_EMAIL}'
        + (f' · <a href="{_e(web)}" style="color:#8a94a6">{_e(web)}</a>' if web else '') + '</p></div>')
    try:
        capture_email_in_mailpit(LocalEmailCaptureRequest(
            delivery_id=uuid4(), from_name='Hooklight', from_email=HOOKLIGHT_EMAIL, to_email=to_email,
            subject=subject[:240], html_body=body), os.environ.get('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))
        return True
    except Exception:
        return False


def _send_invitation(row, token):
    greeting = f'Hola, {_e(row["contact_name"])}:' if row['contact_name'] else 'Hola:'
    quote = ''
    if row['message']:
        quote = ('<blockquote style="margin:16px 0;padding:12px 16px;border-left:3px solid #086e61;'
                 f'background:#f3f7f6;white-space:pre-line">{_e(row["message"])}</blockquote>')
    return _send(
        row['contact_email'], 'Te invitamos a sumarte como partner de Hooklight', 'Programa de Partners de Hooklight',
        [greeting, 'Gracias por tu interés en el <strong>Programa de Partners de Hooklight</strong>. Para avanzar, '
         'completá tu inscripción desde el botón de abajo: vas a cargar los datos de tu empresa y aceptar los '
         'términos del programa.'],
        'Completar mi inscripción', INVITE_PATH + token,
        [f'El enlace es personal y vence el {_date(row["expires_at"])}. Cuando revisemos tu inscripción, te llega '
         'un correo para activar tu cuenta y elegir tu contraseña.',
         'Si no esperabas este correo, ignoralo. ¿Dudas? Respondé este correo y te contestamos en menos de 24 hs.'],
        before=quote)


def _send_welcome(application, admin_email, token, expires_at):
    from .runtime_config import tracking_base_url
    steps = [f'Entrá a tu panel de partner con este correo: <strong>{_e(admin_email)}</strong>.',
             'Invitá a tus clientes y aprobá sus simulaciones.',
             'Lanzá y seguí las campañas de tu cartera.',
             'Referí Guard, Verify y Academy a tus clientes: la comisión está en los Términos del Programa.']
    if application.get('partner_type') == 'referred':
        steps = [steps[0], 'Copiá tu código o link desde la sección Referidos.',
                 'Compartilo con las empresas que querés presentar a Hooklight.',
                 'Tu modalidad es Referido: 30% de comisión, sin costo de consola. El cliente paga el precio de lista.']
    elif application.get('partner_type') == 'reseller':
        steps[-1] = 'Tu modalidad es Revendedor / MSSP: 50% de comisión y consola USD 19 / mes. El cliente paga el precio de lista.'
    after = ('<h2 style="font-size:16px;margin:22px 0 8px">Primeros pasos</h2><ol style="padding-left:20px;margin:0">'
             + ''.join(f'<li style="margin:4px 0">{step}</li>' for step in steps) + '</ol>')
    guide = os.getenv('HOOKLIGHT_PARTNER_GUIDE_URL', '').strip()
    if guide.startswith(('http://', 'https://')):
        after += f'<p style="margin-top:14px"><a href="{_e(guide)}">Guía del partner: cómo usar tu panel paso a paso</a></p>'
    terms = tracking_base_url().rstrip('/') + TERMS_PATH
    terms += '?version=' + (TERMS_VERSION if application.get('partner_type') else '2026-11-17')
    after += (f'<p style="font-size:14px">Los <a href="{_e(terms)}">Términos del Programa de Partners</a> '
              'que aceptaste quedan siempre disponibles.</p>')
    return _send(
        admin_email, '¡Te damos la bienvenida al Programa de Partners de Hooklight!', 'Tu inscripción fue aprobada',
        [f'Hola, {_e(application["contact_name"])}:',
         f'La inscripción de <strong>{_e(application["legal_name"])}</strong> fue aprobada: ya sos parte del '
         'Programa de Partners de Hooklight. Para empezar, activá tu cuenta y elegí tu contraseña.'],
        'Activar mi cuenta y elegir contraseña', ACTIVATION_PATH + token,
        [f'El enlace de activación vence el {_date(expires_at)} y sirve una sola vez.',
         '¿Dudas? Respondé este correo y te contestamos en menos de 24 hs.'],
        after=after)


# ---------------------------------------------------------------- administración (Hooklight)

SELECT_ENROLLMENT = """SELECT e.*, e.expires_at <= now() AS expired, o.name AS organization_name, u.email AS admin_email
    FROM partner_enrollments e LEFT JOIN organizations o ON o.id = e.organization_id
    LEFT JOIN app_users u ON u.id = e.admin_user_id"""


@router.get('/v1/administration/partner-enrollments')
def list_enrollments(offset: int = Query(0, ge=0), principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    with _db() as c:
        _actor(c, principal)
        rows = c.execute(SELECT_ENROLLMENT + """
            ORDER BY (e.submitted_at IS NOT NULL AND e.decision IS NULL) DESC, e.created_at DESC, e.id DESC
            LIMIT %s OFFSET %s""", (PAGE_SIZE + 1, offset)).fetchall()
        pending = c.execute("""SELECT count(*) AS n FROM partner_enrollments
            WHERE submitted_at IS NOT NULL AND decision IS NULL""").fetchone()['n']
    return {'items': [_present(row) for row in rows[:PAGE_SIZE]], 'pending': pending,
            'next_offset': offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None}


def _deliver_invitation(enrollment_id, token):
    with _db() as c:
        row = c.execute(SELECT_ENROLLMENT + ' WHERE e.id = %s', (enrollment_id,)).fetchone()
    emailed = _send_invitation(row, token)
    with _db() as c:
        c.execute('UPDATE partner_enrollments SET emailed = %s, sent_at = CASE WHEN %s THEN now() ELSE sent_at END '
                  'WHERE id = %s', (emailed, emailed, enrollment_id))
    return {'id': str(enrollment_id), 'url': INVITE_PATH + token, 'expires_at': row['expires_at'],
            'emailed': emailed, 'sent_to': row['contact_email']}


@router.post('/v1/administration/partner-enrollments', status_code=201)
def invite(payload: InviteInput, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    token, token_hash = _new_token()
    email = str(payload.contact_email).lower()
    with _db() as c:
        actor = _actor(c, principal)
        if c.execute("""SELECT 1 FROM partner_enrollments WHERE lower(contact_email) = %s
                AND revoked_at IS NULL AND submitted_at IS NULL""", (email,)).fetchone():
            raise HTTPException(409, 'Ya hay una invitación abierta para ese correo: reenviala o revocala desde la lista.')
        enrollment_id = uuid4()
        c.execute("""INSERT INTO partner_enrollments(id, contact_email, contact_name, message, created_by,
            created_by_name, token_hash, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(days => %s))""",
            (enrollment_id, email, payload.contact_name, payload.message, principal.user_id, actor['name'],
             token_hash, INVITE_DAYS))
        _audit(c, actor, principal.user_id, 'partner_enrollment_invited', enrollment_id, {'contact_email': email})
    return _deliver_invitation(enrollment_id, token)


def _locked(c, enrollment_id):
    row = c.execute(SELECT_ENROLLMENT + ' WHERE e.id = %s FOR UPDATE OF e', (enrollment_id,)).fetchone()
    if not row:
        raise HTTPException(404, 'Inscripción inexistente.')
    return row


@router.post('/v1/administration/partner-enrollments/{enrollment_id}/resend')
def resend(enrollment_id: UUID, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    token, token_hash = _new_token()
    with _db() as c:
        actor = _actor(c, principal)
        row = _locked(c, enrollment_id)
        if row['submitted_at'] or row['revoked_at'] or row['decision']:
            raise HTTPException(409, 'Esta invitación ya no se puede reenviar.')
        c.execute("""UPDATE partner_enrollments SET token_hash = %s, expires_at = now() + make_interval(days => %s),
            emailed = false, sent_at = NULL WHERE id = %s""", (token_hash, INVITE_DAYS, enrollment_id))
        _audit(c, actor, principal.user_id, 'partner_enrollment_resent', enrollment_id,
               {'contact_email': row['contact_email']})
    return _deliver_invitation(enrollment_id, token)


@router.post('/v1/administration/partner-enrollments/{enrollment_id}/revoke')
def revoke(enrollment_id: UUID, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    with _db() as c:
        actor = _actor(c, principal)
        row = _locked(c, enrollment_id)
        if row['submitted_at'] or row['decision']:
            raise HTTPException(409, 'La inscripción ya llegó: aprobala o rechazala.')
        if not row['revoked_at']:
            c.execute("""UPDATE partner_enrollments SET revoked_at = now(), token_hash = NULL, expires_at = NULL
                WHERE id = %s""", (enrollment_id,))
            _audit(c, actor, principal.user_id, 'partner_enrollment_revoked', enrollment_id,
                   {'contact_email': row['contact_email']})
    return {'id': str(enrollment_id), 'status': 'revoked'}


@router.post('/v1/administration/partner-enrollments/{enrollment_id}/approve')
def approve(enrollment_id: UUID, payload: DecisionInput, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    token = secrets.token_urlsafe(32)
    with _db() as c:
        actor = _actor(c, principal)
        row = _locked(c, enrollment_id)
        if row['decision']:
            raise HTTPException(409, 'Esta inscripción ya fue resuelta.')
        if not row['submitted_at']:
            raise HTTPException(409, 'Todavía no llegó la inscripción: el partner tiene que completar el formulario.')
        app = row['application']
        email = app['contact_email'].lower()
        if c.execute('SELECT 1 FROM app_users WHERE lower(email) = %s', (email,)).fetchone():
            raise HTTPException(409, f'Ya existe una cuenta con el correo {email}. Pedile al partner otro correo '
                                     'o rechazá la inscripción.')
        if app.get('cuit') and c.execute('SELECT 1 FROM organizations WHERE cuit = %s', (app['cuit'],)).fetchone():
            raise HTTPException(409, 'Ya existe una organización con ese CUIT.')
        organization_id, user_id, subscription_id = uuid4(), uuid4(), uuid4()
        name = app['legal_name']
        # Organización: los triggers crean la clasificación, la revisión pendiente y la sede por defecto.
        c.execute("""INSERT INTO organizations(id, name, industry, country, province, department, cuit, logo_data_url)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (organization_id, name, app.get('industry') or 'Partner del Programa Hooklight', app['country'],
             app['province'], app['department'], app.get('cuit'), app.get('logo')))
        c.execute("""UPDATE organization_sites SET locality = %s, legacy_incomplete = false
            WHERE organization_id = %s AND is_default""", (app['locality'], organization_id))
        # Revisión aprobada con la misma función del operativo (deja historial y auditoría).
        c.execute("""SELECT set_config('hooklight.actor_user_id', %s, true), set_config('hooklight.token_kind', 'user', true),
            set_config('hooklight.read_scope', 'global', true), set_config('hooklight.organization_id', '', true)""",
            (str(principal.user_id),))
        version = c.execute('SELECT version FROM organization_reviews WHERE organization_id = %s',
                            (organization_id,)).fetchone()['version']
        c.execute('SELECT hooklight_review_organization(%s, %s, %s, %s, %s)',
                  (principal.user_id, organization_id, version, 'approved', REVIEW_REASON))
        # Perfil y suscripción de partner (plan «Clientes»), igual que los partners existentes.
        address = ', '.join(x for x in (app.get('locality'), app.get('department'), app.get('province'), app.get('country')) if x)
        details = {key: value for key, value in {
            'legal_name': name, 'industry': app.get('industry'), 'cuit': app.get('cuit'), 'website': app.get('website'),
            'phone': app.get('contact_phone'), 'support_email': email, 'address': address, 'logo': app.get('logo'),
            'responsible': f"{app['contact_name']} · {app['contact_role']}"}.items() if value}
        c.execute('INSERT INTO partner_portfolio_profiles(organization_id, details) VALUES (%s, %s::jsonb)',
                  (organization_id, json.dumps(details, ensure_ascii=False)))
        c.execute('INSERT INTO partner_commercial_profiles(organization_id,partner_type) VALUES(%s,%s)',
                  (organization_id,app.get('partner_type')))
        c.execute("""INSERT INTO entitlement_subscribers(id, kind, organization_id, plan_code)
            VALUES (%s, 'partner', %s, 'clients')""", (subscription_id, organization_id))
        c.execute("""INSERT INTO organization_entitlements(organization_id, subscription_id, email_analysis_enabled)
            VALUES (%s, %s, hooklight_subscription_guard(%s)) ON CONFLICT (organization_id) DO UPDATE SET
            subscription_id = EXCLUDED.subscription_id, email_analysis_enabled = EXCLUDED.email_analysis_enabled,
            updated_at = now()""", (organization_id, subscription_id, subscription_id))
        c.execute("""INSERT INTO entitlement_audit(actor_user_id, action, resource, before_value, after_value, reason)
            VALUES (%s, 'subscriber_created', %s, 'null'::jsonb, %s::jsonb, %s)""",
            (principal.user_id, str(subscription_id),
             json.dumps({'kind': 'partner', 'organization_id': str(organization_id), 'plan_code': 'clients'}),
             'Alta desde la inscripción de partners (B4).'))
        # Administrador del partner: cuenta LOCAL sin contraseña hasta que la active.
        c.execute("""INSERT INTO app_users(id, oidc_issuer, oidc_subject, email, display_name, is_active)
            VALUES (%s, 'hooklight-local', NULL, %s, %s, TRUE)""", (user_id, email, app['contact_name']))
        c.execute("""INSERT INTO organization_memberships(id, user_id, organization_id, role, is_active)
            VALUES (%s, %s, %s, 'partner_admin', TRUE)""", (uuid4(), user_id, organization_id))
        c.execute("""INSERT INTO partner_team_members(id, partner_organization_id, app_user_id, email, display_name,
            role, status, invited_by) VALUES (%s, %s, %s, %s, %s, 'partner_admin', 'active', %s)""",
            (uuid4(), organization_id, user_id, email, app['contact_name'], principal.user_id))
        expires_at = c.execute("""INSERT INTO partner_activation_tokens(digest, enrollment_id, user_id, expires_at)
            VALUES (%s, %s, %s, clock_timestamp() + make_interval(days => %s)) RETURNING expires_at""",
            (_digest(token), enrollment_id, user_id, ACTIVATION_DAYS)).fetchone()['expires_at']
        c.execute("""UPDATE partner_enrollments SET decision = 'approved', decided_by = %s, decided_by_name = %s,
            decided_at = now(), decision_note = %s, organization_id = %s, admin_user_id = %s,
            token_hash = NULL, expires_at = NULL WHERE id = %s""",
            (principal.user_id, actor['name'], payload.note, organization_id, user_id, enrollment_id))
        _audit(c, actor, principal.user_id, 'partner_enrollment_approved', enrollment_id,
               {'organization': name, 'admin_email': email}, organization_id)
        _partner_activity(c, organization_id, principal.user_id, actor['email'], 'platform_admin',
                          'partner.enrollment.approved', enrollment_id, {'organization': name})
    emailed = _send_welcome(app, email, token, expires_at)
    if emailed:
        with _db() as c:
            c.execute('UPDATE partner_enrollments SET activation_sent_at = now() WHERE id = %s', (enrollment_id,))
    return {'id': str(enrollment_id), 'status': 'approved', 'organization_id': str(organization_id),
            'organization_name': name, 'admin_email': email, 'emailed': emailed}


@router.post('/v1/administration/partner-enrollments/{enrollment_id}/reject')
def reject(enrollment_id: UUID, payload: RejectInput, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    with _db() as c:
        actor = _actor(c, principal)
        row = _locked(c, enrollment_id)
        if row['decision']:
            raise HTTPException(409, 'Esta inscripción ya fue resuelta.')
        if not row['submitted_at']:
            raise HTTPException(409, 'Todavía no llegó la inscripción: si ya no querés invitarlo, revocá la invitación.')
        c.execute("""UPDATE partner_enrollments SET decision = 'rejected', decided_by = %s, decided_by_name = %s,
            decided_at = now(), decision_note = %s, token_hash = NULL, expires_at = NULL WHERE id = %s""",
            (principal.user_id, actor['name'], payload.note, enrollment_id))
        _audit(c, actor, principal.user_id, 'partner_enrollment_rejected', enrollment_id,
               {'organization': (row['application'] or {}).get('legal_name')})
    return {'id': str(enrollment_id), 'status': 'rejected'}


@router.post('/v1/administration/partner-enrollments/{enrollment_id}/resend-activation')
def resend_activation(enrollment_id: UUID, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    _local()
    token = secrets.token_urlsafe(32)
    with _db() as c:
        actor = _actor(c, principal)
        row = _locked(c, enrollment_id)
        if row['decision'] != 'approved' or row['activated_at']:
            raise HTTPException(409, 'La cuenta ya está activa o la inscripción no fue aprobada.')
        if not row['admin_email']:
            raise HTTPException(409, 'La cuenta del administrador ya no existe.')
        c.execute("""UPDATE partner_activation_tokens SET used_at = clock_timestamp()
            WHERE user_id = %s AND used_at IS NULL""", (row['admin_user_id'],))
        expires_at = c.execute("""INSERT INTO partner_activation_tokens(digest, enrollment_id, user_id, expires_at)
            VALUES (%s, %s, %s, clock_timestamp() + make_interval(days => %s)) RETURNING expires_at""",
            (_digest(token), enrollment_id, row['admin_user_id'], ACTIVATION_DAYS)).fetchone()['expires_at']
        _audit(c, actor, principal.user_id, 'partner_enrollment_activation_resent', enrollment_id,
               {'admin_email': row['admin_email']}, row['organization_id'])
    emailed = _send_welcome(row['application'], row['admin_email'], token, expires_at)
    if emailed:
        with _db() as c:
            c.execute('UPDATE partner_enrollments SET activation_sent_at = now() WHERE id = %s', (enrollment_id,))
    return {'id': str(enrollment_id), 'emailed': emailed, 'sent_to': row['admin_email']}


# ---------------------------------------------------------------- público: inscripción

def _open(c, token, lock=False):
    row = c.execute('SELECT *, expires_at <= now() AS expired FROM partner_enrollments WHERE token_hash = %s'
                    + (' FOR UPDATE' if lock else ''), (hashlib.sha256(token.encode('ascii')).hexdigest(),)).fetchone()
    if not row or row['revoked_at'] or row['expired'] or row['decision']:
        raise HTTPException(410, UNAVAILABLE, headers=HEADERS)
    return row


@router.post('/v1/partner-enrollment/open')
def open_invitation(payload: TokenInput, request: Request, response: Response):
    _local()
    limit_public(request)
    response.headers.update(HEADERS)
    with _db() as c:
        row = _open(c, payload.token)
    result = {'contact_email': row['contact_email'], 'contact_name': row['contact_name'], 'expires_at': row['expires_at'],
              'already_submitted': row['submitted_at'] is not None, 'terms_version': TERMS_VERSION}
    if row['submitted_at'] is not None:
        # Quien vuelve a abrir su enlace puede descargar otra vez la constancia de lo que envió.
        result.update(_receipt(row['application'], row['id'], row['submitted_at'], row['terms_version']))
        result['contact_email'] = row['application'].get('contact_email') or row['contact_email']
    return result


def _receipt(application, enrollment_id, submitted_at, terms_version):
    from .partner_documents import build_enrollment_receipt, receipt_filename
    pdf = build_enrollment_receipt(application, enrollment_id, submitted_at, terms_version)
    return {'receipt_pdf_base64': base64.b64encode(pdf).decode('ascii'), 'receipt_filename': receipt_filename(enrollment_id)}


@router.post('/v1/partner-enrollment/submit')
def submit(payload: ApplicationInput, request: Request, response: Response):
    _local()
    limit_public(request)
    response.headers.update(HEADERS)
    if not (payload.accepts_terms and payload.declares_authority):
        raise HTTPException(422, 'Para inscribirte tenés que aceptar los Términos del Programa de Partners y '
                                 'declarar que representás a la empresa.')
    cuit = re.sub(r'\D', '', payload.cuit or '') or None
    if payload.cuit and (not cuit or len(cuit) != 11):
        raise HTTPException(422, 'El CUIT tiene que tener 11 números.')
    website = payload.website
    if website and not re.match(r'^https?://', website, re.I):
        website = 'https://' + website
    if website and not re.fullmatch(r'https?://[^\s/]+\.[^\s]+', website, re.I):
        raise HTTPException(422, 'Revisá el sitio web (por ejemplo, https://tuempresa.com).')
    logo = None
    if payload.logo:
        from .organization_logos import normalize_logo
        try:
            logo = normalize_logo(payload.logo)
        except ValueError as exc:
            raise HTTPException(422, str(exc) or 'El logo no es válido.') from exc
    application = {
        'partner_type': payload.partner_type, **COMMERCIAL_TERMS[payload.partner_type],
        'legal_name': payload.legal_name, 'cuit': cuit, 'website': website, 'industry': payload.industry,
        'country': payload.country, 'province': payload.province, 'department': payload.department,
        'locality': payload.locality, 'logo': logo, 'contact_name': payload.contact_name,
        'contact_role': payload.contact_role, 'contact_email': str(payload.contact_email).lower(),
        'contact_phone': payload.contact_phone, 'accepts_terms': True, 'declares_authority': True}
    with _db() as c:
        row = _open(c, payload.token, lock=True)
        if row['submitted_at']:
            raise HTTPException(409, 'Ya recibimos esta inscripción. Hooklight la está revisando.')
        if cuit and not c.execute('SELECT hooklight_valid_cuit(%s) AS ok', (cuit,)).fetchone()['ok']:
            raise HTTPException(422, 'El CUIT no es válido: revisá los números.')
        submitted_at = c.execute("""UPDATE partner_enrollments SET application = %s::jsonb, submitted_at = now(), terms_version = %s
            WHERE id = %s RETURNING submitted_at""", (json.dumps(application, ensure_ascii=False), TERMS_VERSION, row['id'])).fetchone()['submitted_at']
        c.execute("""INSERT INTO operator_notifications(kind, title)
            VALUES ('partner_enrollment_submitted', %s)""", (f'Nueva inscripción de partner: {payload.legal_name}'[:240],))
    return {'submitted': True, 'contact_email': application['contact_email'],
            **_receipt(application, row['id'], submitted_at, TERMS_VERSION)}


# ---------------------------------------------------------------- público: activación

def _activation(c, token, lock=False):
    return c.execute("""SELECT t.enrollment_id, u.id AS user_id, u.email, e.organization_id
        FROM partner_activation_tokens t JOIN app_users u ON u.id = t.user_id
        JOIN partner_enrollments e ON e.id = t.enrollment_id
        WHERE t.digest = %s AND t.used_at IS NULL AND t.expires_at > clock_timestamp()
          AND u.is_active AND u.oidc_issuer = 'hooklight-local' AND u.local_password_hash IS NULL
          AND e.decision = 'approved' AND e.activated_at IS NULL""" + (' FOR UPDATE OF t, u' if lock else ''),
        (_digest(token),)).fetchone()


@router.post('/v1/partner-enrollment/activation/check')
def activation_check(payload: TokenInput, request: Request, response: Response):
    _local()
    limit_public(request)
    response.headers.update(HEADERS)
    with _db() as c:
        row = _activation(c, payload.token)
    if not row:
        raise HTTPException(410, ACTIVATION_INVALID, headers=HEADERS)
    return {'available': True, 'email': row['email']}


@router.post('/v1/partner-enrollment/activation/complete')
def activation_complete(payload: ActivationInput, request: Request, response: Response):
    from .passwords import hash_password
    _local()
    limit_public(request)
    response.headers.update(HEADERS)
    new = payload.new_password.get_secret_value()
    if new != payload.confirmation.get_secret_value():
        raise HTTPException(422, 'Las contraseñas no coinciden.')
    try:
        new_hash = hash_password(new)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with _db() as c:
        row = _activation(c, payload.token, lock=True)
        if not row:
            raise HTTPException(410, ACTIVATION_INVALID, headers=HEADERS)
        c.execute("""UPDATE app_users SET local_password_hash = %s, local_password_changed_at = clock_timestamp()
            WHERE id = %s AND local_password_hash IS NULL""", (new_hash, row['user_id']))
        c.execute("""UPDATE partner_activation_tokens SET used_at = clock_timestamp()
            WHERE user_id = %s AND used_at IS NULL""", (row['user_id'],))
        c.execute('UPDATE partner_enrollments SET activated_at = now() WHERE id = %s', (row['enrollment_id'],))
        _partner_activity(c, row['organization_id'], row['user_id'], row['email'], 'partner_admin',
                          'partner.enrollment.activated', row['enrollment_id'], {})
    return {'activated': True, 'email': row['email']}


# ---------------------------------------------------------------- páginas y recursos

def _page(name):
    _local()
    return FileResponse(STATIC / name, headers=HEADERS)


@router.get('/partner/inscripcion', include_in_schema=False)
def enrollment_page():
    return _page('partner-enroll.html')


@router.get('/partner/inscripcion/terminos', include_in_schema=False)
def terms_page(version: Literal['2026-11-17','2026-11-26'] = TERMS_VERSION):
    from fastapi.responses import HTMLResponse
    from .partner_documents import terms_html_sections
    _local()
    page = (STATIC / 'partner-terms.html').read_text(encoding='utf-8')
    page = page.replace('<!--TERMS_SECTIONS-->', terms_html_sections(version)).replace('<!--TERMS_VERSION-->', version)
    page = page.replace('/partner/inscripcion/terminos.pdf', '/partner/inscripcion/terminos.pdf?version=' + version)
    return HTMLResponse(page, headers=HEADERS)


@router.get('/partner/inscripcion/terminos.pdf', include_in_schema=False)
def terms_pdf(version: Literal['2026-11-17','2026-11-26'] = TERMS_VERSION):
    from .partner_documents import build_partner_terms
    _local()
    return Response(build_partner_terms(version), media_type='application/pdf', headers={
        **HEADERS, 'Content-Disposition': 'attachment; filename="terminos_programa_partners_hooklight.pdf"'})


@router.get('/partner/activar', include_in_schema=False)
def activation_page():
    return _page('partner-activation.html')


@router.get('/partner/inscripcion/partner-enroll.js', include_in_schema=False)
def enrollment_script():
    return FileResponse(STATIC / 'partner-enroll.js', media_type='text/javascript', headers=HEADERS)


@router.get('/partner/inscripcion/intake-locations.js', include_in_schema=False)
def locations_script():
    return FileResponse(STATIC / 'intake-locations.js', media_type='text/javascript', headers=HEADERS)


@router.get('/partner/inscripcion/partner-localities.js', include_in_schema=False)
def localities_script():
    return FileResponse(STATIC / 'partner-localities.js', media_type='text/javascript', headers=HEADERS)


@router.get('/partner/activar/partner-activation.js', include_in_schema=False)
def activation_script():
    return FileResponse(STATIC / 'partner-activation.js', media_type='text/javascript', headers=HEADERS)


@router.get('/operator/partner-enrollment-admin.js', include_in_schema=False)
def admin_script():
    return FileResponse(STATIC / 'partner-enrollment-admin.js', media_type='text/javascript')
