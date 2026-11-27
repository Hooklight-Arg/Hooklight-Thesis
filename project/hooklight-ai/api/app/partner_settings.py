"""Self-service settings and allowlisted requests for Partner."""
from typing import Literal
from uuid import UUID

from pydantic import EmailStr, Field, HttpUrl, field_validator

from .cuit import OrganizationCUIT
from .domain_contracts import Contract
from .organization_logos import normalize_logo
from .partner_repository import PartnerRepositoryError, _audit, _partner_cursor
from .partner_portfolio import _client, _client_metrics_scope, resolve_portfolio


class ProfileInput(Contract):
    legal_name: str = Field(min_length=2,max_length=200)
    support_email: EmailStr
    phone: str = Field(default='',max_length=80)
    cuit: OrganizationCUIT = None
    website: HttpUrl | None = None
    address: str = Field(default='',max_length=240)
    responsible: str = Field(default='',max_length=160)
    industry: str = Field(default='',max_length=120)
    description: str = Field(default='',max_length=1200)
    logo: str | None = None

    @field_validator('logo')
    @classmethod
    def image(cls, value):
        return normalize_logo(value)


class ClientSettings(Contract):
    difficulty: Literal['baja','media','alta']
    reminders: bool


class CampaignNote(Contract):
    campaign_id: str = Field(min_length=1,max_length=240)
    note: str = Field(max_length=1200)


class PlanRequest(Contract):
    idempotency_key: UUID
    product: Literal['simulator']
    request: str = Field(min_length=10,max_length=1200)


def profile(principal, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT details FROM partner_portfolio_profiles WHERE organization_id=%s', (principal.organization_id,))
        row = cur.fetchone()
    from .entitlements import database
    from .partner_commercial import commercial_profile
    with database() as c:
        commercial = commercial_profile(c,principal.organization_id)
    return dict(details=row['details'] if row else {'legal_name':principal.organization_name}, commercial=commercial)


def update_profile(principal, payload):
    from psycopg.types.json import Jsonb

    principal = resolve_portfolio(principal)
    with _partner_cursor(principal) as cur:
        cur.execute("""INSERT INTO partner_portfolio_profiles(organization_id,details) VALUES(%s,%s)
          ON CONFLICT(organization_id) DO UPDATE SET details=excluded.details,updated_at=now()""",
          (principal.organization_id,Jsonb(payload.model_dump(mode='json'))))
        _audit(cur,principal,'partner.profile.updated','organization',principal.organization_id,{})
    return {'updated': True}


def client_settings(principal, client_id, payload=None):
    with _partner_cursor(principal) as cur:
        _client(cur,client_id)
        if payload is not None:
            cur.execute("""INSERT INTO partner_client_settings(portfolio_id,client_id,difficulty,reminders)
              VALUES(%s,%s,%s,%s) ON CONFLICT(client_id) DO UPDATE SET
              difficulty=excluded.difficulty,reminders=excluded.reminders""",
              (principal.organization_id,client_id,payload.difficulty,payload.reminders))
            _audit(cur,principal,'partner.client.settings_updated','partner_client',str(client_id),{})
        cur.execute('SELECT difficulty,reminders FROM partner_client_settings WHERE client_id=%s',(client_id,))
        return cur.fetchone() or dict(difficulty='media',reminders=True)


def request_plan(principal, client_id, payload):
    with _partner_cursor(principal) as cur:
        _client(cur,client_id)
        cur.execute("SELECT hooklight_submit_partner_plan_change(%s,%s,%s,%s) AS id",
                    (client_id,payload.idempotency_key,payload.product,payload.request))
        identity = cur.fetchone()['id']
    return {'requested': True,'id':identity}


def campaign_note(principal, client_id, payload):
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)',(client_id,))
        scope = cur.fetchone()
        if not scope:
            raise PartnerRepositoryError('Cliente no disponible en esta cartera.',404)
        owner = str(scope['organization_id'])
        with _client_metrics_scope(cur,principal.organization_id,owner):
            cur.execute("SELECT 1 FROM campaigns WHERE id=%s AND organization_id=%s AND status<>'archived'",
                        (payload.campaign_id,owner))
            if not cur.fetchone():
                raise PartnerRepositoryError('Campaña no disponible en esta cartera.',404)
        cur.execute("""INSERT INTO partner_campaign_notes(portfolio_id,client_id,campaign_id,note)
          VALUES(%s,%s,%s,%s) ON CONFLICT(client_id,campaign_id) DO UPDATE SET note=excluded.note""",
          (principal.organization_id,client_id,payload.campaign_id,payload.note))
        _audit(cur,principal,'partner.campaign.note_updated','partner_client',str(client_id),
               {'campaign_id':payload.campaign_id})
    return {'updated':True}
