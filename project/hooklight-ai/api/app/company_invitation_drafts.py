"""Invitaciones a empresas nuevas (B2): enlace privado de un solo uso + correo.

Las crea Hooklight (cliente de Hooklight) o un partner (cliente de su cartera).
El enlace abre el formulario de empresa nueva; la solicitud la revisa quien
invitó. Fuera de LOCAL se guarda solo el borrador, sin enlace ni correo,
porque el circuito de solicitudes del panel es LOCAL (ver 089).
"""

import hashlib
import secrets
from uuid import uuid4

from pydantic import EmailStr, Field, field_validator

from .domain_contracts import Contract
from .partner_repository import PartnerRepositoryError, _partner_cursor


PAGE_SIZE = 25
LINK_PREFIX = '/intake/intake.html#invite='


class InvitationDraftInput(Contract):
    company_name: str | None = Field(default=None, max_length=200)
    contact_email: EmailStr = Field(max_length=254)
    message: str | None = Field(default=None, max_length=2000)

    @field_validator('company_name', 'message', mode='before')
    @classmethod
    def trim_optional_fields(cls, value):
        return (value.strip() or None) if isinstance(value, str) else value


def draft_scope(principal):
    if principal.token_kind != 'user':
        raise PartnerRepositoryError('Se requiere una sesión de usuario.', 403)
    if principal.role == 'platform_admin':
        return None
    if principal.role in {'partner_admin', 'partner_manager'} and principal.organization_id:
        return principal.organization_id
    raise PartnerRepositoryError('Tu rol no tiene acceso a las invitaciones.', 403)


def _status(row, request_state):
    if row.get('organization_id'):
        return 'company_created'
    if row.get('request_id'):
        return {'pending': 'form_received', 'correction_requested': 'correction_requested',
                'rejected': 'rejected', 'approved': 'in_review', 'linked': 'company_created'}.get(request_state, 'form_received')
    if row.get('revoked_at'):
        return 'revoked'
    if not row.get('token_hash'):
        return 'draft'
    if row.get('expired'):
        return 'expired'
    return 'sent' if row.get('sent_at') else 'created'


def list_drafts(principal, offset, origin='own'):
    """origin (solo Hooklight): own = de Hooklight, partners = de las carteras, all = todas."""
    scope = draft_scope(principal)
    if scope is not None or origin not in {'partners', 'all'}:
        where, params = 'd.portfolio_id IS NOT DISTINCT FROM %s::uuid', [scope]
    elif origin == 'partners':
        where, params = 'd.portfolio_id IS NOT NULL', []
    else:
        where, params = 'true', []
    with _partner_cursor(principal) as cur:
        cur.execute(f"""
            SELECT d.id, d.company_name, d.contact_email, d.created_by_name, d.created_at, d.portfolio_id,
                   o.name AS partner_name, d.token_hash, d.expires_at, d.sent_at, d.emailed, d.revoked_at,
                   d.request_id, d.organization_id, d.expires_at <= now() AS expired, s.state AS request_state
            FROM company_invitation_drafts d
            LEFT JOIN organizations o ON o.id = d.portfolio_id
            LEFT JOIN hooklight_invitation_request_states() s ON s.invitation = d.id
            WHERE {where}
            ORDER BY d.created_at DESC, d.id DESC LIMIT %s OFFSET %s
        """, (*params, PAGE_SIZE + 1, offset))
        rows = cur.fetchall()
        portfolios = sorted({str(r['portfolio_id']) for r in rows if r['portfolio_id'] and not r['partner_name']})
        if scope is None and portfolios:
            # Nombres de las carteras con la lectura global de administrador (043), sin contexto de organización.
            cur.execute("SELECT set_config('hooklight.organization_id','',true), set_config('hooklight.read_scope','global',true)")
            cur.execute('SELECT id::text, name FROM organizations WHERE id = ANY(%s::uuid[])', (portfolios,))
            names = {r['id']: r['name'] for r in cur.fetchall()}
            for r in rows:
                if r['portfolio_id'] and not r['partner_name']:
                    r['partner_name'] = names.get(str(r['portfolio_id']))
    items = []
    for row in rows[:PAGE_SIZE]:
        status = _status(row, row.pop('request_state'))
        row.pop('token_hash')
        row.pop('expired')
        items.append({**row, 'status': status,
                      'can_resend': status in {'draft', 'created', 'sent', 'expired'},
                      'can_revoke': status in {'created', 'sent', 'expired', 'draft'}})
    return {'items': items, 'next_offset': offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None}


def _issue_and_send(principal, scope, invitation_id, token, expires_at, company_name, contact_email, message):
    from .client_emails import partner_brand, send
    with _partner_cursor(principal) as cur:
        partner = partner_brand(cur, scope)
    url = LINK_PREFIX + token
    emailed, sent_to = send('invitation', to_email=contact_email, contact_name=None, company=company_name,
                            url=url, expires_at=expires_at, partner=partner, message=message)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT hooklight_invitation_mark_sent(%s, %s)', (str(invitation_id), emailed))
    return {'id': str(invitation_id), 'url': url, 'expires_at': expires_at, 'emailed': emailed, 'sent_to': sent_to}


def create_draft(principal, payload):
    from .runtime_config import is_local_environment
    scope = draft_scope(principal)
    token = secrets.token_urlsafe(32) if is_local_environment() else None
    with _partner_cursor(principal) as cur:
        cur.execute("""
            INSERT INTO company_invitation_drafts
                (id, portfolio_id, created_by, created_by_name, company_name, contact_email, message, token_hash, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() + interval '7 days' END)
            RETURNING id, expires_at
        """, (uuid4(), scope, principal.user_id, principal.email, payload.company_name, str(payload.contact_email),
              payload.message, hashlib.sha256(token.encode()).hexdigest() if token else None, bool(token)))
        row = cur.fetchone()
    if not token:
        return {'id': str(row['id']), 'url': None, 'expires_at': None, 'emailed': False, 'sent_to': None}
    return _issue_and_send(principal, scope, row['id'], token, row['expires_at'],
                           payload.company_name, str(payload.contact_email), payload.message)


def resend(principal, invitation_id):
    from .runtime_config import is_local_environment
    scope = draft_scope(principal)
    if not is_local_environment():
        raise PartnerRepositoryError('Las invitaciones con enlace están disponibles en LOCAL.', 404)
    token = secrets.token_urlsafe(32)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT hooklight_invitation_reissue(%s, %s) AS result',
                    (str(invitation_id), hashlib.sha256(token.encode()).hexdigest()))
        result = cur.fetchone()['result']
        cur.execute('SELECT company_name, contact_email, message FROM company_invitation_drafts WHERE id = %s',
                    (str(invitation_id),))
        draft = cur.fetchone()
    return _issue_and_send(principal, scope, invitation_id, token, result['expires_at'],
                           draft['company_name'], draft['contact_email'], draft['message'])


def revoke(principal, invitation_id):
    draft_scope(principal)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT hooklight_invitation_revoke(%s)', (str(invitation_id),))
    return {'id': str(invitation_id), 'status': 'revoked'}
