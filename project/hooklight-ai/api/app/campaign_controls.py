"""Campaign-specific preferences, recipient admission and final human gate.

Immutable content/approval/selection/scheduling remain B04–B10. No transport here.
"""
import json
import os
from datetime import date,datetime,time,timezone
from typing import Literal
from uuid import UUID,uuid4,uuid5

from fastapi import APIRouter,Depends,Query,HTTPException
from pydantic import EmailStr,Field,model_validator

from .auth import AuthPrincipal,require_operator_internal_access,require_operator_manage_access
from .domain_contracts import Contract,document_hash
from .operator_repository import OperatorRepositoryError,_audit,_organization_cursor


class SettingsInput(Contract):
    expected_version:int=Field(ge=1,strict=True)
    preferred_start:time=time(9)
    preferred_end:time=time(18)

    @model_validator(mode='after')
    def window(self):
        from .platform_settings import settings as global_settings
        config=global_settings()[0]
        if not time.fromisoformat(config['allowed_start'])<=self.preferred_start<self.preferred_end<=time.fromisoformat(config['allowed_end']):
            raise ValueError('Elegí una franja dentro de 07:00–23:00.')
        if any(t.second or t.microsecond or t.tzinfo for t in [self.preferred_start,self.preferred_end]):
            raise ValueError('La franja usa horas y minutos de Argentina.')
        return self


class PersonInput(Contract):
    expected_version:int=Field(default=1,ge=1,strict=True)
    first_name:str=Field(min_length=1,max_length=100)
    last_name:str|None=Field(default=None,max_length=100)
    email:EmailStr
    area:str=Field(min_length=1,max_length=120)
    role:str=Field(default='Integrante del equipo',max_length=120)
    recipient_type:Literal['individual','shared_mailbox']='individual'
    shared_mailbox_label:str|None=Field(default=None,min_length=2,max_length=160)
    shared_mailbox_usage_scope:Literal['single_area','multiple_areas','organization']|None=None
    shared_mailbox_estimated_users:int|None=Field(default=None,ge=1,le=1000)
    site_id:UUID
    consent_confirmed:bool

    @model_validator(mode='after')
    def consent(self):
        if self.consent_confirmed is not True:raise ValueError('Confirmá que el destinatario está autorizado por la empresa.')
        if self.recipient_type=='shared_mailbox' and not all((self.shared_mailbox_label,self.shared_mailbox_usage_scope,self.shared_mailbox_estimated_users)):
            raise ValueError('La casilla de área requiere nombre, alcance y cantidad estimada.')
        return self


class PersonDecision(Contract):
    expected_version:int=Field(ge=1,strict=True)
    action:Literal['approve','disable','reactivate']


class GroupDecision(Contract):
    expected_versions:dict[UUID,int]=Field(min_length=1,max_length=10000)


class ProgrammingInput(SettingsInput):
    allowed_start_date:date
    allowed_end_date:date
    email_ids:tuple[UUID,...]=Field(min_length=1,max_length=10000)
    randomization_seed:str=Field(default='hooklight-v2',min_length=1,max_length=200)

    @model_validator(mode='after')
    def unique(self):
        if len(set(self.email_ids))!=len(self.email_ids):raise ValueError('No repitas correos en la programación.')
        return self


class ProgrammingApproval(Contract):
    expected_version:int=Field(ge=1,strict=True)
    preview_hash:str=Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key:UUID
    confirmation:Literal['APROBAR PROGRAMACION']


class CampaignFinishInput(Contract):
    expected_updated_at:datetime
    reason:str=Field(min_length=1,max_length=2000)


class EmptyCampaignDeleteInput(Contract):
    expected_updated_at:datetime


def finish_campaign(principal,cid,payload):
    with _organization_cursor(principal) as cur:
        campaign=_lock(cur,principal,cid,write=True)
        if campaign['updated_at']!=payload.expected_updated_at:
            raise OperatorRepositoryError('La campaña cambió. Actualizá antes de terminarla.',status_code=409)
        cur.execute("""UPDATE campaigns SET status='cancelled',is_active=false,activation_status='revoked',
          deactivated_at=clock_timestamp(),deactivation_reason=%s,updated_at=clock_timestamp() WHERE id=%s""",(payload.reason,cid))
        _audit(cur,principal,'campaign_deactivated','campaign',cid,{'reason':payload.reason})
        return {'status':'Terminada','report_available':False}


def delete_empty_campaign(principal,cid,payload):
    # Existing content and delivery evidence is never deleted by a UI shortcut.
    try:
        with _organization_cursor(principal) as cur:
            campaign=_lock(cur,principal,cid,write=True)
            if campaign['updated_at']!=payload.expected_updated_at:
                raise OperatorRepositoryError('La campaña cambió. Actualizá antes de eliminarla.',status_code=409)
            cur.execute('''SELECT EXISTS(SELECT 1 FROM campaign_emails WHERE campaign_id=%s)
              OR EXISTS(SELECT 1 FROM ai_campaign_drafts WHERE campaign_id=%s)
              OR EXISTS(SELECT 1 FROM campaign_deliveries WHERE campaign_id=%s) AS history''',(cid,cid,cid))
            if cur.fetchone()['history']:
                raise OperatorRepositoryError('La campaña conserva contenido o historial. Usá Terminar para conservar esa evidencia.',status_code=409)
            _audit(cur,principal,'campaign_deleted','campaign',cid,{'campaign_name':campaign['name']})
            cur.execute('DELETE FROM campaigns WHERE id=%s',(cid,))
            return {'deleted':True}
    except OperatorRepositoryError as exc:
        if getattr(exc.__cause__,'sqlstate',None)=='23503':
            raise OperatorRepositoryError('La campaña tiene registros vinculados y conserva su historial. Usá Terminar.',status_code=409) from exc
        raise


def save_programming(principal,cid,payload):
    from .campaign_policy import TZ,validate_period
    with _organization_cursor(principal) as cursor:
        campaign=_lock(cursor,principal,cid,write=True);control=settings(cursor,cid)
        if not control or control['version']!=payload.expected_version:
            raise OperatorRepositoryError('La programación cambió; actualizá su versión.',status_code=409)
        approval=campaign['activation_approved_at'] or datetime.now(timezone.utc)
        try:validate_period(payload.allowed_start_date,payload.allowed_end_date,approval,
                            window=(payload.preferred_start.isoformat(),payload.preferred_end.isoformat()))
        except ValueError as exc:raise OperatorRepositoryError(str(exc),status_code=409) from exc
        cursor.execute('SELECT allowed_start_date,allowed_end_date FROM organization_authorizations WHERE id=%s FOR SHARE',(campaign['authorization_id'],))
        authority=cursor.fetchone()
        start=datetime.combine(payload.allowed_start_date,time(7),TZ)
        end=datetime.combine(payload.allowed_end_date,payload.preferred_end,TZ)
        if start<authority['allowed_start_date'] or end>authority['allowed_end_date']:
            raise OperatorRepositoryError('Las fechas exceden el período institucional autorizado.',status_code=409)
        cursor.execute('SELECT id FROM campaign_emails WHERE campaign_id=%s AND id=ANY(%s::uuid[])',(cid,list(payload.email_ids)))
        if len(cursor.fetchall())!=len(payload.email_ids):raise OperatorRepositoryError('Correo fuera de esta campaña.',status_code=404)
        cursor.execute("SELECT min(sent_at) AS first,max(sent_at) AS last FROM campaign_deliveries WHERE campaign_id=%s AND status='sent'",(cid,))
        history=cursor.fetchone()
        if history['first'] and (start>history['first'] or end<history['last']):
            raise OperatorRepositoryError('El período debe conservar los envíos históricos.',status_code=409)
        cursor.execute('UPDATE campaigns SET start_date=%s,end_date=%s,updated_at=clock_timestamp() WHERE id=%s',(start,end,cid))
        cursor.execute('''UPDATE campaign_operator_controls SET preferred_start=%s,preferred_end=%s,version=version+1,
          programming_draft=%s::jsonb,approved_schedule_hash=NULL WHERE campaign_id=%s RETURNING version''',
          (payload.preferred_start,payload.preferred_end,payload.model_dump_json(),cid))
        version=cursor.fetchone()['version']
        cursor.execute('UPDATE organizations SET preferred_send_start=%s,preferred_send_end=%s WHERE id=%s',(payload.preferred_start,payload.preferred_end,principal.organization_id))
        _audit(cursor,principal,'campaign_programming_edited','campaign',cid,{'version':version,'emails':list(map(str,payload.email_ids))})
        return {'version':version,'approved':False,'execution_enabled':False}


def _programming_materialize(cursor,principal,cid,control,key,*,confirm):
    from .campaign_selections import _build_preview,confirm_execution_selection,SelectionConfirmInput
    from .campaign_manifest_schedule import _latest,_preview,confirm_manifest_schedule,ManifestScheduleInput,ManifestScheduleConfirmInput
    draft=control['programming_draft']
    if not draft:raise OperatorRepositoryError('Guardá fechas y correos antes de aprobar la programación.',status_code=409)
    selected=_build_preview(cursor,principal,cid,tuple(UUID(x) for x in draft['email_ids']))
    if not selected['can_confirm']:raise OperatorRepositoryError('Hay contenido o destinatarios que requieren revisión.',status_code=409)
    selection=confirm_execution_selection(principal,cid,SelectionConfirmInput(email_ids=tuple(draft['email_ids']),
        selection_id=selected['selection']['selection_id'],selection_hash=selected['selection_hash'],
        expected_version=selected['expected_version'],preview_hash=selected['preview_hash'],
        idempotency_key=uuid5(key,'selection')),_cursor=cursor)['selection']
    latest=_latest(cursor,cid)
    params=ManifestScheduleInput(selection_id=selection['selection_id'],selection_version=selection['version'],
       selection_hash=selection['content_hash'],expected_version=latest['version'] if latest else 1,
       allowed_start_date=draft['allowed_start_date'],allowed_end_date=draft['allowed_end_date'],randomization_seed=draft['randomization_seed'])
    preview=_preview(cursor,principal,cid,params)
    if confirm:
        preview=confirm_manifest_schedule(principal,cid,ManifestScheduleConfirmInput(**params.model_dump(),
             preview_hash=preview['preview_hash'],idempotency_key=uuid5(key,'schedule')),_cursor=cursor)
    return preview


def _programming_preview(cursor,principal,cid,control):
    cursor.execute('SAVEPOINT campaign_detail_preview')
    try:
        value=_programming_materialize(cursor,principal,cid,control,UUID(int=1),confirm=False)
        class Evidence(Contract):
            version:int
            preview:dict
        digest=document_hash('campaign_programming',Evidence(version=control['version'],preview=value))
        return {'version':control['version'],'preview_hash':digest,'preview':value,'execution_enabled':False}
    finally:
        cursor.execute('ROLLBACK TO SAVEPOINT campaign_detail_preview')
        cursor.execute('RELEASE SAVEPOINT campaign_detail_preview')


def programming(principal,cid,payload=None):
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid,write=True);control=settings(cursor,cid)
        if not control:raise OperatorRepositoryError('Configurá la franja preferida.',status_code=409)
        digest=document_hash('campaign_programming_approval',payload) if payload else None
        if payload:
            cursor.execute('SELECT actor_user_id::text,request_hash,result FROM campaign_detail_requests WHERE campaign_id=%s AND idempotency_key=%s',(cid,payload.idempotency_key))
            old=cursor.fetchone()
            if old:
                if old['actor_user_id']!=principal.user_id or old['request_hash']!=digest:raise OperatorRepositoryError('Este intento ya tiene otros datos.',status_code=409)
                return {**old['result'],'replayed':True}
        preview=_programming_preview(cursor,principal,cid,control)
        if not payload:return preview
        if payload.expected_version!=control['version'] or payload.preview_hash!=preview['preview_hash']:
            raise OperatorRepositoryError('El repaso cambió; revisá la programación actualizada.',status_code=409)
        answer=_programming_materialize(cursor,principal,cid,control,payload.idempotency_key,confirm=True)
        serialized=json.loads(json.dumps(answer,default=str))
        cursor.execute('INSERT INTO campaign_detail_requests(organization_id,campaign_id,idempotency_key,actor_user_id,request_hash,result) VALUES(%s,%s,%s,%s,%s,%s::jsonb)',
            (principal.organization_id,cid,payload.idempotency_key,principal.user_id,digest,json.dumps(serialized)))
        return {**serialized,'replayed':False}


def settings(cursor,cid):
    if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() not in {'true','1','yes'}:return None
    cursor.execute('SELECT * FROM campaign_operator_controls WHERE campaign_id=%s',(cid,))
    return cursor.fetchone()


def _lock(cursor,principal,cid,*,write=False):
    if write and (principal.token_kind!='user' or principal.role not in {'platform_admin','campaign_manager'}):
        raise OperatorRepositoryError('La edición requiere un gestor humano.',status_code=403)
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b09:slots:{principal.organization_id}',))
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b08:{principal.organization_id}:{cid}',))
    cursor.execute('SELECT * FROM campaigns WHERE id=%s FOR UPDATE',(cid,))
    c=cursor.fetchone()
    if not c:raise OperatorRepositoryError('Campaña fuera de esta organización.',status_code=404)
    if write and (c['status'] in {'completed','cancelled','archived'} or c['results_closed_at'] is not None):
        raise OperatorRepositoryError('La campaña terminó.',status_code=409)
    cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind',%s,true)",(principal.user_id,principal.token_kind))
    return c


def seed_recipients(cursor,cid):
    cursor.execute('''INSERT INTO campaign_recipient_controls(organization_id,campaign_id,participant_id,frequency_key)
      SELECT c.organization_id,c.id,p.id,p.id FROM campaigns c JOIN participants p ON p.organization_id=c.organization_id
      WHERE c.id=%s AND p.is_active AND (p.campaign_scope_id IS NULL OR p.campaign_scope_id=c.id)
      AND hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)
      ON CONFLICT(campaign_id,participant_id) DO NOTHING''',(cid,))


def save_settings(principal,cid,payload):
    enabled()
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid,write=True)
        current=settings(cursor,cid)
        if (current['version'] if current else 1)!=payload.expected_version:
            raise OperatorRepositoryError('La configuración cambió; actualizá la campaña.',status_code=409)
        cursor.execute('''INSERT INTO campaign_operator_controls(organization_id,campaign_id,version,preferred_start,preferred_end)
          VALUES(%s,%s,2,%s,%s) ON CONFLICT(campaign_id) DO UPDATE SET version=campaign_operator_controls.version+1,
          preferred_start=EXCLUDED.preferred_start,preferred_end=EXCLUDED.preferred_end,approved_schedule_hash=NULL
          RETURNING *''',(principal.organization_id,cid,payload.preferred_start,payload.preferred_end))
        result=cursor.fetchone();seed_recipients(cursor,cid)
        cursor.execute('UPDATE organizations SET preferred_send_start=%s,preferred_send_end=%s WHERE id=%s',(payload.preferred_start,payload.preferred_end,principal.organization_id))
        _audit(cursor,principal,'campaign_preferences_updated','campaign',cid,{'version':result['version']})
        return result


def require_recipient_gate(cursor,cid,*,confirmed=True):
    if settings(cursor,cid) is None:
        if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() in {'true','1','yes'}:
            raise OperatorRepositoryError('Confirmá destinatarios y configurá la programación en el detalle de campaña.',status_code=409)
        return
    cursor.execute('''SELECT count(*) AS total,count(*) FILTER(WHERE NOT r.confirmed OR NOT p.consent) AS pending
      FROM campaign_recipient_controls r JOIN participants p ON p.id=r.participant_id
      WHERE r.campaign_id=%s AND r.enabled''',(cid,))
    counts=cursor.fetchone()
    if not counts['total'] or (confirmed and counts['pending']):
        raise OperatorRepositoryError('Confirmá los destinatarios habilitados antes de iniciar.',status_code=409)


def policy_context(cursor,cid,*,approval_at=None):
    control=settings(cursor,cid)
    if not control:
        if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() in {'true','1','yes'}:
            raise OperatorRepositoryError('Guardá la franja y los correos en Editar programación antes de programar.',status_code=409)
        return None
    cursor.execute('SELECT activation_approved_at,status FROM campaigns WHERE id=%s',(cid,))
    campaign=cursor.fetchone()
    cursor.execute('''SELECT d.participant_id::text,d.sequence_number,d.scheduled_for,d.sent_at,e.id::text AS email_id,
       COALESCE(r.frequency_key,d.participant_id)::text AS frequency_key
       FROM campaign_deliveries d JOIN ai_campaign_drafts a ON a.id=d.draft_id
       JOIN campaign_email_artifacts f ON f.id=a.artifact_id JOIN campaign_emails e ON e.id=f.email_id
       LEFT JOIN campaign_recipient_controls r ON r.campaign_id=d.campaign_id AND r.participant_id=d.participant_id
       WHERE d.campaign_id=%s AND d.status NOT IN ('pending','cancelled','failed')''',(cid,))
    old=list(cursor.fetchall())
    cursor.execute("SELECT 1 FROM campaign_execution_units WHERE campaign_id=%s AND state IN ('claimed','dispatching','uncertain') LIMIT 1",(cid,))
    if cursor.fetchone():raise OperatorRepositoryError('Hay una entrega en proceso o sin resultado confirmado; resolvela antes de reprogramar.',status_code=409)
    from .campaign_policy import TZ
    history=[{'participant_id':r['participant_id'],'frequency_key':r['frequency_key'],'email_id':r['email_id'],
              'sequence_number':r['sequence_number'],'scheduled_at':(r['sent_at'] or r['scheduled_for']).isoformat(),
              'local_date':(r['sent_at'] or r['scheduled_for']).astimezone(TZ).date().isoformat()} for r in old]
    from .platform_settings import settings as global_settings
    config=global_settings()[0]
    return dict(platform_policy=config,approval_at=campaign['activation_approved_at'] or approval_at or datetime.now(timezone.utc),
        window=(control['preferred_start'].isoformat(),control['preferred_end'].isoformat()),history=history,
        now=datetime.now(timezone.utc))


def roster(principal,cid,*,search='',limit=25,offset=0):
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid)
        cursor.execute('''SELECT r.*,p.first_name,p.last_name,p.email,p.area,p.role,p.recipient_type,p.shared_mailbox_label,
          p.site_id::text,count(*) OVER() AS matched_total FROM campaign_recipient_controls r
          JOIN participants p ON p.id=r.participant_id WHERE r.campaign_id=%s
          AND (%s='' OR concat_ws(' ',p.first_name,p.last_name,p.email,p.area) ILIKE %s)
          ORDER BY p.email,p.id LIMIT %s OFFSET %s''',(cid,search,'%'+search+'%',limit,offset))
        rows=list(cursor.fetchall())
        return {'items':rows,'total':rows[0]['matched_total'] if rows else 0,'limit':limit,'offset':offset}


def save_person(principal,cid,payload,pid=None):
    with _organization_cursor(principal) as cursor:
        campaign=_lock(cursor,principal,cid,write=True)
        if settings(cursor,cid) is None:raise OperatorRepositoryError('Configurá la campaña antes de editar destinatarios.',status_code=409)
        old=None
        if pid:
            cursor.execute('SELECT * FROM campaign_recipient_controls WHERE campaign_id=%s AND participant_id=%s FOR UPDATE',(cid,pid))
            old=cursor.fetchone()
            if not old:raise OperatorRepositoryError('Destinatario fuera de la campaña.',status_code=404)
            if old['version']!=payload.expected_version:raise OperatorRepositoryError('El destinatario cambió.',status_code=409)
        cursor.execute('SELECT id FROM organization_sites WHERE organization_id=%s AND id=%s',(principal.organization_id,payload.site_id))
        if not cursor.fetchone():raise OperatorRepositoryError('La sede no pertenece a esta organización.',status_code=404)
        cursor.execute('''SELECT 1 FROM campaign_recipient_controls r JOIN participants p ON p.id=r.participant_id
          WHERE r.campaign_id=%s AND r.enabled AND lower(p.email)=lower(%s) AND (%s::uuid IS NULL OR p.id<>%s::uuid)''',(cid,str(payload.email),pid,pid))
        if cursor.fetchone():raise OperatorRepositoryError('El correo ya está habilitado en esta campaña.',status_code=409)
        new_id=uuid4()
        # Editing creates a successor; old identities and sent payloads are untouched.
        if old:
            cursor.execute('UPDATE participants SET is_active=false WHERE id=%s AND campaign_scope_id=%s',(pid,cid))
        cursor.execute('''INSERT INTO participants(id,organization_id,intake_submission_id,name,email,consent,first_name,last_name,
          area,role,recipient_type,shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users,site_id,campaign_scope_id)
          VALUES(%s,%s,%s,%s,%s,true,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
          (new_id,principal.organization_id,campaign['authorization_id'],payload.first_name,str(payload.email),payload.first_name,payload.last_name,
           payload.area,payload.role,payload.recipient_type,payload.shared_mailbox_label,payload.shared_mailbox_usage_scope,payload.shared_mailbox_estimated_users,payload.site_id,cid))
        if old:
            cursor.execute('UPDATE campaign_recipient_controls SET enabled=false,confirmed=false,version=version+1 WHERE campaign_id=%s AND participant_id=%s',(cid,pid))
        cursor.execute('''INSERT INTO campaign_recipient_controls(organization_id,campaign_id,participant_id,frequency_key,supersedes)
          VALUES(%s,%s,%s,%s,%s)''',(principal.organization_id,cid,new_id,old['frequency_key'] if old else new_id,pid))
        _audit(cursor,principal,'campaign_recipient_edited' if old else 'campaign_recipient_added','campaign',cid,{'participant_id':str(new_id),'supersedes':str(pid) if pid else None})
        return {'participant_id':str(new_id),'version':1,'confirmed':False}


def decide_people(principal,cid,decisions):
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid,write=True)
        for pid,decision in sorted(decisions.items()):
            cursor.execute('SELECT * FROM campaign_recipient_controls WHERE campaign_id=%s AND participant_id=%s FOR UPDATE',(cid,pid))
            old=cursor.fetchone()
            if not old:raise OperatorRepositoryError('Destinatario fuera de la campaña.',status_code=404)
            if old['version']!=decision.expected_version:raise OperatorRepositoryError('Cambió un destinatario; revisá el grupo.',status_code=409)
            if decision.action=='approve' and not old['enabled']:raise OperatorRepositoryError('No se aprueban destinatarios deshabilitados.',status_code=409)
            cursor.execute('''UPDATE campaign_recipient_controls SET enabled=%s,confirmed=%s,version=version+1
              WHERE campaign_id=%s AND participant_id=%s''',
              (old['enabled'] if decision.action=='approve' else decision.action=='reactivate',decision.action=='approve',cid,pid))
            _audit(cursor,principal,'campaign_recipient_'+decision.action,'campaign',cid,{'participant_id':str(pid)})
        return {'updated':len(decisions)}


def enabled():
    if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() not in {'true','1','yes'}:
        raise HTTPException(status_code=404,detail='El detalle de campaña todavía no está instalado.')


router=APIRouter(prefix='/v1/operator/campaigns/{cid}/detail',dependencies=[Depends(enabled)])


def overview(principal,cid):
    from .campaign_detail_reads import detail
    return detail(principal,cid)


@router.get('')
def get_detail(cid:str,principal=Depends(require_operator_internal_access)):
    return result(lambda:overview(principal,cid))


@router.post('/finish')
def post_finish(cid:str,payload:CampaignFinishInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:finish_campaign(principal,cid,payload))


@router.post('/delete')
def post_delete(cid:str,payload:EmptyCampaignDeleteInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:delete_empty_campaign(principal,cid,payload))


def result(fn):
    from .main import _operator_result
    return _operator_result(fn)


@router.put('/preferences')
def put_preferences(cid:str,payload:SettingsInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:save_settings(principal,cid,payload))


@router.put('/programming')
def put_programming(cid:str,payload:ProgrammingInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:save_programming(principal,cid,payload))


@router.post('/programming/preview')
def preview_programming(cid:str,principal=Depends(require_operator_manage_access)):
    return result(lambda:programming(principal,cid))


@router.post('/programming/approve')
def approve_programming(cid:str,payload:ProgrammingApproval,principal=Depends(require_operator_manage_access)):
    return result(lambda:programming(principal,cid,payload))


@router.get('/recipients')
def get_recipients(cid:str,search:str=Query('',max_length=160),group:Literal['','corporate','personal','shared']='',limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0),principal=Depends(require_operator_internal_access)):
    from .campaign_detail_reads import recipients
    return result(lambda:recipients(principal,cid,search=search,group=group,limit=limit,offset=offset))


@router.post('/recipients')
def post_recipient(cid:str,payload:PersonInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:save_person(principal,cid,payload))


@router.put('/recipients/{pid}')
def put_recipient(cid:str,pid:UUID,payload:PersonInput,principal=Depends(require_operator_manage_access)):
    return result(lambda:save_person(principal,cid,payload,pid))


@router.post('/recipients/{pid}/decision')
def post_decision(cid:str,pid:UUID,payload:PersonDecision,principal=Depends(require_operator_manage_access)):
    return result(lambda:decide_people(principal,cid,{pid:payload}))


@router.post('/recipients-approval')
def post_group(cid:str,payload:GroupDecision,principal=Depends(require_operator_manage_access)):
    return result(lambda:decide_people(principal,cid,{pid:PersonDecision(expected_version=v,action='approve') for pid,v in payload.expected_versions.items()}))
