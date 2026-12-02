"""Organization workspace: persisted operator edits, canonical metrics, no sends."""
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Literal
from uuid import UUID,uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, EmailStr, model_validator

from .auth import require_operator_read_access
from .cuit import OrganizationCUIT
from .canonical_reads import read_cursor
from .operator_repository import OperatorRepositoryError, _organization_cursor, _audit
from .runtime_config import campaign_runtime_enabled
from .organization_directory import Preview as LifecyclePreview, Execute as LifecycleExecute

router = APIRouter(prefix='/v1/operator/organization-detail', tags=['organization-detail'])


def enabled():
    return campaign_runtime_enabled() and os.getenv('HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED', 'false').lower() == 'true'


def require_enabled():
    if not enabled():
        raise OperatorRepositoryError('El detalle de organización está pendiente de instalación LOCAL.', status_code=404)


def scope(principal):
    return 'global' if principal.role == 'platform_admin' and principal.token_kind == 'user' else 'organization'


@contextmanager
def read(principal, oid):
    selected=scope(principal)
    if selected=='organization' and principal.organization_id!=str(oid):
        raise OperatorRepositoryError('Organización no disponible para esta cuenta.',status_code=404)
    with read_cursor(principal,selected) as cur:
        cur.execute("SELECT set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_id',%s,true)",(str(oid),))
        yield cur


def profile_hash(profile):
    return hashlib.sha256(json.dumps(profile, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def company_snapshot(p,contact=None):
    contact=contact or {}
    return dict(name=p.get('organization_name'),industry=p.get('organization_sector'),country=p.get('organization_country'),
      province=p.get('organization_province'),department=p.get('organization_department'),domain=p.get('organization_domain') or ', '.join(p.get('organization_domains') or []) or None,
      employees=p.get('employee_count_estimate'),tax_id=p.get('tax_id'),sites=p.get('sites') or [],
      contact_name=p.get('contact_name') or contact.get('contact_name'),contact_role=p.get('contact_role') or contact.get('contact_role'),
      contact_email=p.get('contact_email') or contact.get('contact_email'),contact_phone=p.get('contact_phone'))


def review_changes(changes):
    if not isinstance(changes,list):return []
    return [{**c,'before':'Datos anteriores','after':'Actualización declarada'}
      if isinstance(c,dict) and c.get('section') in {'recipient_data','recipient_count'} else c for c in changes]


def load_profile(cur, oid):
    cur.execute('''SELECT o.*,COALESCE(m.archived,false) AS archived,
        COALESCE(r.state,'pending') AS review_state,COALESCE(r.version,1) AS review_version,
        r.reason AS review_reason,r.reviewed_at,p.updated_at AS profile_edited_at,
        COALESCE(p.version,0) AS profile_version,COALESCE(p.data,'{}') AS operator_data
        FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id
        LEFT JOIN organization_reviews r ON r.organization_id=o.id
        LEFT JOIN organization_operator_profiles p ON p.organization_id=o.id
        WHERE o.id=%s AND m.deleted_at IS NULL AND m.purged_at IS NULL''', (oid,))
    row = cur.fetchone()
    if not row:
        raise OperatorRepositoryError('Organización no disponible para esta cuenta.', status_code=404)
    cur.execute('SELECT name,country,province,department,locality FROM organization_sites WHERE organization_id=%s ORDER BY is_default DESC,name,id', (oid,))
    sites = [dict(s) for s in cur.fetchall()]
    cur.execute('SELECT contact_name,contact_role,contact_email,payload FROM intake_submissions WHERE organization_id=%s ORDER BY created_at DESC,id DESC LIMIT 1', (oid,))
    intake = cur.fetchone() or {}
    body = intake.get('payload') or {}
    values = dict(name=row['name'], industry=row['industry'], country=row['country'], province=row['province'],
        department=row.get('department'), domain=row.get('corporate_domain'), employees=row.get('employee_count_estimate'),
        contact_name=intake.get('contact_name'), contact_role=intake.get('contact_role'), contact_email=intake.get('contact_email'),
        contact_phone=body.get('contact_phone'), address=None, tax_id=None)
    values.update(row['operator_data'])
    values.update(name=row['name'], industry=row['industry'], country=row['country'], province=row['province'],
        department=row.get('department'), domain=row.get('corporate_domain'), employees=row.get('employee_count_estimate'),
        tax_id=row.get('cuit') or values.get('tax_id'))
    return dict(id=str(row['id']), **values, sites=sites, logo_data_url=row.get('logo_data_url'),
        state='archived' if row['archived'] else 'active' if row['review_state']=='approved' else 'new',
        review_state=row['review_state'], review_version=row['review_version'], review_reason=row['review_reason'],
        version=row['profile_version'],correction_required=row['review_state']=='rejected' and
          (not row['profile_edited_at'] or row['profile_edited_at']<=row['reviewed_at']))


def request_rows(cur, oid, *, include_institutional=False):
    cur.execute('''SELECT i.id::text,i.contact_name,i.contact_role,i.contact_email,i.operator_review_status AS state,
        i.operator_review_notes AS reason,i.created_at,i.payload,a.allowed_start_date,a.allowed_end_date,
        a.authorized_brand_names,a.authorization_confirmed,a.individual_detail_allowed,a.individual_detail_requires_reason,
        COALESCE(e.version,0) AS version,COALESCE(e.edits,'{}') AS edits,
        COALESCE(e.campaign_id,(SELECT c.id FROM campaigns c WHERE c.authorization_id=i.id AND c.organization_id=i.organization_id
          ORDER BY c.created_at NULLS FIRST,c.id LIMIT 1)) AS campaign_id,
        (SELECT count(*) FROM participants p WHERE p.organization_id=i.organization_id
          AND hooklight_recipient_in_authorization(i.organization_id,p.id,i.id) AND p.consent AND p.is_active) AS recipient_count
        FROM intake_submissions i LEFT JOIN organization_authorizations a ON a.id=i.id AND a.organization_id=i.organization_id
        LEFT JOIN organization_simulation_requests e ON e.submission_id=i.id AND e.organization_id=i.organization_id
        WHERE i.organization_id=%s ORDER BY i.created_at,i.id''', (oid,))
    answer=[]
    for number, row in enumerate(cur.fetchall(),1):
        body=row.pop('payload') or {}; edits=row.pop('edits')
        brands=[s.get('name') for s in body.get('systems',[]) if s.get('name')] or [s.strip() for s in (row['authorized_brand_names'] or '').split(',') if s.strip()]
        result=dict(row, kind='intake',number=number, start=row['allowed_start_date'], end=row['allowed_end_date'], brands=brands,
            prefilled=bool(body.get('_renewal')) or number>1,
            changes=review_changes((body.get('_renewal') or {}).get('changes') or []),company=company_snapshot(body,row),
            renewal_period=(body.get('_renewal') or {}).get('period'),
            authorized_brands=brands, selected_participant_ids=edits.get('participant_ids'),
            title=('Primera simulación' if number==1 else 'Nueva simulación')+' · '+(row['contact_role'] or 'Solicitud'))
        for key in ('start','end','brands'):
            if key in edits:result[key]=edits[key]
        if edits:result['operator_changes']=list(edits)
        answer.append(result)
    if include_institutional:answer.extend(pending_requests(cur,oid))
    answer.sort(key=lambda r:(r['created_at'],r['id']))
    for number,row in enumerate(answer,1):row['number']=number
    return answer


def pending_requests(cur,oid):
    cur.execute("SELECT current_setting('hooklight.read_scope') AS scope");before=cur.fetchone()['scope']
    try:
        cur.execute("SELECT set_config('hooklight.read_scope','global',true)")
        cur.execute('''SELECT r.*,COALESCE(e.version,0) AS edit_version,COALESCE(e.edits,'{}') AS edits,
          (SELECT d.notes FROM institutional_request_decisions d WHERE d.request_id=r.id ORDER BY d.created_at DESC,d.id DESC LIMIT 1) AS review_reason,
          a.allowed_start_date,a.allowed_end_date FROM hooklight_organization_pending_requests(%s) r
          JOIN organization_authorizations a ON a.id=r.id AND a.organization_id=%s
          LEFT JOIN organization_pending_request_edits e ON e.submission_id=r.id AND e.organization_id=%s''',(oid,oid,oid))
        rows=cur.fetchall()
    finally:cur.execute("SELECT set_config('hooklight.read_scope',%s,true)",(before,))
    result=[]
    for row in rows:
        p=row['payload'];edits=row['edits'];brands=[s['name'] for s in p.get('systems',[])];sid=str(row['id'])
        result.append(dict(id=sid,kind='institutional',contact_name=p.get('contact_name'),contact_role=p.get('contact_role'),contact_email=p.get('contact_email'),
          state=row['state'],reason=row['review_reason'],created_at=row['created_at'],source_version=row['version'],edit_version=row['edit_version'],
          version=row['edit_version']*1000000+row['version'],payload=p,number=0,prefilled=True,changes=review_changes((p.get('_renewal') or {}).get('changes',[])),
          company=company_snapshot(p),renewal_period=(p.get('_renewal') or {}).get('period'),
          start=edits.get('start',p.get('allowed_start_date')),end=edits.get('end',p.get('allowed_end_date')),
          allowed_start_date=row['allowed_start_date'],allowed_end_date=row['allowed_end_date'],
          authorized_brands=brands,brands=edits.get('brands',brands),campaign_id=None,authorization_confirmed=False,
          selected_participant_ids=edits.get('participant_ids'),recipient_count=len(p.get('participants',[]))+len(p.get('shared_mailboxes',[])),
          title='Nueva simulación · '+(p.get('contact_role') or 'Renovación'),operator_changes=list(edits),edits=edits))
    return result


def virtual_recipient_id(sid,kind,email):
    return str(uuid5(UUID(str(sid)),kind+':'+email.lower()))


def pending_recipients(item):
    rows=[]
    for key,kind in [('participants','individual'),('shared_mailboxes','shared_mailbox')]:
        for p in item['payload'].get(key,[]):
            rows.append(dict(id=virtual_recipient_id(item['id'],kind,p['email']),recipient_type=kind,
              first_name=p.get('first_name'),last_name=p.get('last_name'),email=p['email'],area=p.get('area'),role=p.get('role'),
              shared_mailbox_label=p.get('label'),site_id=p.get('site_id')))
    return rows


def metrics(cur, oid):
    from .metric_cohort import cohort_sql, parameters
    from .operator_metrics import COUNTS, rates, sum_rates
    cur.execute(cohort_sql()+f' SELECT campaign_id,{COUNTS} FROM flags GROUP BY campaign_id',
        parameters(datetime(1970,1,1,tzinfo=timezone.utc),datetime.now(timezone.utc),organization=str(oid)))
    counts={r['campaign_id']:rates(r['sent'],r['opened'],r['clicked']) for r in cur.fetchall()}
    cur.execute('SELECT id,name,status,start_date,end_date,results_closed_at,is_active FROM campaigns WHERE organization_id=%s ORDER BY start_date NULLS LAST,created_at,id', (oid,))
    campaigns=[dict(r, **counts.get(r['id'],rates())) for r in cur.fetchall()]
    history=[c for c in campaigns if c['sent'] and c['start_date']]
    total=sum_rates([counts[c['id']] for c in campaigns if c['id'] in counts])
    return campaigns, dict(**total,trend_pp=round(history[-1]['click_percent']-history[-2]['click_percent'],2) if len(history)>1 else None,
        last_simulation=history[-1]['end_date'] or history[-1]['start_date'] if history else None)


def latest_authorized_systems(cur, oid, *, authorization_ids=None):
    cur.execute('''
        SELECT COALESCE(i.payload->'systems', '[]'::jsonb) AS systems
        FROM organization_authorizations a
        JOIN intake_submissions i ON i.organization_id = a.organization_id AND i.id = a.id
        WHERE a.organization_id = %s AND a.authorization_confirmed
          AND (%s::uuid[] IS NULL OR a.id = ANY(%s::uuid[]))
        ORDER BY a.created_at DESC, a.id DESC LIMIT 1
    ''', (oid, authorization_ids, authorization_ids))
    row = cur.fetchone()
    systems = row['systems'] if row and isinstance(row['systems'], list) else []
    return [system['name'] for system in systems if isinstance(system, dict) and system.get('name')]


def detail(principal, oid):
    require_enabled()
    manage_simulations = principal.token_kind == 'user' and principal.role in {'platform_admin', 'campaign_manager'}
    with read(principal,oid) as cur:
        profile=load_profile(cur,oid)
        requests=request_rows(cur,oid,include_institutional=principal.role=='platform_admin' and principal.token_kind=='user') if principal.role in {'platform_admin','campaign_manager','approver'} else []
        from .institutional_receipts import archived_receipt_ids

        may_read_receipts = principal.role == 'platform_admin' and principal.token_kind == 'user'
        archived = archived_receipt_ids([item['id'] for item in requests]) if may_read_receipts else set()
        for item in requests:
            item.pop('payload',None)
            item.pop('edits',None)
            item['receipt_available'] = str(item['id']) in archived
        campaigns,summary=metrics(cur,oid)
        can_start = False
        if manage_simulations and profile['state'] == 'active':
            from .campaign_creation import AUTHORIZATIONS

            cur.execute(AUTHORIZATIONS + '''
                AND NOT EXISTS (SELECT 1 FROM campaigns c
                    WHERE c.organization_id=a.organization_id AND c.authorization_id=a.id)
                LIMIT 1
            ''', (oid,))
            can_start = cur.fetchone() is not None
        cur.execute('''SELECT count(DISTINCT lower(p.email)) AS count FROM participants p
            WHERE p.organization_id=%s AND p.consent AND p.is_active AND EXISTS (
             SELECT 1 FROM intake_submissions i WHERE i.organization_id=p.organization_id
              AND hooklight_recipient_in_authorization(i.organization_id,p.id,i.id))''',(oid,))
        summary['recipients']=cur.fetchone()['count']
        authorized_systems = latest_authorized_systems(cur, oid)
    can_manage=principal.token_kind=='user' and principal.role in {'platform_admin','campaign_manager','approver'}
    from .authorization_renewals import renewal_availability

    return dict(organization=profile,profile_hash=profile_hash(profile),requests=requests,campaigns=campaigns,summary=summary,authorized_systems=authorized_systems,
        renewal_availability=renewal_availability(campaigns) if profile['state'] != 'archived' else None,
        can_start_simulation=can_start,
        permissions=dict(manage_simulations=manage_simulations,permanent_delete=principal.token_kind=='user' and principal.role=='platform_admin',review_company=principal.token_kind=='user' and principal.role=='platform_admin' and profile['state']!='archived',
            edit=can_manage and profile['state']!='archived',create_campaign=can_manage and profile['state']=='active',
            lifecycle=principal.token_kind=='user' and principal.role=='platform_admin'),
        pending_count=sum(s['state'] in {'pending','correction_requested'} for s in requests))


@contextmanager
def write(principal, oid, *, admin=False, allow_archived=False):
    require_enabled()
    if principal.token_kind!='user' or principal.role not in ({'platform_admin'} if admin else {'platform_admin','campaign_manager','approver'}) or principal.organization_id!=str(oid):
        raise OperatorRepositoryError('Seleccioná una organización y un permiso humano autorizado.',status_code=403)
    with _organization_cursor(principal) as cur:
        cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true),set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_detail_enabled','true',true)",(principal.user_id,))
        cur.execute('SELECT hooklight_read_authority(%s::uuid,%s) AS allowed',(oid,principal.role))
        if not cur.fetchone()['allowed']:
            raise OperatorRepositoryError('El permiso fue revocado.',status_code=403)
        cur.execute('SELECT id FROM organizations WHERE id=%s FOR UPDATE',(oid,))
        profile=load_profile(cur,oid)
        if profile['state']=='archived' and not allow_archived:raise OperatorRepositoryError('Organización archivada · solo lectura.',status_code=403)
        yield cur, profile


class Contract(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)


class ProfileInput(Contract):
    expected_version: int = Field(ge=0)
    name: str = Field(min_length=2,max_length=240)
    industry: str = Field(min_length=2,max_length=240)
    country: str = Field(min_length=2,max_length=80)
    province: str = Field(min_length=2,max_length=120)
    department: str = Field(min_length=2,max_length=120)
    domain: str | None = Field(default=None,max_length=255)
    employees: int | None = Field(default=None,ge=1,le=10000000)
    contact_name: str = Field(min_length=2,max_length=160)
    contact_role: str = Field(min_length=2,max_length=120)
    contact_email: EmailStr
    contact_phone: str | None = Field(default=None,max_length=50)
    tax_id: OrganizationCUIT = None
    address: str | None = Field(default=None,max_length=240)


class ReviewInput(Contract):
    expected_version: int = Field(ge=1)
    expected_profile_hash: str = Field(min_length=64,max_length=64)
    decision: Literal['approved','rejected']
    checked: bool = False
    reason: str = Field(min_length=10,max_length=1000)


class RequestInput(Contract):
    expected_version: int = Field(ge=0)
    start: date
    end: date
    brands: list[str] = Field(min_length=1,max_length=100)
    participant_ids: list[UUID] = Field(min_length=1,max_length=10000)

    @model_validator(mode='after')
    def period(self):
        if self.start>=self.end or len(set(self.participant_ids))!=len(self.participant_ids):
            raise ValueError('Revisá período y destinatarios sin repetir.')
        return self


class DecisionInput(Contract):
    expected_version: int = Field(ge=0)
    decision: Literal['approved','rejected']
    reason: str = Field(min_length=10,max_length=1000)
    checked: bool = False


def save_profile(principal,oid,body):
    with write(principal,oid,admin=True) as (cur,profile):
        if profile['version']!=body.expected_version:raise OperatorRepositoryError('Los datos cambiaron; actualizá el detalle.',status_code=409)
        value=body.model_dump(mode='json',exclude={'expected_version'})
        cur.execute('''UPDATE organizations SET name=%s,industry=%s,country=%s,province=%s,department=%s,
            corporate_domain=%s,employee_count_estimate=%s,cuit=%s WHERE id=%s''',
            tuple(value[k] for k in ('name','industry','country','province','department','domain','employees','tax_id'))+(oid,))
        cur.execute('''INSERT INTO organization_operator_profiles(organization_id,version,data,updated_by)
            VALUES(%s,1,%s::jsonb,%s) ON CONFLICT(organization_id) DO UPDATE SET version=organization_operator_profiles.version+1,
            data=EXCLUDED.data,updated_by=EXCLUDED.updated_by,updated_at=now() RETURNING version''',(oid,json.dumps({k:v for k,v in value.items() if k!='tax_id'}),principal.user_id))
        version=cur.fetchone()['version']
        _audit(cur,principal,'organization_profile_edited','organization',str(oid),{'version':version})
    return {'version':version}


def review_company(principal,oid,body):
    with write(principal,oid,admin=True) as (cur,profile):
        if body.expected_profile_hash!=profile_hash(profile):raise OperatorRepositoryError('Los datos cambiaron; volvé a revisarlos.',status_code=409)
        if body.decision=='approved':
            if profile['correction_required']:raise OperatorRepositoryError('Editá los datos rechazados antes de confirmar de nuevo.',status_code=422)
            required=('name','industry','country','province','department','contact_name','contact_role','contact_email')
            if not body.checked or any(not profile.get(k) for k in required):
                raise OperatorRepositoryError('Completá y verificá identidad, ubicación y responsable del formulario.',status_code=422)
        cur.execute("SELECT set_config('hooklight.read_scope','global',true)")
        try:
            cur.execute('SELECT hooklight_review_organization(%s::uuid,%s::uuid,%s,%s,%s) AS review',
                (principal.user_id,oid,body.expected_version,body.decision,body.reason))
            return cur.fetchone()['review']
        except Exception as exc:
            if getattr(exc,'sqlstate',None)=='40001':raise OperatorRepositoryError('La revisión cambió; actualizá el detalle.',status_code=409) from exc
            raise


def recipient_rows(cur,oid,sid):
    cur.execute('''SELECT p.id::text,p.recipient_type,p.first_name,p.last_name,p.email,p.area,p.role,
        p.shared_mailbox_label,p.site_id::text FROM participants p WHERE p.organization_id=%s AND p.consent AND p.is_active
        AND hooklight_recipient_in_authorization(%s,p.id,%s) ORDER BY p.recipient_type,p.email,p.id''',(oid,oid,sid))
    return [dict(r) for r in cur.fetchall()]


def request_detail(principal,oid,sid):
    require_enabled()
    if principal.role not in {'platform_admin','campaign_manager','approver'}:raise OperatorRepositoryError('El detalle requiere un permiso interno.',status_code=403)
    with read(principal,oid) as cur:
        profile=load_profile(cur,oid)
        item=next((s for s in request_rows(cur,oid,include_institutional=principal.role=='platform_admin' and principal.token_kind=='user') if s['id']==str(sid)),None)
        if not item:raise OperatorRepositoryError('Solicitud fuera de esta organización.',status_code=404)
        rows=pending_recipients(item) if item['kind']=='institutional' else recipient_rows(cur,oid,sid)
        domains=(item.get('company') or {}).get('domain') or profile.get('domain') or ''
        for index,row in enumerate(rows,1):
            row['group']='shared' if row['recipient_type']=='shared_mailbox' else 'corporate' if row['email'].rsplit('@',1)[-1].lower() in [d.strip().lower() for d in domains.split(',')] else 'personal'
            row['selected']=item['selected_participant_ids'] is None or row['id'] in item['selected_participant_ids']
            row['name']=row['shared_mailbox_label'] or ' '.join(filter(None,[row['first_name'],row['last_name']]))
            # Keep the established privacy boundary. Names/emails require the
            # separate audited access endpoint; grouping never reveals them.
            if row['recipient_type']=='individual':
                row['name']='Persona autorizada '+str(index);row['email']=None
            row.pop('first_name',None);row.pop('last_name',None)
        item['recipients']=rows
        item.pop('edits',None);item.pop('payload',None)
        return dict(organization=profile,request=item,editable=profile['state']!='archived' and item['state'] in {'pending','correction_requested'})


def locked_request(cur,oid,sid,expected,*,replay_approved=False,include_institutional=False):
    cur.execute('SELECT id FROM intake_submissions WHERE organization_id=%s AND id=%s FOR UPDATE',(oid,sid))
    intake=cur.fetchone()
    item=next((s for s in request_rows(cur,oid,include_institutional=include_institutional) if s['id']==str(sid)),None)
    if not item:raise OperatorRepositoryError('Solicitud fuera de esta organización.',status_code=404)
    if not intake:
        cur.execute("SELECT set_config('hooklight.read_scope','global',true)")
        cur.execute('SELECT hooklight_lock_organization_pending_request(%s,%s,%s)',(oid,sid,item['source_version']))
        cur.execute("SELECT set_config('hooklight.read_scope','organization',true)")
    if item['version']!=expected and not (replay_approved and item['state']=='approved' and item['campaign_id']):raise OperatorRepositoryError('La solicitud cambió; actualizá el detalle.',status_code=409)
    return item


def save_request(principal,oid,sid,body):
    with write(principal,oid) as (cur,_):
        item=locked_request(cur,oid,sid,body.expected_version,include_institutional=principal.role=='platform_admin')
        if item['state'] not in {'pending','correction_requested'}:
            raise OperatorRepositoryError('Esta solicitud ya tiene una campaña o decisión.',status_code=409)
        if item['campaign_id']:
            cur.execute('''SELECT status,is_active,EXISTS(SELECT 1 FROM campaign_emails WHERE campaign_id=%s)
              OR EXISTS(SELECT 1 FROM campaign_deliveries WHERE campaign_id=%s) AS has_content FROM campaigns WHERE id=%s''',(item['campaign_id'],item['campaign_id'],item['campaign_id']))
            c=cur.fetchone()
            if c['status']!='draft' or c['is_active'] or c['has_content']:raise OperatorRepositoryError('La campaña ya tiene trabajo; editá desde su panel.',status_code=409)
        rows=pending_recipients(item) if item['kind']=='institutional' else recipient_rows(cur,oid,sid)
        if not set(map(str,body.participant_ids))<=set(r['id'] for r in rows):
            raise OperatorRepositoryError('Solo se pueden seleccionar destinatarios autorizados de esta solicitud.',status_code=422)
        if not set(body.brands)<=set(item['authorized_brands']):raise OperatorRepositoryError('Seleccioná marcas declaradas en la autorización.',status_code=422)
        from .campaign_scheduler import LOCAL_TIMEZONE
        if not item['allowed_start_date'] or not item['allowed_end_date'] or body.start<item['allowed_start_date'].astimezone(LOCAL_TIMEZONE).date() or body.end>item['allowed_end_date'].astimezone(LOCAL_TIMEZONE).date():
            raise OperatorRepositoryError('El período debe quedar dentro de la autorización firmada.',status_code=422)
        value=body.model_dump(mode='json',exclude={'expected_version'})
        table='organization_pending_request_edits' if item['kind']=='institutional' else 'organization_simulation_requests'
        cur.execute(f'''INSERT INTO {table}(organization_id,submission_id,version,edits,updated_by)
            VALUES(%s,%s,1,%s::jsonb,%s) ON CONFLICT(submission_id) DO UPDATE SET version=organization_simulation_requests.version+1,
            edits=EXCLUDED.edits,updated_by=EXCLUDED.updated_by,updated_at=now() RETURNING version'''.replace('organization_simulation_requests.version',table+'.version'),(oid,sid,json.dumps({k:v for k,v in value.items() if k!='tax_id'}),principal.user_id))
        version=cur.fetchone()['version']
        _audit(cur,principal,'simulation_request_edited','intake_submission',str(sid),{'version':version})
        return {'version':version}


def decide_request(principal,oid,sid,body):
    from .campaign_automation import ensure_draft, enabled as automation_enabled
    with write(principal,oid) as (cur,profile):
        item=locked_request(cur,oid,sid,body.expected_version,replay_approved=body.decision=='approved' and body.checked,include_institutional=principal.role=='platform_admin')
        if item['state']=='approved' and item['campaign_id'] and body.decision=='approved':return {'campaign_id':item['campaign_id'],'replayed':True}
        if item['state'] not in {'pending','correction_requested'}:raise OperatorRepositoryError('La solicitud ya tiene una decisión.',status_code=409)
        if body.decision=='approved' and (profile['state']!='active' or not body.checked):
            raise OperatorRepositoryError('Confirmá la empresa y revisá la solicitud antes de aprobar.',status_code=409)
        if body.decision=='approved' and not automation_enabled():raise OperatorRepositoryError('La creación automática debe estar habilitada.',status_code=409)
        if item['kind']=='institutional':
            from .institutional_requests import RequestDecisionInput
            from .domain_contracts import document_hash
            decision=RequestDecisionInput(action=body.decision,expected_version=item['source_version'],
              idempotency_key=uuid5(UUID(str(sid)),f"organization-review:{item['source_version']}:{body.decision}"),notes=body.reason)
            cur.execute("SELECT set_config('hooklight.read_scope','global',true)")
            cur.execute('SELECT hooklight_review_renewal(%s,%s,%s,%s,%s,%s,%s)',(principal.user_id,sid,item['source_version'],decision.idempotency_key,
              document_hash('request_review',decision),body.decision,body.reason))
            cur.execute("SELECT set_config('hooklight.read_scope','organization',true)")
            if body.decision=='rejected':return {'campaign_id':None,'state':'rejected','replayed':False,'execution_enabled':False}
            edits=dict(item['edits'])
            if edits:
                admitted=recipient_rows(cur,oid,sid)
                mapping={virtual_recipient_id(sid,r['recipient_type'],r['email']):r['id'] for r in admitted}
                if not set(edits['participant_ids'])<=set(mapping):raise OperatorRepositoryError('La admisión cambió los destinatarios; revisá la solicitud.',status_code=409)
                edits['participant_ids']=[mapping[i] for i in edits['participant_ids']]
                cur.execute('''INSERT INTO organization_simulation_requests(organization_id,submission_id,version,edits,updated_by)
                  VALUES(%s,%s,%s,%s::jsonb,%s)''',(oid,sid,item['edit_version'],json.dumps(edits),principal.user_id))
        else:
            cur.execute('''UPDATE intake_submissions SET operator_review_status=%s,operator_reviewed_by=%s,
                operator_reviewed_at=now(),operator_review_notes=%s WHERE id=%s''',(body.decision,principal.user_id,body.reason,sid))
        cid=ensure_draft(cur,principal,sid) if body.decision=='approved' else None
        if cid:
            # No signed authorization or participant is rewritten. Operational
            # dates are constrained to that authorization; the roster stays scoped.
            cur.execute('SELECT edits FROM organization_simulation_requests WHERE submission_id=%s',(sid,))
            edit=cur.fetchone();edits=edit['edits'] if edit else {}
            if edits:
                cur.execute('''SELECT status,is_active,EXISTS(SELECT 1 FROM campaign_emails WHERE campaign_id=%s)
                  OR EXISTS(SELECT 1 FROM campaign_deliveries WHERE campaign_id=%s) AS has_content FROM campaigns WHERE id=%s FOR UPDATE''',(cid,cid,cid))
                c=cur.fetchone()
                if c['status']!='draft' or c['is_active'] or c['has_content']:raise OperatorRepositoryError('La campaña existente ya tiene trabajo; revisala desde su panel.',status_code=409)
                cur.execute('UPDATE campaigns SET start_date=hooklight_campaign_window_start(%s::date),end_date=hooklight_campaign_window_end(%s::date) WHERE id=%s',(edits['start'],edits['end'],cid))
        cur.execute('''INSERT INTO organization_simulation_requests(organization_id,submission_id,version,campaign_id,updated_by)
            VALUES(%s,%s,1,%s,%s) ON CONFLICT(submission_id) DO UPDATE SET version=organization_simulation_requests.version+1,
            campaign_id=EXCLUDED.campaign_id,updated_by=EXCLUDED.updated_by,updated_at=now()''',(oid,sid,cid,principal.user_id))
        _audit(cur,principal,'intake_'+body.decision,'intake_submission',str(sid),{'campaign_id':cid,'notes':body.reason})
        return {'campaign_id':cid,'state':body.decision,'replayed':False,'execution_enabled':False}


def filter_generation_rows(cur,cid,rows):
    if not enabled():return rows
    cur.execute('SELECT edits FROM organization_simulation_requests WHERE campaign_id=%s',(cid,))
    row=cur.fetchone()
    if not row or not row['edits']:return rows
    from .brand_matching import normalize_brand_name

    value=row['edits'];selected=set(value.get('participant_ids',[]))
    brands = {normalize_brand_name(name) for name in value.get('brands', [])}
    answer=[dict(r) for r in rows if not selected or r['participant_id'] in selected]
    for r in answer:
        if brands:
            signed_names = [
                name.strip() for name in (r.get('authorized_brand_names') or '').split(',')
                if name.strip() and normalize_brand_name(name) in brands
            ]
            r['authorized_brand_names'] = ', '.join(signed_names)
            allowed = {normalize_brand_name(name) for name in signed_names}
            for key in ('system_names','declared_system_contexts','brand_contexts'):
                if key in r:
                    r[key] = [
                        item for item in r[key]
                        if normalize_brand_name((item if isinstance(item, str) else item.get('name')) or '') in allowed
                    ]
    if not answer:raise OperatorRepositoryError('No hay destinatarios autorizados para la selección de la solicitud.',status_code=409)
    return answer


def lifecycle(principal,oid,body,*,execute=False):
    """Scoped adapter; reuse directory authority, blockers and signed receipts."""
    from .organization_directory import RETIRED_ACTION, preview, execute as apply, _verify
    from .organization_reviews import administrator
    with write(principal,oid,admin=True,allow_archived=True):
        actor=administrator(principal)
        if execute:
            checked=_verify(body.preview_token,actor)
            if checked.get('action') not in {'archive','restore'}:
                raise OperatorRepositoryError(RETIRED_ACTION,status_code=422)
            if [t['id'] for t in checked.get('targets',[])]!=[str(oid)]:
                raise OperatorRepositoryError('La vista previa corresponde a otra organización.',status_code=422)
        elif body.selection.mode!='ids' or list(map(str,body.selection.ids))!=[str(oid)]:
            raise OperatorRepositoryError('Seleccioná únicamente esta organización para archivar o restaurar.',status_code=422)
    return apply(actor,body) if execute else preview(actor,body)


def resolve_pending(principal,sid):
    if not enabled():return {'enabled':False,'organization_id':None}
    if principal.token_kind!='user' or principal.role!='platform_admin':raise OperatorRepositoryError('La renovación requiere un administrador humano.',status_code=403)
    with read_cursor(principal,'global') as cur:
        cur.execute('SELECT organization_id::text FROM hooklight_organization_pending_requests(NULL) WHERE id=%s',(sid,))
        row=cur.fetchone()
        return {'enabled':True,'organization_id':row['organization_id'] if row else None}


def result(call):
    try:return call()
    except OperatorRepositoryError as exc:raise HTTPException(exc.status_code,detail=str(exc)) from exc


@router.get('/capabilities')
def capabilities(principal=Depends(require_operator_read_access)):
    return {'enabled':enabled()}


@router.get('/pending/{sid}')
def pending_owner(sid:UUID,principal=Depends(require_operator_read_access)):
    return result(lambda:resolve_pending(principal,sid))


@router.get('/{oid}')
def get_detail(oid:UUID,principal=Depends(require_operator_read_access)):
    return result(lambda:detail(principal,oid))


@router.put('/{oid}/profile')
def put_profile(oid:UUID,body:ProfileInput,principal=Depends(require_operator_read_access)):
    return result(lambda:save_profile(principal,oid,body))


@router.post('/{oid}/review')
def post_review(oid:UUID,body:ReviewInput,principal=Depends(require_operator_read_access)):
    return result(lambda:review_company(principal,oid,body))


@router.get('/{oid}/requests/{sid}')
def get_request(oid:UUID,sid:UUID,principal=Depends(require_operator_read_access)):
    return result(lambda:request_detail(principal,oid,sid))


@router.put('/{oid}/requests/{sid}')
def put_request(oid:UUID,sid:UUID,body:RequestInput,principal=Depends(require_operator_read_access)):
    return result(lambda:save_request(principal,oid,sid,body))


@router.post('/{oid}/requests/{sid}/decision')
def post_decision(oid:UUID,sid:UUID,body:DecisionInput,principal=Depends(require_operator_read_access)):
    return result(lambda:decide_request(principal,oid,sid,body))


@router.post('/{oid}/lifecycle/preview')
def preview_lifecycle(oid:UUID,body:LifecyclePreview,principal=Depends(require_operator_read_access)):
    return result(lambda:lifecycle(principal,oid,body))


@router.post('/{oid}/lifecycle/execute')
def execute_lifecycle(oid:UUID,body:LifecycleExecute,principal=Depends(require_operator_read_access)):
    return result(lambda:lifecycle(principal,oid,body,execute=True))
