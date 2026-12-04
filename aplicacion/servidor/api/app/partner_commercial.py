"""Commercial terms and referral attribution, independent from operational portfolios."""
import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, field_validator

from .auth import AuthPrincipal, require_partner_read_access, require_platform_admin_access
from .domain_contracts import Contract
from .entitlements import database

router = APIRouter()
INVALID_CODE = 'El código de Partner no es válido o ya no está activo.'
TERMS = {'referred': {'commission_percent': 30, 'pays_console': False, 'console_monthly_usd': 0},
         'reseller': {'commission_percent': 50, 'pays_console': True, 'console_monthly_usd': 19}}


@router.get('/v1/plans/partners')
def public_partner_plans():
    return [dict(code=code, name='Referido' if code == 'referred' else 'Revendedor / MSSP',
                 price_usd=terms['console_monthly_usd'], currency='USD', **terms)
            for code, terms in TERMS.items()]


def normalize_code(value):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError(INVALID_CODE)
    value = value.strip().upper()
    if not value:
        return None
    if not re.fullmatch(r'HL-[A-F0-9]{20}', value):
        raise ValueError(INVALID_CODE)
    return value


class ReferralFields(Contract):
    referral_code: str | None = Field(default=None, max_length=64)

    @field_validator('referral_code', mode='before')
    @classmethod
    def code(cls, value):
        return normalize_code(value)


class CommercialInput(Contract):
    partner_type: Literal['referred', 'reseller']


def resolve_code(connection, code, *, strict=True):
    if not code:
        return None
    try:
        code = normalize_code(code)
    except ValueError:
        if strict:
            raise HTTPException(422, INVALID_CODE) from None
        return None
    row = connection.execute('''SELECT p.*,o.name AS partner_name FROM partner_commercial_profiles p
        JOIN organizations o ON o.id=p.organization_id
        JOIN entitlement_subscribers s ON s.organization_id=p.organization_id AND s.kind='partner'
        WHERE p.referral_code=%s AND p.enabled AND p.partner_type IS NOT NULL AND s.active
          AND s.plan_code IS NOT NULL AND hooklight_client_visible(o.id)''', (code,)).fetchone()
    if not row and strict:
        raise HTTPException(422, INVALID_CODE)
    return row


def bind_client(connection, user_id, code, source):
    # A verified account's first attribution wins. Another code cannot move it.
    partner = resolve_code(connection, code, strict=False)
    if not partner:
        return
    connection.execute('''INSERT INTO partner_referral_clients
        (client_user_id,partner_organization_id,referral_code,partner_type,commission_percent,source)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(client_user_id) DO NOTHING''',
        (user_id,partner['organization_id'],partner['referral_code'],partner['partner_type'],partner['commission_percent'],source))


def bind_lead(connection, lead_id, code):
    partner = resolve_code(connection, code)
    if partner:
        connection.execute('''INSERT INTO partner_referral_leads
            (lead_id,partner_organization_id,referral_code,partner_type,commission_percent)
            VALUES(%s,%s,%s,%s,%s)''', (lead_id,partner['organization_id'],partner['referral_code'],partner['partner_type'],partner['commission_percent']))


def commercial_profile(connection, organization_id):
    row = connection.execute('SELECT * FROM partner_commercial_profiles WHERE organization_id=%s', (organization_id,)).fetchone()
    if not row:
        return None
    from .account_mail import site_origin
    origin = site_origin() or 'https://hooklight.org'
    return {**row, 'organization_id': str(row['organization_id']),
            'referral_link': origin.rstrip('/') + '/?ref=' + row['referral_code'],
            'registered_clients': connection.execute('SELECT count(*) AS n FROM partner_referral_clients WHERE partner_organization_id=%s', (organization_id,)).fetchone()['n'],
            'contact_leads': connection.execute('SELECT count(*) AS n FROM partner_referral_leads WHERE partner_organization_id=%s', (organization_id,)).fetchone()['n']}


@router.get('/v1/public/partner-referrals/{code}')
def public_referral(code: str, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    with database() as c:
        row = resolve_code(c, code)
    return {'code': row['referral_code'], 'partner_name': row['partner_name'], 'list_price_unchanged': True}


@router.get('/v1/partner/commercial')
def own_commercial(portfolio_id: UUID | None = Query(default=None), principal: AuthPrincipal = Depends(require_partner_read_access)):
    from .partner_portfolio import resolve_portfolio
    from .partner_repository import PartnerRepositoryError
    try:
        principal = resolve_portfolio(principal, portfolio_id)
    except PartnerRepositoryError as exc:
        raise HTTPException(exc.status_code,str(exc)) from None
    with database() as c:
        return commercial_profile(c, principal.organization_id)


@router.put('/v1/administration/partners/{organization_id}/commercial')
def update_commercial(organization_id: UUID, payload: CommercialInput, principal: AuthPrincipal = Depends(require_platform_admin_access)):
    from .entitlements import authority
    with database() as c:
        authority(c, principal)
        if not c.execute("SELECT 1 FROM entitlement_subscribers WHERE organization_id=%s AND kind='partner'", (organization_id,)).fetchone():
            raise HTTPException(404, 'Partner no disponible.')
        before = commercial_profile(c, organization_id)
        c.execute('''INSERT INTO partner_commercial_profiles(organization_id,partner_type) VALUES(%s,%s)
            ON CONFLICT(organization_id) DO UPDATE SET partner_type=excluded.partner_type,updated_at=now()''',
            (organization_id,payload.partner_type))
        from .entitlements import audit
        after = commercial_profile(c, organization_id)
        audit(c,principal,'partner_commercial_updated',organization_id,before,after,'Tipo comercial del Partner confirmado por administración.')
        return after


def check_console(principal, path, method):
    if principal.role == 'platform_admin' or not principal.organization_id:
        return
    with database() as c:
        row = c.execute('SELECT partner_type FROM partner_commercial_profiles WHERE organization_id=%s', (principal.organization_id,)).fetchone()
    if not row or row['partner_type'] != 'referred':
        return
    allowed = (method == 'GET' and path in {'/v1/partner/commercial','/v1/partner/portfolios','/v1/partner/profile','/v1/partner/account'}) or (
        path == '/v1/partner/profile' and method == 'PUT') or path.startswith('/v1/partner/account/')
    if not allowed:
        raise HTTPException(403, 'El Partner Referido tiene acceso a su ficha y referidos. La operación requiere Revendedor / MSSP.')
