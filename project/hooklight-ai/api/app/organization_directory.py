"""Scoped directory reads and explicit, previewed lifecycle commands."""
from .admin_audit import connect as audited_connect
import base64
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .auth import require_operator_read_access
from .canonical_reads import INTERNAL_ROLES, pending as read_pending, read_cursor, tenant_cursor
from .operator_repository import OperatorRepositoryError
from .runtime_config import auth_signing_secret
from .organization_visibility import CURRENT_ORGANIZATION_SQL


CampaignState = Literal['draft','approved','scheduled','running','completed','cancelled','none']
OrganizationState = Literal['current','archived','trash']
Classification = Literal['operational','demo','qa','live_test','unclassified']
FilterValue = Annotated[str, Field(max_length=240)]


class Filters(BaseModel):
    model_config = ConfigDict(extra='forbid')
    search: str = Field('', max_length=160)
    classification: Literal['all','operational','demo','qa','live_test','unclassified'] = 'all'
    status: Literal['current','archived','trash','all'] = 'all'
    industry: str = Field('', max_length=240)
    province: str = Field('', max_length=240)
    country: str = Field('', max_length=240)
    department: str = Field('', max_length=240)
    locality: str = Field('', max_length=240)
    active_campaigns: Literal['all','yes','no'] = 'all'
    completed_campaigns: Literal['all','yes','no'] = 'all'
    sort: Literal['name','name_desc','campaigns_desc','campaigns_asc','oldest','newest','recipients_asc','recipients_desc','employees_asc','employees_desc'] = 'name'
    classifications: list[Classification] = Field(default_factory=list, max_length=5)
    statuses: list[OrganizationState] = Field(default_factory=list, max_length=3)
    industries: list[FilterValue] = Field(default_factory=list, max_length=100)
    provinces: list[FilterValue] = Field(default_factory=list, max_length=100)
    campaign_states: list[CampaignState] = Field(default_factory=list, max_length=7)
    needs_attention: bool = False


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['ids','all'] = 'ids'
    ids: list[UUID] = Field(default_factory=list, max_length=1000)
    excluded_ids: list[UUID] = Field(default_factory=list, max_length=1000)
    filters: Filters = Field(default_factory=Filters)

    @model_validator(mode='after')
    def explicit(self):
        if self.mode == 'ids' and (not self.ids or len(set(self.ids)) != len(self.ids)):
            raise ValueError('Seleccioná organizaciones sin repetir identidades.')
        if self.mode == 'all' and self.ids:
            raise ValueError('La selección por filtro no acepta identificadores adicionales.')
        if len(set(self.excluded_ids))!=len(self.excluded_ids) or (self.mode=='ids' and self.excluded_ids):
            raise ValueError('Las exclusiones corresponden solo a una selección por filtro y no se repiten.')
        return self


class Preview(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['archive','restore','trash','purge']
    selection: Selection


class Execute(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_token: str = Field(min_length=20, max_length=1000000)
    idempotency_key: UUID
    reason: str = Field(min_length=10, max_length=1000, pattern=r'\S')
    confirmation: Literal['CONFIRMAR']


BASE = '''WITH inventory AS (
 SELECT o.id::text,o.name,o.industry,o.province,o.created_at,o.logo_data_url,o.employee_count_estimate,
   COALESCE(rv.state,'pending') AS review_state,
   COALESCE(m.classification,'unclassified') AS classification,
   COALESCE(m.archived,false) AS archived,COALESCE(m.version,1) AS version,
   m.deleted_at,
   (''' + CURRENT_ORGANIZATION_SQL + ''') AS visible_in_panel,
   counts.*
 FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id
 LEFT JOIN organization_reviews rv ON rv.organization_id=o.id
 LEFT JOIN LATERAL (
   SELECT COALESCE(sum(n),0)::bigint AS campaigns,
     COALESCE(sum(active),0)::bigint AS active_campaigns,
     COALESCE(sum(n) FILTER(WHERE status='running'),0)::bigint AS running_campaigns,
     COALESCE(sum(n) FILTER(WHERE status IN ('draft','approved','scheduled')),0)::bigint AS preparation_campaigns,
     COALESCE(sum(n) FILTER(WHERE status='completed'),0)::bigint AS completed_campaigns,
     COALESCE(sum(n) FILTER(WHERE status='cancelled'),0)::bigint AS cancelled_campaigns,
     COALESCE(jsonb_object_agg(status,n),'{}'::jsonb) AS campaign_status_counts
   FROM (SELECT c.status,count(*) AS n,count(*) FILTER(WHERE c.is_active) AS active
         FROM campaigns c WHERE c.organization_id=o.id GROUP BY c.status) states
 ) counts ON true
 WHERE public.hooklight_client_visible(o.id,true)
), visible_inventory AS (SELECT * FROM inventory WHERE
 (cardinality(%(statuses)s::text[])=0 AND (%(status)s='all' OR (%(status)s='current' AND visible_in_panel)
   OR (%(status)s='archived' AND archived AND deleted_at IS NULL)
   OR (%(status)s='trash' AND deleted_at IS NOT NULL))
   OR ('current'=ANY(%(statuses)s::text[]) AND visible_in_panel)
   OR ('archived'=ANY(%(statuses)s::text[]) AND archived AND deleted_at IS NULL)
   OR ('trash'=ANY(%(statuses)s::text[]) AND deleted_at IS NOT NULL))
), filtered AS (SELECT * FROM visible_inventory WHERE
 strpos(lower(name),lower(%(search)s))>0
 AND (%(classification)s='all' OR classification=%(classification)s)
 AND (cardinality(%(classifications)s::text[])=0 OR classification=ANY(%(classifications)s::text[]))
 AND (%(industry)s='' OR industry=%(industry)s)
 AND (cardinality(%(industries)s::text[])=0 OR industry=ANY(%(industries)s::text[]))
 AND ((%(country)s='' AND %(province)s='' AND %(department)s='' AND %(locality)s=''
       AND cardinality(%(provinces)s::text[])=0) OR EXISTS (
   SELECT 1 FROM organization_sites s WHERE s.organization_id::text=visible_inventory.id
    AND (%(country)s='' OR s.country=%(country)s)
    AND (%(province)s='' OR s.province=%(province)s)
    AND (%(department)s='' OR s.department=%(department)s)
    AND (%(locality)s='' OR s.locality=%(locality)s)
    AND (cardinality(%(provinces)s::text[])=0 OR s.province=ANY(%(provinces)s::text[]))))
 AND (cardinality(%(campaign_states)s::text[])=0 OR campaign_status_counts ?| %(campaign_states)s::text[]
   OR ('none'=ANY(%(campaign_states)s::text[]) AND campaigns=0))
 AND (NOT %(needs_attention)s OR id=ANY(%(attention_ids)s::text[]))
 AND (%(active_campaigns)s='all' OR (%(active_campaigns)s='yes' AND active_campaigns>0)
   OR (%(active_campaigns)s='no' AND active_campaigns=0))
 AND (%(completed_campaigns)s='all' OR (%(completed_campaigns)s='yes' AND completed_campaigns>0)
   OR (%(completed_campaigns)s='no' AND completed_campaigns=0)))'''
ORDERS = {'name':'lower(name),id', 'name_desc':'lower(name) DESC,id',
          'campaigns_desc':'campaigns DESC,lower(name),id', 'campaigns_asc':'campaigns ASC,lower(name),id',
          'oldest':'created_at ASC NULLS LAST,id',
          'newest':'created_at DESC NULLS LAST,id',
          'recipients_asc':"COALESCE((%(recipient_counts)s::jsonb->>id)::bigint,0),lower(name),id",
          'recipients_desc':"COALESCE((%(recipient_counts)s::jsonb->>id)::bigint,0) DESC,lower(name),id"}
# Keep saved/older clients compatible while deriving every size order from the roster.
ORDERS['employees_asc'] = ORDERS['recipients_asc']
ORDERS['employees_desc'] = ORDERS['recipients_desc']


def scope(principal):
    return 'global' if principal.role == 'platform_admin' and principal.token_kind == 'user' else 'organization'


def admin(principal):
    if principal.role != 'platform_admin' or principal.token_kind != 'user' or principal.organization_id is not None:
        raise OperatorRepositoryError('La acción requiere un administrador humano en contexto global.', status_code=403)


def filter_parameters(principal, options):
    params = options.model_dump()
    ids, cursor = set(), None
    if options.needs_attention:
        # Reuse the authorized pending queue; draft or scheduled alone is not attention.
        while True:
            page = read_pending(principal, scope=scope(principal), limit=100, cursor=cursor,
                                include_tests=True, include_archived=True, include_requests=True)
            ids.update(str(row['organization_id']) for row in page['items'] if row.get('organization_id'))
            cursor = page.get('next_cursor')
            if not cursor:
                break
    params['attention_ids'] = sorted(ids)
    return params


def recipient_counts(cur, principal, params):
    """Count the filtered inventory in authorized tenant contexts before pagination."""
    cur.execute(BASE + ' SELECT id,name FROM filtered', params)
    organizations = list(cur.fetchall())
    counts = {}
    try:
        for org in organizations:
            tenant_cursor(cur, principal, {'organization_id':org['id'], 'organization_name':org['name']})
            cur.execute('SELECT count(*) AS count FROM participants WHERE organization_id=%s::uuid', (org['id'],))
            counts[org['id']] = cur.fetchone()['count']
    finally:
        read_scope = scope(principal)
        cur.execute("SELECT set_config('hooklight.read_scope',%s,true),set_config('hooklight.organization_id',%s,true)",
                    (read_scope, '' if read_scope == 'global' else principal.organization_id))
    return counts


def directory(principal, options, limit=25, offset=0):
    params = filter_parameters(principal, options)
    with read_cursor(principal, scope(principal)) as cur:
        cur.execute(BASE + ''' SELECT
          (SELECT count(*) FROM visible_inventory) AS total,
          (SELECT count(*) FROM filtered) AS matched_total,
          (SELECT COALESCE(jsonb_agg(s),'[]') FROM
             (SELECT DISTINCT industry AS s FROM inventory WHERE industry<>'' ORDER BY s) v) AS industries,
          (SELECT COALESCE(jsonb_agg(s),'[]') FROM
             (SELECT DISTINCT country,province,department,locality FROM organization_sites s
                WHERE s.organization_id::text IN (SELECT id FROM inventory)
                ORDER BY country,province,department,locality) s) AS locations''', params)
        result = dict(cur.fetchone())
        result['provinces'] = sorted({s['province'] for s in result['locations'] if s.get('province')})
        counts = recipient_counts(cur, principal, params) if options.sort.startswith(('recipients_', 'employees_')) else None
        if counts is not None:
            params['recipient_counts'] = json.dumps(counts)
        cur.execute(BASE + ' SELECT * FROM filtered ORDER BY CASE WHEN deleted_at IS NOT NULL THEN 2 WHEN archived THEN 1 ELSE 0 END,' + ORDERS[options.sort] +
                    ' LIMIT %(limit)s OFFSET %(offset)s', {**params, 'limit':limit, 'offset':offset})
        result.update(items=[{k:v for k,v in r.items() if k!='visible_in_panel'} for r in cur.fetchall()], limit=limit, offset=offset,
                      can_manage=principal.role == 'platform_admin' and principal.token_kind == 'user' and principal.organization_id is None,
                      can_view_pending=principal.role in INTERNAL_ROLES)
        if counts is not None:
            for item in result['items']:
                item['loaded_recipient_count'] = counts[item['id']]
        return result


CAMPAIGN_STAGES={'preparation':['draft','approved','scheduled'],'running':['running'],
                 'completed':['completed'],'cancelled':['cancelled']}


def organization_campaigns(principal, identity, stage, limit=20, offset=0):
    identity=str(identity)
    if scope(principal)=='organization' and identity!=principal.organization_id:
        raise OperatorRepositoryError('La organización no está disponible para esta cuenta.',status_code=404)
    with read_cursor(principal,scope(principal)) as cur:
        cur.execute('''SELECT o.id::text,o.name FROM organizations o
            LEFT JOIN organization_classifications m ON m.organization_id=o.id
            WHERE o.id=%s::uuid AND m.deleted_at IS NULL AND m.purged_at IS NULL''',(identity,))
        organization=cur.fetchone()
        if organization is None:
            raise OperatorRepositoryError('La organización no está disponible para esta cuenta.',status_code=404)
        params={'organization':identity,'states':CAMPAIGN_STAGES[stage],'limit':limit,'offset':offset}
        where=' FROM campaigns WHERE organization_id=%(organization)s::uuid AND status=ANY(%(states)s::text[])'
        cur.execute('SELECT count(*) AS total'+where,params);total=cur.fetchone()['total']
        cur.execute('SELECT id,name,status AS state,created_at'+where+' ORDER BY created_at DESC NULLS LAST,id LIMIT %(limit)s OFFSET %(offset)s',params)
        items=[dict(row) for row in cur.fetchall()]
        return {'organization':dict(organization),'items':items,'total':total,'limit':limit,'offset':offset,'has_more':offset+len(items)<total}


def _sign(payload):
    value = base64.urlsafe_b64encode(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).decode().rstrip('=')
    signature = hmac.new(auth_signing_secret().encode(), ('organization-preview-v1:'+value).encode(), hashlib.sha256).hexdigest()
    return value+'.'+signature


def _verify(token, principal):
    try:
        value, signature = token.rsplit('.',1)
        expected = hmac.new(auth_signing_secret().encode(), ('organization-preview-v1:'+value).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature,expected):
            raise ValueError()
        payload = json.loads(base64.urlsafe_b64decode(value+'='*(-len(value)%4)))
        if payload['actor'] != principal.user_id or payload['version'] != 1:
            raise ValueError()
        return payload
    except Exception as exc:
        raise OperatorRepositoryError('La vista previa no es válida para esta cuenta.',status_code=422) from exc


def blockers(row, action, inspection):
    messages = []
    if inspection['attention'] and action != 'restore':
        messages.append('Tiene campañas activas o pruebas que requieren atención.')
    if action == 'archive' and row['archived']:
        messages.append('Ya está archivada o en papelera.')
    if action == 'restore' and not row['archived'] and row['deleted_at'] is None:
        messages.append('Ya está disponible.')
    if action == 'trash' and row['deleted_at'] is not None:
        messages.append('Ya está en papelera.')
    if action == 'purge':
        if row['deleted_at'] is None:
            messages.append('Primero hay que moverla a la papelera.')
        if inspection['dependencies']:
            labels={'campaigns':'campañas','participants':'participantes','organization_memberships':'usuarios',
                    'organization_authorizations':'autorizaciones','intake_submissions':'solicitudes',
                    'institutional_requests':'solicitudes institucionales','live_test_runs':'pruebas de envío'}
            messages.append('Conserva información asociada: '+', '.join(
                f'{labels.get(name,"registros vinculados")} ({count})' for name,count in inspection['dependencies'].items()))
    return messages


def preview(principal, body):
    admin(principal)
    selection = body.selection
    with read_cursor(principal,'global') as cur:
        params = filter_parameters(principal, selection.filters)
        if selection.mode == 'all':
            cur.execute(BASE+' SELECT * FROM filtered WHERE id<>ALL(%(excluded)s) ORDER BY id LIMIT 1001',
                        {**params,'excluded':[str(i) for i in selection.excluded_ids]})
        else:
            cur.execute(BASE+' SELECT * FROM inventory WHERE id=ANY(%(ids)s) ORDER BY id',
                        {**params,'ids':[str(i) for i in selection.ids]})
        rows = [dict(r) for r in cur.fetchall()]
        if not rows or len(rows)>1000:
            raise OperatorRepositoryError('Seleccioná entre 1 y 1000 organizaciones; acotá los filtros si es necesario.',status_code=422)
        if selection.mode == 'ids' and len(rows) != len(selection.ids):
            raise OperatorRepositoryError('La selección cambió o contiene organizaciones no disponibles.',status_code=409)
        items=[]
        for row in rows:
            cur.execute('SELECT hooklight_directory_inspect(%s::uuid) AS inspection',(row['id'],))
            inspection=cur.fetchone()['inspection']
            items.append({'id':row['id'],'name':row['name'],'version':row['version'],
                          'blockers':blockers(row,body.action,inspection)})
    allowed=not any(i['blockers'] for i in items)
    token=_sign({'version':1,'actor':principal.user_id,'action':body.action,
                 'expires':int(time.time())+300,
                 'targets':[{k:i[k] for k in ('id','name','version')} for i in items]}) if allowed else None
    return {'action':body.action,'count':len(items),'items':items,'can_execute':allowed,'preview_token':token}


@contextmanager
def command_cursor(principal):
    admin(principal)
    try:
        import psycopg
        from psycopg.rows import dict_row
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                cur.execute('SET LOCAL ROLE hooklight_rls_runtime')
                cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.read_scope','global',true),set_config('hooklight.token_kind','user',true),set_config('hooklight.organization_id','',true)",(principal.user_id,))
                yield cur
    except OperatorRepositoryError:
        raise
    except Exception as exc:
        status={'42501':403,'40001':409,'22023':422}.get(getattr(exc,'sqlstate',None),503)
        message='No se aplicó la acción. La selección, su versión o sus dependencias cambiaron; revisá una nueva vista previa.' if status==409 else 'No se pudo aplicar la acción autorizada.'
        raise OperatorRepositoryError(message,status_code=status) from exc


def execute(principal, body):
    admin(principal)
    payload=_verify(body.preview_token,principal)
    digest=hashlib.sha256(json.dumps({'token':body.preview_token,'reason':body.reason},sort_keys=True).encode()).hexdigest()
    with command_cursor(principal) as cur:
        cur.execute('SELECT hooklight_apply_organization_batch(%s::uuid,%s::uuid,%s,%s,%s::jsonb,%s,%s) AS result',
                    (principal.user_id,str(body.idempotency_key),digest,payload['action'],
                     json.dumps(payload['targets']),payload['expires'],body.reason))
        return cur.fetchone()['result']


router=APIRouter(prefix='/v1/operator/organization-directory')


def result(call):
    try:
        return call()
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code,detail=str(exc)) from exc


@router.get('')
def get_directory(search:str=Query('',max_length=160),classification:Literal['all','operational','demo','qa','live_test','unclassified']='all',
                  status:Literal['current','archived','trash','all']='current',industry:str=Query('',max_length=240),
                  province:str=Query('',max_length=240),country:str=Query('',max_length=240),
                  department:str=Query('',max_length=240),locality:str=Query('',max_length=240),active_campaigns:Literal['all','yes','no']='all',
                  completed_campaigns:Literal['all','yes','no']='all',
                  classifications:list[Classification]=Query(default=[],max_length=5),statuses:list[OrganizationState]=Query(default=[],max_length=3),
                  industries:list[FilterValue]=Query(default=[],max_length=100),provinces:list[FilterValue]=Query(default=[],max_length=100),
                  campaign_states:list[CampaignState]=Query(default=[],max_length=7),needs_attention:bool=False,
                  sort:Literal['name','name_desc','campaigns_desc','campaigns_asc','oldest','newest','recipients_asc','recipients_desc','employees_asc','employees_desc']='name',limit:int=Query(25,ge=1,le=100),
                  offset:int=Query(0,ge=0,le=100000),principal=Depends(require_operator_read_access)):
    options=Filters(search=search,classification=classification,status=status,industry=industry,
                    province=province,country=country,department=department,locality=locality,active_campaigns=active_campaigns,completed_campaigns=completed_campaigns,sort=sort,
                    classifications=classifications,statuses=statuses,industries=industries,provinces=provinces,
                    campaign_states=campaign_states,needs_attention=needs_attention)
    return result(lambda:directory(principal,options,limit,offset))


@router.post('/preview')
def post_preview(body:Preview,principal=Depends(require_operator_read_access)):
    return result(lambda:preview(principal,body))


@router.get('/{organization_id}/campaigns')
def get_organization_campaigns(organization_id:UUID,stage:Literal['preparation','running','completed','cancelled'],
                              limit:int=Query(20,ge=1,le=50),offset:int=Query(0,ge=0,le=100000),
                              principal=Depends(require_operator_read_access)):
    return result(lambda:organization_campaigns(principal,organization_id,stage,limit,offset))


@router.get('/form-options')
def get_form_options(principal=Depends(require_operator_read_access)):
    from .organization_form import organization_form_options
    if principal.role!='platform_admin' or principal.token_kind!='user':
        raise HTTPException(status_code=403,detail='El alta requiere un administrador humano.')
    return organization_form_options()


@router.post('/execute')
def post_execute(body:Execute,principal=Depends(require_operator_read_access)):
    return result(lambda:execute(principal,body))
