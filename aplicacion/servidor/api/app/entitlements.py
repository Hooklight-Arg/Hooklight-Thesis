"""Subscription authority. No UI flag or visitor UUID grants paid access."""
import json
import os
from contextlib import contextmanager
from datetime import timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from psycopg import sql
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .auth import (AuthPrincipal, require_authenticated_user, require_operator_read_access, require_partner_read_access, issue_access_token,
                   _membership_response)
from .auth_repository import Membership
from .models import AcademyAttemptRequest, OperatorOrganizationSwitchRequest, VerifyQuotaResponse
from .plan_pricing import ProQuote, quote_pro, quote_company
from . import internal_workspace as workspace
from .verify_anonymous_limits import anonymous_ip_actor,anonymous_ip_quota,record_anonymous_ip
from .subscription_addons import active_packs, balances, allocate, register_routes

PRODUCTS={'verify','guard','simulation','academy','metrics','partners'}
router=APIRouter()

@contextmanager
def database():
    try:
        from .admin_audit import system_connect as connect
        with connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
            yield c
    except psycopg.Error as exc:
        raise HTTPException(503,'No se pudo verificar el plan. Intentá nuevamente.') from exc

def admin(principal: AuthPrincipal=Depends(require_authenticated_user)):
    if principal.role!='platform_admin' or principal.token_kind!='user':
        raise HTTPException(403,'Solo platform_admin puede administrar planes y productos.')
    return principal

@router.get('/v1/administration/entitlements/guard-extension',include_in_schema=False)
def existing_guard_extension(p=Depends(admin)):
    from pathlib import Path
    with database() as c:authority(c,p)
    return FileResponse(Path(__file__).parent/'static/hooklight-guard-original.zip',
        media_type='application/zip',filename='hooklight-guard-gmail.zip')

def authority(c,p):
    row=c.execute('''SELECT 1 FROM app_users u WHERE u.id=%s AND lower(u.email)=lower(%s) AND hooklight_platform_role(u.id)='platform_admin' ''',(p.user_id,p.email)).fetchone()
    if not row or p.token_kind!='user': raise HTTPException(403,'La autoridad administrativa fue revocada.')

def snapshot(c,*,organization_id=None,user_id=None):
    # Context is explicit. An organization never inherits an operator's personal plan.
    if workspace.is_internal(organization_id):
        products=[r['code'] for r in c.execute('SELECT code FROM entitlement_products WHERE enabled AND code=ANY(%s) ORDER BY code',
                                            (list(workspace.PRODUCTS),))]
        return dict(subscriber=None, plan={'code':'internal','name':'Equipo Hooklight'}, products=products)
    if organization_id:
        row=c.execute('SELECT * FROM entitlement_subscribers WHERE organization_id=%s',(organization_id,)).fetchone()
    else:
        row=c.execute('SELECT * FROM entitlement_subscribers WHERE user_id=%s',(user_id,)).fetchone()
    if not row or not row['active'] or not row['plan_code']:
        return dict(subscriber=row,plan=None,products=[])
    plan=c.execute('SELECT * FROM entitlement_plans WHERE code=%s',(row['plan_code'],)).fetchone()
    products=[r['code'] for r in c.execute('''SELECT p.code FROM entitlement_products p
        WHERE p.enabled AND (p.code=ANY(%s) OR EXISTS (
            SELECT 1 FROM entitlement_plan_products pp WHERE pp.product_code=p.code AND pp.plan_code=%s)
            OR EXISTS(SELECT 1 FROM hooklight_addon_periods(%s) a WHERE a.product_code=p.code))
        ORDER BY p.code''', (personal_product_grants(row),row['plan_code'],row['id']))]
    if row.get('kind') == 'partner':
        commercial = c.execute('SELECT partner_type FROM partner_commercial_profiles WHERE organization_id=%s',
                               (row['organization_id'],)).fetchone()
        if commercial and commercial['partner_type'] == 'referred':
            products = [code for code in products if code == 'partners']
    return dict(subscriber=row,plan=plan,products=products)


def personal_product_grants(subscriber):
    if subscriber.get('evaluation'):
        return list(workspace.PRODUCTS)
    if subscriber['plan_code']=='free' and subscriber.get('demo_product'):
        return [subscriber['demo_product']]
    return []

def effective(principal):
    with database() as c:
        result=snapshot(c,organization_id=principal.organization_id,user_id=principal.user_id)
        if workspace.is_internal(principal.organization_id):
            result['plan']['name']=workspace.name(principal.role)
        return result

def require_product(principal,product):
    if product not in effective(principal)['products']:
        raise HTTPException(403,f'El plan del suscriptor no incluye {product}.')
    return principal

def require_organization_product(organization_id,product):
    with database() as c:
        if product not in snapshot(c,organization_id=organization_id)['products']:
            raise HTTPException(403,f'El plan del suscriptor no incluye {product}.')

def require_campaign_product(campaign_id,product='simulation'):
    with database() as c:
        row=c.execute('SELECT organization_id FROM campaigns WHERE id=%s',(campaign_id,)).fetchone()
        if not row: raise HTTPException(404,'Campaña inexistente.')
        if product not in snapshot(c,organization_id=row['organization_id'])['products']:
            raise HTTPException(403,f'El plan del suscriptor no incluye {product}.')

def personal_membership(user_id,email):
    with database() as c:
        return personal_membership_in_connection(c,user_id,email)


def personal_membership_in_connection(c,user_id,email):
    if not c.execute('''SELECT 1 FROM app_users u JOIN entitlement_subscribers s ON s.user_id=u.id
        WHERE u.id=%s AND lower(u.email)=lower(%s) AND u.is_active AND s.kind='person' ''',(user_id,email)).fetchone():
        return None
    allowed='guard' in snapshot(c,user_id=user_id)['products']
    return Membership(str(user_id),email,None,None,'member',allowed)

@router.post('/v1/auth/context/personal')
def personal_context(p=Depends(require_authenticated_user)):
    member=personal_membership(p.user_id,p.email)
    if not member or p.token_kind!='user': raise HTTPException(403,'No tenés un suscriptor personal.')
    return dict(access_token=issue_access_token(member),token_type='bearer',expires_in=3600,user=_membership_response(member))


@router.post('/v1/auth/context/internal-products')
def internal_product_context(p=Depends(require_authenticated_user)):
    from .auth import _token_lifetime_seconds
    from .admin_audit import system_connect as connect
    if p.role not in workspace.ROLES or p.token_kind!='user':
        raise HTTPException(403,'El espacio requiere una sesión del Equipo Hooklight.')
    with connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        member=workspace.membership(c,p.user_id,p.email)
        if not member or member.role!=p.role:
            raise HTTPException(403,'El espacio del equipo no está disponible para esta cuenta.')
        workspace.audit(c,member,'operator_entered_internal_workspace')
    lifetime=_token_lifetime_seconds()
    return dict(access_token=issue_access_token(member,lifetime=lifetime),token_type='bearer',expires_in=lifetime,user=_membership_response(member))


@router.post('/v1/auth/context/team-support')
def team_support_context(payload: OperatorOrganizationSwitchRequest,p=Depends(require_authenticated_user)):
    from dataclasses import replace
    from .auth import _token_lifetime_seconds
    from .auth_repository import list_accessible_organizations,switch_active_organization
    target=str(payload.organization_id)
    if p.role not in workspace.ROLES or p.token_kind!='user' or not any(
        row['organization_id']==target for row in list_accessible_organizations(p.user_id)):
        raise HTTPException(403,'La organización no está dentro de tu alcance de soporte.')
    member=switch_active_organization(user_id=p.user_id,email=p.email,organization_id=target)
    if not member or member.role!=p.role:
        raise HTTPException(403,'El alcance de soporte cambió.')
    member=replace(member,support=True)
    with database() as c:
        workspace.audit(c,member,'operator_entered_team_support')
    lifetime=_token_lifetime_seconds()
    return dict(access_token=issue_access_token(member,lifetime=lifetime),token_type='bearer',expires_in=lifetime,user=_membership_response(member))

@router.get('/v1/entitlements/me')
def my_entitlements(p=Depends(require_authenticated_user)):
    from .product_acquisition import acquisition_usage
    with database() as c:
        result = snapshot(c, organization_id=p.organization_id, user_id=p.user_id)
        if workspace.is_internal(p.organization_id):
            result['plan']['name'] = workspace.name(p.role)
        result['usage'] = acquisition_usage(c, p, result)
        return result


@router.get('/v1/operator/verify/activity')
def operator_verify_activity(principal=Depends(require_operator_read_access)):
    from .verify_repository import content_hash

    def counts(cursor, table, column, subject):
        statement = sql.SQL('''
            SELECT risk_level, count(*) AS total
            FROM {}
            WHERE {} = %s AND created_at >= now() - interval '30 days'
            GROUP BY risk_level
        ''').format(sql.Identifier(table), sql.Identifier(column))
        rows = cursor.execute(statement, (subject,)).fetchall()
        return {row['risk_level']: row['total'] for row in rows}

    with database() as c:
        access = snapshot(c, organization_id=principal.organization_id, user_id=principal.user_id)
        distribution = {}
        if workspace.is_internal(principal.organization_id):
            with workspace.verify_cursor(c, principal) as cursor:
                distribution = counts(cursor, 'internal_verify_consultations', 'user_id', principal.user_id)
        elif access['subscriber']:
            subject = content_hash('subscriber', str(access['subscriber']['id']))
            distribution = counts(c, 'verify_consultations', 'visitor_hash', subject)
    plan = access['plan']
    return {'consultations': sum(distribution.values()),
            'high_risk': sum(distribution.get(level, 0) for level in ('Alto', 'Critico')),
            'plan': plan['name'] if plan and 'verify' in access['products'] else None,
            'distribution': distribution}

@router.get('/v1/subscriber/contexts')
def subscriber_contexts(p=Depends(require_authenticated_user)):
    from .auth_repository import list_accessible_organizations
    with database() as c:
        personal=c.execute('SELECT 1 FROM entitlement_subscribers WHERE user_id=%s',(p.user_id,)).fetchone() is not None
    return dict(personal=personal,organizations=list_accessible_organizations(p.user_id),
                internal=p.role in workspace.ROLES and p.token_kind=='user',
                team_name=workspace.name(p.role) if p.role in workspace.ROLES and p.token_kind=='user' else None)

@router.get('/v1/subscriber/academy/path')
def subscriber_academy(p=Depends(require_authenticated_user)):
    require_product(p,'academy')
    from .academy_service import subscriber_academy_path
    return subscriber_academy_path(p)

@router.post('/v1/subscriber/academy/lessons/{slug}/attempts')
def subscriber_academy_attempt(slug:str,payload:AcademyAttemptRequest,p=Depends(require_authenticated_user)):
    require_product(p,'academy')
    from .academy_service import submit_personal_attempt,submit_organization_attempt
    from .academy_repository import AcademyRepositoryError
    try:
        if p.support:
            from .academy_service import _lesson,subscriber_academy_path
            from .models import AcademyAttemptResponse
            exercise=_lesson(slug)['exercise']
            correct=payload.answer.strip().casefold()==exercise['answer'].casefold()
            workspace.support_event(p,'Academy',{'lesson':slug,'correct':correct})
            return AcademyAttemptResponse(correct=correct,explanation=exercise['explanation'],attempts=1,
                completed=correct,path=subscriber_academy_path(p))
        if p.organization_id is None:
            result=submit_personal_attempt(UUID(p.user_id),slug,payload)
            from .academy_service import subscriber_academy_path
            return result.model_copy(update={'path':subscriber_academy_path(p)})
        return submit_organization_attempt(p,slug,payload)
    except KeyError as exc:raise HTTPException(404,'El ejercicio no existe.') from exc
    except AcademyRepositoryError as exc:raise HTTPException(503,str(exc)) from exc

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reason: str=Field(min_length=3,max_length=300)

class PlanInput(Input):
    revision: int=Field(ge=1)
    price_ars: int|None=Field(default=None,ge=0,le=100000000)
    billing_note: str=Field(min_length=1,max_length=120)
    products: list[str]=Field(max_length=6)
    verify_limit: int|None=Field(ge=1,le=10000)
    verify_window_hours: int=Field(ge=1,le=8760)

    @model_validator(mode='after')
    def known(self):
        if not set(self.products)<=PRODUCTS or len(set(self.products))!=len(self.products):
            raise ValueError('Productos inválidos o repetidos.')
        return self

class ProductInput(Input):
    reason: str=Field(min_length=10,max_length=300)
    revision: int=Field(ge=1)
    enabled: bool

    @model_validator(mode='after')
    def meaningful_reason(self):
        self.reason=self.reason.strip()
        if len(self.reason)<10:
            raise ValueError('El motivo debe tener al menos 10 caracteres.')
        return self

class SubscriberInput(Input):
    kind: str=Field(pattern='^(person|company|partner)$')
    user_id: UUID|None=None
    organization_id: UUID|None=None
    plan_code: str|None=Field(default=None,pattern='^(free|plus|pro|clients)$')
    @model_validator(mode='after')
    def subject(self):
        if (self.kind=='person' and (self.user_id is None or self.organization_id is not None)) or (
            self.kind!='person' and (self.organization_id is None or self.user_id is not None)):
            raise ValueError('Elegí una identidad del tipo de suscriptor indicado.')
        return self

class ChangeInput(Input):
    revision: int=Field(ge=1)
    plan_code: str|None=Field(default=None,pattern='^(free|plus|pro|clients)$')
    active: bool=True
    evaluation: bool|None=None

def audit(c,p,action,key,before,after,reason):
    c.execute('''INSERT INTO entitlement_audit(actor_user_id,action,resource,before_value,after_value,reason)
        VALUES(%s,%s,%s,%s::jsonb,%s::jsonb,%s)''',
        (p.user_id,action,key,json.dumps(before,default=str),json.dumps(after,default=str),reason))

def synchronize(c):
    # Archived organizations are read-only, even when they still have a subscription.
    c.execute('''INSERT INTO organization_entitlements(organization_id,subscription_id,email_analysis_enabled)
        SELECT organization_id,id,hooklight_subscription_guard(id) FROM entitlement_subscribers
        WHERE organization_id IS NOT NULL AND hooklight_client_visible(organization_id)
        ON CONFLICT(organization_id) DO UPDATE SET subscription_id=EXCLUDED.subscription_id,
          email_analysis_enabled=EXCLUDED.email_analysis_enabled,updated_at=now()''')

def lock_catalog(c):
    c.execute('SELECT pg_advisory_xact_lock(681102)')

register_routes(router, database, admin, authority, lock_catalog, audit)

def compatible(c,plan,kind):
    if plan is not None:
        row=c.execute('SELECT audience FROM entitlement_plans WHERE code=%s',(plan,)).fetchone()
        if not row or row['audience']!=kind: raise HTTPException(422,'El plan no corresponde al tipo de suscriptor.')

@router.get('/v1/administration/entitlements')
def catalog(p=Depends(admin)):
    with database() as c:
        authority(c,p)
        products=c.execute("SELECT * FROM entitlement_products ORDER BY array_position(ARRAY['verify','guard','simulation','academy','metrics','partners'],code)").fetchall()
        plans=c.execute("SELECT * FROM entitlement_plans ORDER BY array_position(ARRAY['free','plus','pro','clients'],code)").fetchall()
        for plan in plans:
            plan['products']=[r['product_code'] for r in c.execute('SELECT product_code FROM entitlement_plan_products WHERE plan_code=%s ORDER BY product_code',(plan['code'],))]
        subscribers=c.execute('''SELECT s.*,coalesce(u.display_name,u.email,o.name) AS name FROM entitlement_subscribers s
            LEFT JOIN app_users u ON u.id=s.user_id LEFT JOIN organizations o ON o.id=s.organization_id WHERE s.organization_id IS NULL OR hooklight_client_visible(o.id) ORDER BY name,s.id''').fetchall()
        for s in subscribers:
            s['products']=snapshot(c,organization_id=s['organization_id'],user_id=s['user_id'])['products']
        identities=c.execute('''SELECT id,'person' AS kind,coalesce(display_name,email) AS name FROM app_users WHERE is_active
            UNION ALL SELECT id,'company',name FROM organizations WHERE hooklight_client_visible(id) ORDER BY name''').fetchall()
        from .runtime_config import is_local_environment
        public_web_base_url=os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL','http://127.0.0.1:8765' if is_local_environment() else '').rstrip('/')
        migration=c.execute("SELECT summary FROM entitlement_migrations WHERE migration_key='p2_default_plans_20261105'").fetchone()
        return dict(products=products,plans=plans,subscribers=subscribers,identities=identities,public_web_base_url=public_web_base_url,migration=migration['summary'] if migration else None)

@router.get('/v1/operator/partner-summary')
def partner_summary(principal=Depends(admin)):
    with database() as c:
        authority(c,principal)
        return c.execute('''SELECT
          (SELECT count(DISTINCT m.organization_id) FROM organization_memberships m JOIN app_users u ON u.id=m.user_id
            WHERE m.role LIKE 'partner_%%' AND m.is_active AND u.is_active) AS partners,
          (SELECT count(DISTINCT operational_organization_id) FROM partner_clients) AS clients,
          (SELECT count(DISTINCT ca.id) FROM campaigns ca JOIN partner_clients pc
            ON pc.operational_organization_id=ca.organization_id WHERE ca.status='running') AS running,
          (SELECT count(*) FROM partner_enrollments WHERE submitted_at IS NOT NULL AND decision IS NULL) AS pending
        ''').fetchone()


@router.get('/v1/verify/plans')
def public_verify_plans():
    """Public commercial copy comes from the same plan windows as enforcement."""
    with database() as c:
        c.read_only=True
        return c.execute('''SELECT p.code,p.name,p.audience,p.verify_limit,p.verify_window_hours,
            p.price_usd,p.guard_limit,p.guard_window_hours,EXISTS (
                SELECT 1 FROM entitlement_plan_products guard
                JOIN entitlement_products ep ON ep.code=guard.product_code AND ep.enabled
                WHERE guard.plan_code=p.code AND guard.product_code='guard'
            ) AS guard_available
          FROM entitlement_plans p JOIN entitlement_plan_products pp ON pp.plan_code=p.code
          WHERE pp.product_code='verify' AND p.code IN ('free','plus','pro','clients')
          ORDER BY p.code''').fetchall()


@router.get('/v1/plans/pro/quote', response_model=ProQuote)
def public_pro_quote(personas: str = Query(pattern=r'^[1-9][0-9]*$')):
    try:
        size = int(personas)
    except ValueError as exc:
        raise HTTPException(422, 'Ingresá una cantidad entera positiva de personas.') from exc
    with database() as connection:
        connection.read_only = True
        quote = quote_pro(connection, size)
    if quote is None:
        raise HTTPException(503, 'La cotización de Pro no está disponible para ese tamaño.')
    return quote

@router.get('/v1/plans/company/quote')
def public_company_quote(personas: str = Query(pattern=r'^[1-9][0-9]*$', max_length=7)):
    size = int(personas)
    if size > 1_000_000:
        raise HTTPException(422, 'La cantidad de personas es demasiado grande.')
    with database() as connection:
        connection.read_only = True
        quote = quote_company(connection, size)
    if quote is None:
        raise HTTPException(503, 'Los precios del equipo no están disponibles. Intentá nuevamente.')
    return quote

@router.get('/v1/administration/entitlements/subscriber-usage')
def subscriber_usage(days: int = 30, principal=Depends(admin)):
    if days not in {7, 30, 90}:
        raise HTTPException(422, 'Elegí un período de 7, 30 o 90 días.')
    from .subscriber_usage import load_subscriber_usage

    with database() as c:
        authority(c, principal)
        return load_subscriber_usage(c, days)


class SubscriberEmailSearch(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.get('/v1/administration/entitlements/product-summary/{product}')
def product_summary(product: str, period: str = '30', start: str | None = None, end: str | None = None,
                    origin: str = '', organization: UUID | None = None, view: str = '', page: int = 0,
                    principal=Depends(admin)):
    if page < 0 or page > 10000:
        raise HTTPException(422, 'Página inválida.')
    from .product_summary import load_summary
    with database() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        authority(c, principal)
        return load_summary(c, product, period=period, start=start, end=end, origin=origin,
                            organization=organization, view=view, page=page)


@router.get('/operator/product-summary.js', include_in_schema=False)
def product_summary_script():
    from pathlib import Path
    return FileResponse(Path(__file__).parent / 'static' / 'product-summary.js', media_type='text/javascript')


@router.post('/v1/administration/entitlements/subscriber-email-search')
def subscriber_email_search(body: SubscriberEmailSearch, principal=Depends(admin)):
    with database() as c:
        authority(c, principal)
        matches = c.execute("""SELECT s.id FROM entitlement_subscribers s JOIN app_users u ON u.id=s.user_id
            WHERE s.kind='person' AND lower(u.email)=lower(%s)""", (body.email.strip(),)).fetchall()
        return {'ids': [row['id'] for row in matches]}


@router.get('/v1/administration/entitlements/subscribers/{sid}/history')
def subscriber_history(sid: UUID, principal=Depends(admin)):
    with database() as c:
        authority(c, principal)
        row = c.execute("""SELECT 1 FROM entitlement_subscribers
            WHERE id=%s AND (organization_id IS NULL OR hooklight_client_visible(organization_id))""", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, 'Suscriptor inexistente.')
        return c.execute("""SELECT occurred_at, reason, action, after_value->>'addon_code' AS addon_code, before_value->>'plan_code' AS old_plan,
            after_value->>'plan_code' AS plan, after_value->>'active' AS active
            FROM entitlement_audit WHERE resource=%s AND action IN ('subscriber_created','subscriber_updated','addon.grant','addon.cancel')
            ORDER BY occurred_at DESC,id DESC LIMIT 30""", (str(sid),)).fetchall()


@router.post('/v1/administration/entitlements/subscribers/{sid}/notify-partner')
def notify_partner_quota(sid: UUID, principal=Depends(admin)):
    from .verify_repository import content_hash
    from .verify_usage import organization_verify_quotas

    with database() as c:
        authority(c, principal)
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ('verify-quota-notice:' + str(sid),))
        row = c.execute("""SELECT s.organization_id, p.code, p.verify_limit, p.verify_window_hours, p.verify_daily_limit
            FROM entitlement_subscribers s JOIN entitlement_plans p ON p.code=s.plan_code
            JOIN entitlement_plan_products pp ON pp.plan_code=p.code AND pp.product_code='verify'
            JOIN entitlement_products ep ON ep.code=pp.product_code AND ep.enabled
            WHERE s.id=%s AND s.kind='company' AND s.active AND hooklight_client_visible(s.organization_id)
            FOR SHARE OF s,p""",(sid,)).fetchone()
        if not row:
            raise HTTPException(404, 'Suscriptor de Verify no disponible.')
        clients = c.execute("""SELECT id,partner_organization_id FROM partner_clients
            WHERE operational_organization_id=%s AND hooklight_client_visible(partner_organization_id)
            ORDER BY id LIMIT 2 FOR SHARE""",(row['organization_id'],)).fetchall()
        if len(clients) != 1:
            raise HTTPException(409, 'La empresa debe tener una única cartera Partner para enviar el aviso.')
        account = content_hash('subscriber',str(sid))
        current = organization_verify_quotas(c, {account: row}).get(account)
        if not current or current['used']*5 < current['limit']*4:
            raise HTTPException(409, 'Ninguna persona activa llegó al 80 % de su cuota de Verify.')
        client = clients[0]
        existing = c.execute("""SELECT 1 FROM partner_audit_logs WHERE partner_organization_id=%s
            AND action='partner.verify.quota_notice' AND resource_id=%s
            AND occurred_at >= now()-interval '24 hours' LIMIT 1""",
            (client['partner_organization_id'],client['id'])).fetchone()
        if not existing:
            c.execute("""INSERT INTO partner_audit_logs
                (id,partner_organization_id,actor_user_id,actor_email,actor_role,action,resource_type,resource_id)
                VALUES(%s,%s,%s,%s,%s,'partner.verify.quota_notice','partner_client',%s)""",
                (uuid4(),client['partner_organization_id'],principal.user_id,principal.email,principal.role,client['id']))
    return {'recorded':not bool(existing)}


@router.get('/v1/partner/quota-notices')
def partner_quota_notices(portfolio_id: UUID | None = None, principal=Depends(require_partner_read_access)):
    from .partner_portfolio import resolve_portfolio
    from .partner_repository import PartnerRepositoryError, _partner_cursor

    try:
        scoped = resolve_portfolio(principal,portfolio_id)
        with _partner_cursor(scoped) as cur:
            cur.execute("""SELECT a.id::text,c.id::text AS client_id,a.occurred_at AS created_at,
                coalesce(c.trade_name,c.legal_name) AS resource_name
                FROM partner_audit_logs a JOIN partner_clients c
                  ON c.id=a.resource_id AND c.partner_organization_id=a.partner_organization_id
                WHERE a.partner_organization_id=%s AND a.action='partner.verify.quota_notice'
                  AND a.occurred_at>=now()-interval '30 days'
                ORDER BY a.occurred_at DESC,a.id DESC LIMIT 20""",(scoped.organization_id,))
            return {'items':cur.fetchall()}
    except PartnerRepositoryError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc


@router.put('/v1/administration/entitlements/plans/{code}')
def edit_plan(code:str,payload:PlanInput,p=Depends(admin)):
    with database() as c:
        authority(c,p);lock_catalog(c)
        before=c.execute('SELECT * FROM entitlement_plans WHERE code=%s FOR UPDATE',(code,)).fetchone()
        if not before: raise HTTPException(404,'Plan inexistente.')
        if before['revision']!=payload.revision: raise HTTPException(409,'El plan cambió. Recargá antes de guardar.')
        before['products']=[r['product_code'] for r in c.execute('SELECT product_code FROM entitlement_plan_products WHERE plan_code=%s ORDER BY product_code',(code,))]
        if code=='free' and payload.price_ars!=0: raise HTTPException(422,'Gratis debe conservar precio cero.')
        if code=='free' and payload.verify_limit is None: raise HTTPException(422,'Gratis requiere una cuota de Verify.')
        # Do not let a personal plan grant campaign/partner privileges accidentally.
        if before['audience']=='person' and set(payload.products)&{'simulation','metrics','partners'}:
            raise HTTPException(422,'Los productos organizacionales requieren Empresa o Partner.')
        if before['audience']=='company' and 'partners' in payload.products:
            raise HTTPException(422,'Operación partners requiere el plan Clientes.')
        c.execute('''UPDATE entitlement_plans SET price_ars=%s,billing_note=%s,verify_limit=%s,
            verify_window_hours=%s,revision=revision+1 WHERE code=%s''',
            (payload.price_ars,payload.billing_note,payload.verify_limit,payload.verify_window_hours,code))
        c.execute('DELETE FROM entitlement_plan_products WHERE plan_code=%s',(code,))
        for product in payload.products:
            c.execute('INSERT INTO entitlement_plan_products VALUES(%s,%s)',(code,product))
        synchronize(c)
        audit(c,p,'plan_updated',code,before,payload.model_dump(),payload.reason)
    return {'saved':True}

@router.put('/v1/administration/entitlements/products/{code}')
def edit_product(code:str,payload:ProductInput,p=Depends(admin)):
    with database() as c:
        authority(c,p);lock_catalog(c)
        before=c.execute('SELECT * FROM entitlement_products WHERE code=%s FOR UPDATE',(code,)).fetchone()
        if not before: raise HTTPException(404,'Producto inexistente.')
        if before['revision']!=payload.revision: raise HTTPException(409,'El producto cambió. Recargá antes de guardar.')
        c.execute('UPDATE entitlement_products SET enabled=%s,revision=revision+1 WHERE code=%s',(payload.enabled,code))
        synchronize(c)
        audit(c,p,'product_updated',code,before,payload.model_dump(),payload.reason)
    return {'saved':True}

@router.post('/v1/administration/entitlements/subscribers',status_code=201)
def create_subscriber(payload:SubscriberInput,p=Depends(admin)):
    with database() as c:
        authority(c,p);lock_catalog(c);compatible(c,payload.plan_code,payload.kind)
        table='app_users' if payload.kind=='person' else 'organizations'
        identity=payload.user_id if payload.kind=='person' else payload.organization_id
        row=c.execute(f'SELECT id FROM {table} WHERE id=%s',(identity,)).fetchone()
        if not row: raise HTTPException(404,'Identidad inexistente.')
        existing=c.execute('SELECT 1 FROM entitlement_subscribers WHERE user_id=%s OR organization_id=%s',(payload.user_id,payload.organization_id)).fetchone()
        if existing: raise HTTPException(409,'La identidad ya tiene un suscriptor.')
        sid=uuid4()
        c.execute('''INSERT INTO entitlement_subscribers(id,kind,user_id,organization_id,plan_code) VALUES(%s,%s,%s,%s,%s)''',
            (sid,payload.kind,payload.user_id,payload.organization_id,payload.plan_code))
        synchronize(c);audit(c,p,'subscriber_created',str(sid),None,payload.model_dump(),payload.reason)
    return {'id':sid}

@router.put('/v1/administration/entitlements/subscribers/{sid}')
def change_subscriber(sid:UUID,payload:ChangeInput,p=Depends(admin)):
    with database() as c:
        authority(c,p);lock_catalog(c)
        before=c.execute('SELECT * FROM entitlement_subscribers WHERE id=%s FOR UPDATE',(sid,)).fetchone()
        if not before: raise HTTPException(404,'Suscriptor inexistente.')
        if before['revision']!=payload.revision: raise HTTPException(409,'El suscriptor cambió. Recargá antes de guardar.')
        compatible(c,payload.plan_code,before['kind'])
        evaluation=before['evaluation'] if payload.evaluation is None else payload.evaluation
        if evaluation and before['kind']!='person':
            raise HTTPException(422,'La marca Evaluación se aplica a cuentas personales.')
        after=c.execute('''UPDATE entitlement_subscribers SET plan_code=%s,active=%s,evaluation=%s,
            revision=revision+1,updated_at=now() WHERE id=%s RETURNING *''',
            (payload.plan_code,payload.active,evaluation,sid)).fetchone()
        synchronize(c);audit(c,p,'subscriber_updated',str(sid),before,after,payload.reason)
        if before['evaluation']!=evaluation:
            c.execute('''INSERT INTO platform_operation_audit
                (actor_user_id,actor_email,actor_name,actor_role,actor_kind,action,category,resource_type,resource_id,details)
                SELECT id,email,coalesce(display_name,email),'platform_admin','user','subscriber_evaluation_changed',
                    'plans','app_users',%s,%s::jsonb FROM app_users WHERE id=%s''',
                (str(before['user_id']),json.dumps({'before':{'evaluation':before['evaluation']},
                    'after':{'evaluation':evaluation},'reason':payload.reason}),p.user_id))
    return {'saved':True}

@router.get('/v1/administration/entitlements/audit')
def audit_list(p=Depends(admin)):
    with database() as c:
        authority(c,p)
        return c.execute('SELECT * FROM entitlement_audit ORDER BY id DESC LIMIT 100').fetchall()

def verify_subject(c,principal,visitor_id):
    from .verify_repository import visitor_hash,content_hash
    if principal:
        ent=snapshot(c,organization_id=principal.organization_id,user_id=principal.user_id)
        if 'verify' not in ent['products']: raise HTTPException(403,'Verificación no incluida en el plan.')
        return content_hash('subscriber',str(ent['subscriber']['id'])),{**ent['plan'], '_subscriber_id': ent['subscriber']['id']}
    if visitor_id is None: raise HTTPException(422,'Se requiere una sesión o identificador de visitante.')
    # Anonymous receives only public Gratis. A visitor UUID never receives Plus.
    plan=c.execute("SELECT * FROM entitlement_plans WHERE code='free'").fetchone()
    enabled=c.execute("SELECT 1 FROM entitlement_plan_products pp JOIN entitlement_products p ON p.code=pp.product_code WHERE pp.plan_code='free' AND p.code='verify' AND p.enabled").fetchone()
    if not enabled: raise HTTPException(403,'Verificación Gratis no disponible.')
    return visitor_hash(visitor_id),plan


def anonymous_trial_quota(c, subject):
    used = c.execute('SELECT 1 FROM verify_consultations WHERE visitor_hash=%s LIMIT 1', (subject,)).fetchone()
    return VerifyQuotaResponse(plan='free', limit=1, remaining=0 if used else 1)


def subscriber_or_trial_quota(c, principal, subject, plan, *, reason, person_hash):
    if principal is None:
        return anonymous_trial_quota(c, subject)
    return quota(c, subject, plan, reason=reason, person_hash=person_hash)

def quota(c,subject,plan,*,internal=False,reason=None,person_hash=None):
    if reason:
        return VerifyQuotaResponse(plan=plan['code'],remaining=None,unlimited_reason=reason)
    table,column=('internal_verify_consultations','user_id') if internal else ('verify_consultations','visitor_hash')
    limit=plan['verify_limit']
    hours=plan['verify_window_hours']
    person_filter = sql.SQL(' AND learning_subject_hash=%s') if person_hash is not None else sql.SQL('')
    subscriber_id = plan.get('_subscriber_id') if not internal else None
    addon_filter = sql.SQL(" AND NOT EXISTS(SELECT 1 FROM entitlement_addon_usage au WHERE au.product_code='verify' AND au.usage_id={}.id)").format(sql.Identifier(table)) if subscriber_id else sql.SQL('')
    person_params = (person_hash,) if person_hash is not None else ()
    remaining = None
    commercial_at = None
    if limit is not None:
        row=c.execute(sql.SQL('''SELECT
            count(*) AS used,(array_agg(created_at ORDER BY created_at DESC))[%s] AS renews_from
            FROM {} WHERE {}=%s AND created_at>now()-make_interval(hours=>%s){}{}
            ''').format(sql.Identifier(table),sql.Identifier(column),person_filter,addon_filter),(limit,subject,hours,*person_params)).fetchone()
        remaining = max(0, limit - row['used'])
        if row['renews_from']:
            commercial_at = row['renews_from'] + timedelta(hours=hours)
    packs = active_packs(c, subscriber_id, 'verify')
    breakdown = balances(remaining, packs, commercial_at)
    if limit is not None:
        limit += breakdown['addon_limit']
        remaining += breakdown['addon_remaining']
        if packs:
            commercial_at = breakdown['next_renewal_at'] if remaining == 0 else None
    daily_limit=plan['verify_daily_limit']
    daily=c.execute(sql.SQL('''SELECT count(*) AS used,
        (array_agg(created_at ORDER BY created_at DESC))[%s] AS renews_from
        FROM {} WHERE {}=%s AND created_at>now()-interval '24 hours'{}
        ''').format(sql.Identifier(table),sql.Identifier(column),person_filter),(daily_limit,subject,*person_params)).fetchone() if daily_limit else {'used':0,'renews_from':None}
    daily_at=daily['renews_from']+timedelta(hours=24) if daily['renews_from'] else None
    security_limited=bool(daily_limit and daily['used']>=daily_limit and remaining!=0)
    return VerifyQuotaResponse(plan=plan['code'],limit=limit,window_hours=hours if limit is not None else None,
        **breakdown,
        remaining=0 if security_limited else remaining,
        security_limited=security_limited,
        next_available_at=max((v for v in (commercial_at,daily_at) if v),default=None))


def verify_security_actor(principal,visitor_id):
    from .verify_repository import content_hash
    return content_hash('verify-security-user' if principal else 'verify-security-visitor',
                        str(principal.user_id if principal else visitor_id))


def minute_quota(c,available,actor):
    if available.unlimited_reason:
        return available
    row=c.execute('''SELECT count(*) AS used,(array_agg(created_at ORDER BY created_at DESC))[10] AS renews_from
      FROM verify_security_consultations WHERE actor_hash=%s AND created_at>clock_timestamp()-interval '1 minute' ''',(actor,)).fetchone()
    if row['used']<10:
        return available
    renews=row['renews_from']+timedelta(minutes=1)
    return available.model_copy(update={'remaining':0,'security_limited':True,
        'next_available_at':max(renews,available.next_available_at) if available.next_available_at else renews})


def record_verify_security(c,actor,cid,reason):
    if not reason:
        c.execute('INSERT INTO verify_security_consultations(consultation_id,actor_hash) VALUES(%s,%s)',(cid,actor))


def verify_exemption(c,principal):
    if not principal or principal.token_kind!='user':
        return None
    row=c.execute('''SELECT hooklight_platform_role(u.id) AS platform_role,u.unlimited_product_usage,
        coalesce(s.active AND s.plan_code IS NOT NULL AND s.evaluation,false) AS evaluation
        FROM app_users u LEFT JOIN entitlement_subscribers s ON s.user_id=u.id
        WHERE u.id=%s AND u.is_active''',(principal.user_id,)).fetchone()
    if not row:
        return None
    if row['platform_role']=='platform_admin':
        return 'administration'
    if principal.support:
        return 'support'
    if row['platform_role'] in workspace.ROLES and row['unlimited_product_usage']:
        return 'configured'
    if principal.organization_id is None and row['evaluation']:
        return 'evaluation'
    return None


def internal_verify_plan(c):
    enabled=c.execute("SELECT 1 FROM entitlement_products WHERE code='verify' AND enabled").fetchone()
    if not enabled:
        raise HTTPException(403,'Verify no está disponible.')
    plan=c.execute("SELECT * FROM entitlement_plans WHERE code='free'").fetchone()
    return {**plan,'code':'internal'}


def require_available(available, *, track=False):
    if available.remaining==0:
        if track:
            from .funnel_metrics import record_counter
            record_counter('security_limit' if available.security_limited else 'limit', 'verify')
        if available.next_available_at is None:
            raise HTTPException(429, 'Ya usaste la consulta sin cuenta. Registrate para seguir usando Verify.')
        from datetime import datetime, timezone
        retry=max(1,int((available.next_available_at-datetime.now(timezone.utc)).total_seconds())+1)
        when=available.next_available_at.astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).strftime('%d/%m/%Y a las %H:%M:%S')
        message=((f'Llegaste al tope diario de seguridad de Verify. Se renueva el {when} (hora de Argentina).' if retry>600 else
                  f'Alcanzaste un límite de seguridad de Verify. Podés volver a consultar el {when} (hora de Argentina).')
                 if available.security_limited else 'Ya usaste todas tus consultas de Verify. Consultá el horario en que podés volver a usarlo.')
        raise HTTPException(429,message,
            headers={'Retry-After':str(retry)})

def subscription_verify_quota(authorization,visitor_id,*,anonymous_ip=None):
    from .academy_repository import learning_subject_hash
    principal=require_authenticated_user(authorization) if authorization else None
    ip_actor=anonymous_ip_actor(anonymous_ip) if principal is None else None
    with database() as c:
        reason=verify_exemption(c,principal)
        if principal and workspace.is_internal(principal.organization_id):
            plan=internal_verify_plan(c)
            with workspace.verify_cursor(c,principal) as cur:
                available=quota(cur,principal.user_id,plan,internal=True,reason=reason)
            return minute_quota(c,available,verify_security_actor(principal,visitor_id))
        subject,plan=verify_subject(c,principal,visitor_id)
        person_hash=learning_subject_hash(principal.user_id) if principal and principal.organization_id else None
        available=subscriber_or_trial_quota(c,principal,subject,plan,reason=reason,person_hash=person_hash)
        return anonymous_ip_quota(c,minute_quota(c,available,verify_security_actor(principal,visitor_id)),ip_actor)

def subscription_verify_consultation(authorization,visitor_id,payload,*,anonymous_ip=None):
    from .models import EmailAnalysisRequest,VerifyConsultationResponse
    from .risk_engine import analyze_email_risk
    from .verify_repository import content_hash
    from .email_evidence import fingerprint_metadata
    from .verify_service import VERIFY_ACTIONS
    from .academy_repository import learning_subject_hash
    principal=require_authenticated_user(authorization) if authorization else None
    ip_actor=anonymous_ip_actor(anonymous_ip) if principal is None else None
    if principal and principal.support:
        require_product(principal,'verify')
        analysis=analyze_email_risk(EmailAnalysisRequest(sender=payload.sender,subject=payload.subject,body=payload.content,
            links=payload.links,attachments=payload.attachment_names,
            link_details=payload.link_details,reply_to=payload.reply_to))
        analysis=analysis.model_copy(update={'suggested_action':VERIFY_ACTIONS[analysis.risk_level]})
        workspace.support_event(principal,'Verify',{'risk_level':analysis.risk_level,'risk_score':analysis.risk_score,
            'consultation_type':payload.consultation_type})
        return VerifyConsultationResponse(consultation_id=uuid4(),analysis=analysis,quota=subscription_verify_quota(authorization,visitor_id))
    if principal and workspace.is_internal(principal.organization_id):
        cid=uuid4()
        fingerprint=content_hash(payload.sender,payload.subject,payload.content,*payload.links,*payload.attachment_names,*fingerprint_metadata(payload))
        with database() as c:
            lock_catalog(c)
            plan=internal_verify_plan(c)
            reason=verify_exemption(c,principal)
            actor=verify_security_actor(principal,visitor_id)
            require_available(minute_quota(c,VerifyQuotaResponse(plan=plan['code'],unlimited_reason=reason),actor))
            with workspace.verify_cursor(c,principal) as cur:
                require_available(quota(cur,principal.user_id,plan,internal=True,reason=reason))
                analysis=analyze_email_risk(EmailAnalysisRequest(sender=payload.sender,subject=payload.subject,body=payload.content,
                    links=payload.links,attachments=payload.attachment_names,
                    link_details=payload.link_details,reply_to=payload.reply_to))
                analysis=analysis.model_copy(update={'suggested_action':VERIFY_ACTIONS[analysis.risk_level]})
                cur.execute('''INSERT INTO internal_verify_consultations
                   (id,organization_id,user_id,content_hash,risk_level,risk_score,signal_codes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)''',
                   (cid,principal.organization_id,principal.user_id,fingerprint,analysis.risk_level,analysis.risk_score,
                    json.dumps([r.code for r in analysis.reasons])))
                available=quota(cur,principal.user_id,plan,internal=True,reason=reason)
            record_verify_security(c,actor,cid,reason)
            available=minute_quota(c,available,actor)
            workspace.audit(c,principal,'operator_used_product','Verify')
        return VerifyConsultationResponse(consultation_id=cid,analysis=analysis,quota=available)
    with database() as c:
        # Serialize quota, subscriber/plan edits and consultation insert together.
        lock_catalog(c)
        subject,plan=verify_subject(c,principal,visitor_id)
        reason=verify_exemption(c,principal)
        actor=verify_security_actor(principal,visitor_id)
        learning_hash=learning_subject_hash(principal.user_id) if principal else None
        person_hash=learning_hash if principal and principal.organization_id else None
        if reason and principal.organization_id:
            subject=content_hash('exempt-operator',principal.user_id,subject)
        c.execute('INSERT INTO verify_accounts(visitor_hash) VALUES(%s) ON CONFLICT DO NOTHING',(subject,))
        c.execute('SELECT visitor_hash FROM verify_accounts WHERE visitor_hash=%s FOR UPDATE',(subject,))
        c.execute('''UPDATE verify_accounts SET audience=%s, subscriber_id=(
            SELECT id FROM entitlement_subscribers WHERE user_id=%s)
            WHERE visitor_hash=%s''',
            ('account' if principal else 'anonymous', principal.user_id if principal and not principal.organization_id else None, subject))
        available=subscriber_or_trial_quota(c,principal,subject,plan,reason=reason,person_hash=person_hash)
        require_available(anonymous_ip_quota(c,minute_quota(c,available,actor),ip_actor), track=True)
        packs = active_packs(c, plan.get('_subscriber_id'), 'verify') if principal and not reason else []
        analysis=analyze_email_risk(EmailAnalysisRequest(sender=payload.sender,subject=payload.subject,body=payload.content,
            links=payload.links,attachments=payload.attachment_names,
            link_details=payload.link_details,reply_to=payload.reply_to))
        analysis=analysis.model_copy(update={'suggested_action':VERIFY_ACTIONS[analysis.risk_level]})
        cid=uuid4()
        c.execute('''INSERT INTO verify_consultations(id,visitor_hash,consultation_type,risk_level,risk_score,signal_codes,content_hash,analysis_details,learning_subject_hash)
            VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s)''',(cid,subject,payload.consultation_type,analysis.risk_level,analysis.risk_score,
            json.dumps([r.code for r in analysis.reasons]),content_hash(payload.sender,payload.subject,payload.content,*payload.links,*payload.attachment_names,*fingerprint_metadata(payload)),analysis.model_dump_json(),learning_hash))
        if principal and not reason:
            allocate(c, 'verify', cid, available.base_remaining, packs)
        record_verify_security(c,actor,cid,reason)
        record_anonymous_ip(c,ip_actor,cid)
        available=subscriber_or_trial_quota(c,principal,subject,plan,reason=reason,person_hash=person_hash)
        return VerifyConsultationResponse(consultation_id=cid,analysis=analysis,
            quota=anonymous_ip_quota(c,minute_quota(c,available,actor),ip_actor))

def prevent_legacy_guard_write(principal):
    if principal.role!='platform_admin' or principal.token_kind!='user': raise HTTPException(403,'Solo platform_admin.')
    with database() as c:
        if c.execute('SELECT 1 FROM entitlement_subscribers WHERE organization_id=%s',(principal.organization_id,)).fetchone():
            raise HTTPException(409,'Guard se administra desde el plan del suscriptor.')

def route_product(path,method):
    """Business product boundaries, including aliases; tracking/auth remain open."""
    # Platform recipient permissions are administration, not a purchased tenant
    # simulation. The owning route still requires a human platform administrator.
    if path == '/v1/operator/local/authorized-tests': return None
    if path.startswith('/v1/administration/') or path.startswith('/v1/entitlements/') or path.startswith('/v1/auth/'): return None
    if method=='DELETE' or path.endswith(('/deactivate','/finish','/close-results')): return None
    if path.startswith('/v1/academy/'): return 'academy'
    if path.startswith('/v1/emails/analyze'): return 'guard'
    if path.startswith('/v1/partner/'): return 'partners'
    if ('/metrics' in path or '/report' in path or path.endswith('/final-report')) and path.startswith('/v1/'): return 'metrics'
    if method not in {'GET','HEAD','OPTIONS'} and (
        path.startswith('/campaigns/') or path.startswith('/v1/campaigns/') or
        (path.startswith('/v1/operator/') and any(s in path for s in ('/campaigns','/drafts/','/systems/','/live-tests','/local-tests')))):
        return 'simulation'
    return None

def gate_request(request:Request):
    product=route_product(request.url.path,request.method)
    if not product:return
    principal=require_authenticated_user(request.headers.get('authorization'))
    if product=='partners':
        from .partner_commercial import check_console
        check_console(principal,request.url.path,request.method)
        # Administrative viewing is platform authority. Partner access remains
        # billed to the session's portfolio, including routes with a client ID.
        if principal.role=='platform_admin' and principal.token_kind=='user' and request.method in {'GET','HEAD'}:
            return
        require_product(principal,'partners')
        return
    # Preserve the platform administrator's existing global operational read view.
    # Tenant-scoped metrics still require that tenant's plan and original role.
    if product=='metrics' and request.method=='GET' and principal.role=='platform_admin' and principal.organization_id is None:
        return
    # Personal learning is bound to the authenticated identity, never a chosen learner UUID.
    if product=='academy' and '/organization/' not in request.url.path and principal.organization_id is not None:
        raise HTTPException(403,'Elegí tu contexto personal para Academia personal.')
    organization_id=principal.organization_id
    # Global admin routes must gate the resource's actual tenant, not the caller's.
    import re
    match=re.search(r'/organizations/([0-9a-fA-F-]{36})',request.url.path)
    campaign=re.search(r'/campaigns/([^/]+)',request.url.path)
    if match:
        organization_id=match[1]
    elif campaign and campaign[1] not in {'schedule','generate','generate-batch','generate-from-row','generate-variants-from-row'}:
        with database() as c:
            row=c.execute('SELECT organization_id FROM campaigns WHERE id=%s',(campaign[1],)).fetchone()
            if not row: raise HTTPException(404,'Campaña inexistente.')
            organization_id=str(row['organization_id'])
    if organization_id:
        require_organization_product(organization_id,product)
    else:
        require_product(principal,product)
    if product=='academy' and '/organization/' not in request.url.path:
        # Routes receive the UUID, while the repository hashes it with its own secret.
        if request.headers.get('X-Hooklight-Academy-Learner')!=principal.user_id:
            raise HTTPException(403,'El identificador de aprendizaje debe corresponder a tu sesión.')
