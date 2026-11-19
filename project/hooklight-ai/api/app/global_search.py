"""Global search: explicit projections, existing tenant cursors, no search-text logging."""
from collections import defaultdict, deque
from dataclasses import replace
import threading
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID
from .auth import require_operator_read_access, require_partner_read_access, operator_organizations
from .canonical_reads import read_cursor, parameters
from .demo_presentation import internal_campaign_id
from .operator_repository import OperatorRepositoryError
from .partner_repository import _partner_cursor, PartnerRepositoryError
from .partner_portfolio import resolve_portfolio, _client_metrics_scope
from .platform_administration import cursor as admin_cursor

router = APIRouter(tags=['Búsqueda global'])
_LOCK = threading.Lock()
_BUCKETS = defaultdict(deque)


class SearchInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(default='', max_length=160)
    group: str | None = Field(default=None, max_length=30)
    offset: int = Field(default=0, ge=0, le=10000)
    portfolio_id: UUID | None = None


def throttle(principal):
    now = time.monotonic()
    with _LOCK:
        for key in list(_BUCKETS):
            if not _BUCKETS[key] or _BUCKETS[key][-1] <= now - 60:
                del _BUCKETS[key]
        bucket = _BUCKETS[principal.user_id]
        while bucket and bucket[0] <= now - 60:
            bucket.popleft()
        if len(bucket) >= 90:
            raise HTTPException(429, 'Demasiadas búsquedas. Esperá un momento.', headers={'Retry-After': '60'})
        bucket.append(now)


# Literal substring matching; user input is never SQL or a LIKE pattern.
# Spanish names and common Latin accents use the same folding as the component.
def fold_sql(column):
    return "translate(lower(" + column + "),'áàäâãåéèëêíìïîóòöôõúùüûñç','aaaaaaeeeeiiiiooooouuuunc')"


def page(cur, source, payload, params=None, window_size=None):
    term = payload.query.strip().lower()
    params = dict(params or {}, term=term, campaign_match=internal_campaign_id(term) if term.startswith('cmp-') else None,
                  offset=payload.offset if payload.group else 0,
                  group=payload.group, size=window_size or (20 if payload.group else 5))
    sql = '''WITH source AS (''' + source + '''), matches AS (
      SELECT * FROM source WHERE (strpos(''' + fold_sql(
        "replace(coalesce(title,''),'Operador de defensa','Operador de demostración') || ' ' || coalesce(context,'')"
    ) + ''',''' + fold_sql('%(term)s') + ''')>0 OR (kind='campaign' AND id=%(campaign_match)s))
      AND (%(group)s::text IS NULL OR kind=%(group)s)
    ), ranked AS (SELECT *,count(*) OVER(PARTITION BY kind) AS total,
      row_number() OVER(PARTITION BY kind ORDER BY lower(title) COLLATE "C",id) AS position FROM matches)
    SELECT kind,id,title,context,href,total FROM ranked WHERE position>%(offset)s
      AND position<=%(offset)s+%(size)s ORDER BY kind,position'''
    cur.execute(sql, params)
    return [dict(row) for row in cur.fetchall()]


OPERATOR_SOURCE = """WITH orgs AS (
 SELECT o.id,o.name FROM organizations o
 LEFT JOIN organization_classifications m ON m.organization_id=o.id
 WHERE public.hooklight_client_visible(o.id)
 AND coalesce(m.classification,'unclassified') IN ('operational','unclassified')
)
 SELECT 'organization'::text AS kind,o.id::text AS id,o.name AS title,
 'Organización'::text AS context,'#/organizations/'||o.id::text AS href FROM orgs o
 UNION ALL SELECT 'campaign',c.id,c.name,
 'Campaña · '||o.name||' · '||CASE c.status WHEN 'draft' THEN 'En preparación'
 WHEN 'running' THEN 'En curso' WHEN 'completed' THEN 'Finalizada' ELSE c.status END,
 '#/organizations/'||o.id::text||'/campaigns/'||c.id FROM campaigns c JOIN orgs o ON o.id=c.organization_id
 UNION ALL SELECT 'form',i.id::text,o.name||' · Formulario',
 'Formulario · '||i.operator_review_status,'#/intakes/'||i.id::text
 FROM intake_submissions i JOIN orgs o ON o.id=i.organization_id
 WHERE %(internal)s AND i.operator_review_status IN ('pending','correction_requested')
"""
# Lightweight display fields, with the same tenant RLS and visibility predicate as the resource screens.
ADMIN_SOURCE = '''
 SELECT 'partner'::text AS kind,o.id::text AS id,o.name AS title,'Partner'::text AS context,
 '#/administration/partners'::text AS href FROM organizations o
 WHERE hooklight_client_visible(o.id) AND (EXISTS(SELECT 1 FROM organization_memberships m WHERE m.organization_id=o.id AND m.role LIKE 'partner_%%')
 OR EXISTS(SELECT 1 FROM partner_clients c WHERE c.partner_organization_id=o.id))
 UNION ALL SELECT 'enrollment',id::text,coalesce(application->>'legal_name',contact_name,'Inscripción de partner'),
 'Inscripción · '||coalesce(decision,'Pendiente'),'#/administration/partners' FROM partner_enrollments WHERE revoked_at IS NULL
 UNION ALL SELECT 'user',u.id::text,coalesce(nullif(u.display_name,''),'Operador'),
 'Usuario · '||coalesce(u.platform_role,m.role,'Cuenta'),'#/administration/users' FROM app_users u
 LEFT JOIN LATERAL(SELECT role FROM organization_memberships WHERE user_id=u.id AND role LIKE 'partner_%%' LIMIT 1) m ON true
 WHERE (u.platform_role IS NOT NULL OR m.role IS NOT NULL) AND NOT EXISTS(SELECT 1 FROM platform_operator_removals r WHERE r.user_id=u.id)
 UNION ALL SELECT 'brand',id::text,canonical_name,'Marca · '||coalesce(sector,''),'#/administration/catalog' FROM brand_catalog
 UNION ALL SELECT 'plan',code,name,'Plan · '||audience,'#/administration/plans/plans' FROM entitlement_plans
 UNION ALL SELECT 'product',code,name,'Producto','#/administration/plans/products/'||code FROM entitlement_products
 UNION ALL SELECT 'subscriber',s.id::text,coalesce(nullif(u.display_name,''),o.name,'Suscriptor'),
 'Suscriptor · '||s.kind||' · '||coalesce(p.name,''),'#/administration/plans/subscribers' FROM entitlement_subscribers s
 LEFT JOIN app_users u ON u.id=s.user_id LEFT JOIN organizations o ON o.id=s.organization_id
 LEFT JOIN entitlement_plans p ON p.code=s.plan_code WHERE s.organization_id IS NULL OR hooklight_client_visible(o.id)
 UNION ALL SELECT 'request',i.id::text,coalesce(i.payload->>'organization_name','Solicitud'),
 'Solicitud · '||i.state,'#/requests/'||i.id::text FROM institutional_requests i
 WHERE i.state IN ('pending','correction_requested')
'''


def merge_pages(pages, payload):
    totals = defaultdict(int)
    buckets = defaultdict(list)
    for values in pages:
        seen = set()
        for row in values:
            kind = row['kind']
            if kind not in seen:
                totals[kind] += row['total']
                seen.add(kind)
            buckets[kind].append(row)
    rows = []
    start = payload.offset if payload.group else 0
    for kind, values in buckets.items():
        values.sort(key=lambda r: (r['title'].lower(), r['id']))
        for row in values[start:start + (20 if payload.group else 5)]:
            row['total'] = totals[kind]
            rows.append(row)
    return rows


def response(rows, payload):
    groups = {}
    for row in rows:
        kind = row['kind']
        group = groups.setdefault(kind, dict(kind=kind, total=0, items=[]))
        group['total'] = int(row.pop('total'))
        # IDs are opaque; quote the resource portion for safe hash navigation.
        if row['href'].startswith(('#/campaigns/', '#/organizations/', '#/requests/', '#/intakes/')):
            prefix, identity = row['href'].rsplit('/', 1)
            row['href'] = prefix + '/' + quote(identity, safe='')
        group['items'].append(row)
    return dict(groups=list(groups.values()), offset=payload.offset, data_min_length=2)


@router.post('/v1/operator/global-search')
def operator_search(payload: SearchInput, response_headers: Response, principal=Depends(require_operator_read_access)):
    throttle(principal)
    response_headers.headers['Cache-Control'] = 'no-store'
    if payload.portfolio_id:
        raise HTTPException(422, 'La cartera corresponde al panel Partner.')
    if len(payload.query.strip()) < 2:
        return response([], payload)
    scope = 'global' if principal.role == 'platform_admin' and principal.token_kind == 'user' else 'organization'
    try:
        local_payload = payload.model_copy(update={'offset': 0})
        size = payload.offset + 20 if payload.group else 5
        pages = []
        owners = [principal] if scope == 'global' else [replace(principal,
            organization_id=o['organization_id'], organization_name=o['organization_name'])
            for o in operator_organizations(principal)]
        for owner in owners:
            with read_cursor(owner, scope) as cur:
                pages.append(page(cur, OPERATOR_SOURCE, local_payload, parameters(owner), window_size=size))
        if scope == 'global':
            with admin_cursor(principal) as connection:
                pages.append(page(connection.cursor(), ADMIN_SOURCE, local_payload, window_size=size))
        rows = merge_pages(pages, payload)
        return response(rows, payload)
    except (OperatorRepositoryError, PartnerRepositoryError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.post('/v1/partner/global-search')
def partner_search(payload: SearchInput, response_headers: Response, principal=Depends(require_partner_read_access)):
    throttle(principal)
    response_headers.headers['Cache-Control'] = 'no-store'
    try:
        owner = resolve_portfolio(principal, payload.portfolio_id)
        if len(payload.query.strip()) < 2:
            return response([], payload)
        with _partner_cursor(owner, read_only=True) as cur:
            source = '''SELECT 'organization'::text AS kind,id::text AS id,coalesce(nullif(trade_name,''),legal_name) AS title,
             'Empresa · '||CASE onboarding_status WHEN 'draft' THEN 'En preparación' WHEN 'active' THEN 'Activa' ELSE onboarding_status END AS context,'#/clients/'||id::text AS href FROM partner_clients'''
            if principal.role in {'partner_admin', 'platform_admin'}:
                source += ''' UNION ALL SELECT 'user',id::text,coalesce(nullif(display_name,''),'Integrante'),
                 'Equipo · '||role,'#/team' FROM partner_team_members'''
            if principal.role != 'partner_analyst':
                source += ''' UNION ALL SELECT 'request',id::text,coalesce(title,'Solicitud'),
                 'Solicitud · '||state,'#/requests' FROM hooklight_partner_requests()'''
            rows = page(cur, source, payload)
            cur.execute("SELECT id::text,operational_organization_id::text,coalesce(nullif(trade_name,''),legal_name) AS name FROM partner_clients WHERE operational_organization_id IS NOT NULL")
            clients = cur.fetchall()
            campaign_rows = []
            campaign_total = 0
            campaign_payload = payload.model_copy(update={'offset': 0})
            for client in clients:
                # Same authorized scope resolution and RLS used by Partner reports.
                cur.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)', (client['id'],))
                if not cur.fetchone():
                    continue
                with _client_metrics_scope(cur, owner.organization_id, client['operational_organization_id']):
                    found = page(cur, '''SELECT 'campaign'::text AS kind,id::text,name AS title,
                      'Campaña · '||%(client_name)s||' · '||CASE status WHEN 'draft' THEN 'En preparación' WHEN 'running' THEN 'En curso' WHEN 'completed' THEN 'Finalizada' ELSE status END AS context,
                      '#/clients/'||%(client)s||'/campaigns/'||id AS href FROM campaigns WHERE organization_id=%(organization)s::uuid AND status<>'archived' ''',
                      campaign_payload, dict(client=client['id'], organization=client['operational_organization_id'], client_name=client['name']),
                      window_size=payload.offset + 20 if payload.group else 5)
                    campaign_total += found[0]['total'] if found else 0
                    campaign_rows += found
            # Merge the same group from several client scopes without exposing extra rows.
            campaign_rows.sort(key=lambda r: (r['title'].lower(), r['id']))
            start = payload.offset if payload.group else 0
            for row in campaign_rows[start:start + (20 if payload.group else 5)]:
                row['total'] = campaign_total
                rows.append(row)
        return response(rows, payload)
    except (OperatorRepositoryError, PartnerRepositoryError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
