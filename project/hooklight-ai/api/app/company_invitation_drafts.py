"""Administrative invitation drafts scoped independently of simulation intake."""

from uuid import uuid4

from pydantic import EmailStr, Field, field_validator

from .domain_contracts import Contract
from .partner_repository import PartnerRepositoryError, _partner_cursor


PAGE_SIZE = 25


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


def list_drafts(principal, offset):
    scope = draft_scope(principal)
    with _partner_cursor(principal) as cur:
        cur.execute("""
            SELECT id, company_name, contact_email, created_by_name, created_at
            FROM company_invitation_drafts
            WHERE portfolio_id IS NOT DISTINCT FROM %s::uuid
            ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s
        """, (scope, PAGE_SIZE + 1, offset))
        rows = cur.fetchall()
    return {'items': rows[:PAGE_SIZE], 'next_offset': offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None}


def create_draft(principal, payload):
    scope = draft_scope(principal)
    with _partner_cursor(principal) as cur:
        cur.execute("""
            INSERT INTO company_invitation_drafts
                (id, portfolio_id, created_by, created_by_name, company_name, contact_email, message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (uuid4(), scope, principal.user_id, principal.email,
              payload.company_name, str(payload.contact_email), payload.message))
        return cur.fetchone()
