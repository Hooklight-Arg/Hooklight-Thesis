"""Review candidate: consent creates drafts; human decisions still own execution."""
from .admin_audit import system_connect as audited_connect
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends
from pydantic import Field, model_validator, field_validator

from .auth import AuthPrincipal, require_operator_internal_access, require_operator_manage_access
from .campaign_creation import AUTHORIZATIONS, CampaignCreateInput, create_context_campaign
from .campaign_emails import _campaign, human_text
from .domain_contracts import Contract
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor
from .runtime_config import campaign_runtime_enabled


def enabled():
    return campaign_runtime_enabled() and os.getenv('HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED','false').lower()=='true'


def ensure_draft(cursor, principal, authorization_id):
    """Same transaction as approval/admission. One receipt per authorization."""
    if not enabled():
        return None
    if principal.token_kind!='user' or principal.role not in {'platform_admin','campaign_manager','approver'}:
        raise OperatorRepositoryError('La preparación requiere una aprobación humana.',status_code=403)
    oid=principal.organization_id
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'auto-campaign:{oid}',))
    cursor.execute('SELECT campaign_id FROM campaign_automatic_preparations WHERE organization_id=%s AND authorization_id=%s',
        (oid,authorization_id))
    previous=cursor.fetchone()
    if previous:
        return previous['campaign_id']
    cursor.execute(AUTHORIZATIONS+' AND a.id=%s::uuid',(oid,str(authorization_id)))
    if not cursor.fetchone():
        raise OperatorRepositoryError('La autorización debe estar aprobada y vigente.',status_code=409)
    cursor.execute('''SELECT c.id,c.status,c.is_active,
        EXISTS(SELECT 1 FROM ai_campaign_drafts WHERE campaign_id=c.id)
        OR EXISTS(SELECT 1 FROM campaign_emails WHERE campaign_id=c.id)
        OR EXISTS(SELECT 1 FROM campaign_deliveries WHERE campaign_id=c.id) AS has_content
        FROM campaigns c WHERE c.organization_id=%s AND c.authorization_id=%s
        ORDER BY c.created_at NULLS FIRST,c.id LIMIT 1 FOR UPDATE OF c''',(oid,authorization_id))
    existing=cursor.fetchone()
    if existing:
        # Earlier intake versions already created an empty campaign before review.
        # Adopt it rather than create a second campaign or replace historical work.
        state='ready' if existing['has_content'] or existing['status']!='draft' or existing['is_active'] else 'pending'
        cursor.execute('''INSERT INTO campaign_automatic_preparations
            (organization_id,authorization_id,campaign_id,actor_user_id,state) VALUES(%s,%s,%s,%s,%s)''',
            (oid,authorization_id,existing['id'],principal.user_id,state))
        _audit(cursor,principal,'campaign_automatic_draft_reused','campaign',existing['id'],{'authorization_id':str(authorization_id)})
        return existing['id']
    cursor.execute('SELECT name FROM organizations WHERE id=%s',(oid,))
    base='Simulación '+cursor.fetchone()['name']
    cursor.execute('SELECT name FROM campaigns WHERE organization_id=%s ORDER BY name',(oid,))
    names={r['name'] for r in cursor.fetchall()}
    from .campaign_scheduler import LOCAL_TIMEZONE
    suffix=datetime.now(LOCAL_TIMEZONE).strftime('%m/%Y')
    name=base[:240]
    if names:
        name=base[:230]+' '+suffix
    counter=2
    while name in names:
        tail=f' {suffix} ({counter})';name=base[:240-len(tail)]+tail;counter+=1
    # B03's transaction, validation, receipt and audit remain the canonical writer.
    campaign=create_context_campaign(principal,oid,CampaignCreateInput(name=name,authorization_id=authorization_id,
        idempotency_key=uuid5(UUID(str(authorization_id)),'automatic-campaign')), _cursor=cursor)['campaign']
    cursor.execute('''INSERT INTO campaign_automatic_preparations(organization_id,authorization_id,campaign_id,actor_user_id)
        VALUES(%s,%s,%s,%s)''',(oid,authorization_id,campaign['id'],principal.user_id))
    return campaign['id']


@contextmanager
def preparation_lock(principal, cid):
    # Session lock covers the short independent domain transactions and n8n call.
    # Connection close releases it after an interruption; persisted steps replay.
    import psycopg
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],autocommit=True) as conn:
        key=f'automatic-prepare:{principal.organization_id}:{cid}'
        if not conn.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',(key,)).fetchone()[0]:
            raise OperatorRepositoryError('La preparación ya está en curso. Actualizá su estado.',status_code=409)
        try:
            yield
        finally:
            conn.execute('SELECT pg_advisory_unlock(hashtextextended(%s,0))',(key,))


SCENARIOS=(
    ('Acceso institucional','Revisión preventiva de acceso al portal institucional'),
    ('Documento compartido','Invitación a revisar un documento compartido del área'),
    ('Aviso del equipo','Aviso sobre una actualización de los procesos del equipo'),
    ('Capacitación','Invitación a una actividad interna de capacitación'),
)


def prepare(principal, cid, *, generate=None):
    """Resumable preparation. Never regenerate an existing version or approve."""
    if not enabled():
        raise OperatorRepositoryError('La automatización está pendiente de instalación LOCAL.',status_code=404)
    from .campaign_emails import EmailCreateInput, create_campaign_email, load_campaign_email
    from .campaign_recipients import RecipientSelectionInput, replace_email_recipients, load_email_recipients
    from .campaign_scheduler import build_campaign_schedule_preview, LOCAL_TIMEZONE
    from .models import CampaignSchedulePreviewRequest, ScheduleParticipant
    from .campaign_recipients import authorized_rows
    from .auth import issue_access_token
    from .auth_repository import Membership
    from .n8n_orchestrator import orchestrate_generation
    from .campaign_revisions import RevisionGenerateInput
    with preparation_lock(principal,cid):
        with _organization_cursor(principal) as cur:
            _campaign(cur,cid)
            cur.execute('SELECT * FROM campaign_automatic_preparations WHERE campaign_id=%s',(cid,));job=cur.fetchone()
            if not job:
                raise OperatorRepositoryError('Esta campaña no tiene preparación automática.',status_code=404)
            if str(job['actor_user_id'])!=principal.user_id:
                raise OperatorRepositoryError('El administrador que aprobó debe reintentar la preparación original.',status_code=409)
            if job['state']=='ready':
                return {'campaign_id':cid,'state':'ready','schedule_preview':job['schedule_preview'],'execution_enabled':False}
            _campaign(cur,cid,editable=True)
            cur.execute('SELECT start_date,end_date FROM campaigns WHERE id=%s',(cid,));window=cur.fetchone()
        try:
            with _organization_cursor(principal) as cur:
                rows=authorized_rows(cur,cid)
            days=(window['end_date'].astimezone(LOCAL_TIMEZONE).date()-window['start_date'].astimezone(LOCAL_TIMEZONE).date()).days+1
            count=min(4,max(1,days))
            for index,(name,scenario) in enumerate(SCENARIOS[:count]):
                key=lambda step:uuid5(UUID(str(job['authorization_id'])),f'automatic:{index}:{step}')
                email=create_campaign_email(principal,cid,EmailCreateInput(name=name,scenario=scenario,idempotency_key=key('email')))['email']
                detail=load_campaign_email(principal,cid,email['email_id'])
                # Content edited/generated by the admin is never replaced on retry.
                if detail.get('revisions_count',0):
                    continue
                with _organization_cursor(principal) as cur:
                    cur.execute('SELECT 1 FROM campaign_email_revisions WHERE email_id=%s',(email['email_id'],))
                    if cur.fetchone():
                        continue
                    cur.execute('UPDATE campaign_emails SET generation_variant=%s WHERE id=%s',(index+1,email['email_id']))
                recipients=load_email_recipients(principal,cid,email['email_id'])
                if not recipients['recipient_set']:
                    replace_email_recipients(principal,cid,email['email_id'],RecipientSelectionInput(
                        basis='all_authorized_snapshot',expected_version=email['version'],idempotency_key=key('recipients')))
                    recipients=load_email_recipients(principal,cid,email['email_id'])
                snapshot=recipients['recipient_set']
                payload=RevisionGenerateInput(idempotency_key=key('generate'),expected_version=recipients['email']['version'],
                    recipient_set_id=snapshot['document']['recipient_set_id'],recipient_set_version=snapshot['document']['version'],
                    recipient_set_hash=snapshot['content_hash'])
                if generate:
                    generate(principal,cid,email['email_id'],payload)
                else:
                    token=issue_access_token(Membership(principal.user_id,principal.email,principal.organization_id,
                        principal.organization_name,principal.role,principal.analysis_enabled))
                    orchestrate_generation(cid,'Bearer '+token,email_id=email['email_id'],revision_request=payload.model_dump(mode='json'))
            with _organization_cursor(principal) as cur:
                cur.execute('''SELECT document->'recipient'->>'participant_id' AS participant_id,
                    document->'content'->>'subject' AS subject,document->'content'->>'html_body' AS html
                    FROM campaign_email_artifacts WHERE campaign_id=%s
                    AND revision_id IN (SELECT DISTINCT ON(email_id) id FROM campaign_email_revisions
                        WHERE campaign_id=%s ORDER BY email_id,number DESC)''',(cid,cid))
                seen={}
                for artifact in cur.fetchall():
                    signatures=seen.setdefault(artifact['participant_id'],set())
                    signature=(artifact['subject'].strip().casefold(),artifact['html'].strip())
                    if signature in signatures:
                        raise OperatorRepositoryError('Se detectaron correos repetidos: editá o regenerá las variantes antes de continuar.',status_code=409)
                    signatures.add(signature)
            preview=build_campaign_schedule_preview(CampaignSchedulePreviewRequest(campaign_id=cid,
                participants=[ScheduleParticipant(participant_id=r['participant_id'],email=r['email'],
                    recipient_type=r['recipient_type'],recipient_label=r.get('shared_mailbox_label')) for r in rows],
                allowed_start_date=window['start_date'].astimezone(LOCAL_TIMEZONE).date(),
                allowed_end_date=window['end_date'].astimezone(LOCAL_TIMEZONE).date(),emails_per_participant=count,
                randomization_seed='automatic:'+str(job['authorization_id'])))
            if not preview.schedulable:
                raise OperatorRepositoryError('El período no permite una programación válida.',status_code=409)
            with _organization_cursor(principal) as cur:
                cur.execute("UPDATE campaign_automatic_preparations SET state='ready',failure_code=NULL,schedule_preview=%s::jsonb,updated_at=NOW() WHERE campaign_id=%s",
                    (preview.model_dump_json(),cid))
                _audit(cur,principal,'campaign_automatically_prepared','campaign',cid,{'emails':count,'execution_enabled':False})
            return {'campaign_id':cid,'state':'ready','schedule_preview':preview.model_dump(mode='json'),'execution_enabled':False}
        except Exception:
            with _organization_cursor(principal) as cur:
                cur.execute("UPDATE campaign_automatic_preparations SET state='blocked',failure_code='preparation_incomplete',updated_at=NOW() WHERE campaign_id=%s",(cid,))
            raise


def after_approval(principal, result, authorization_id):
    """Approval is durable even if generation/n8n is unavailable."""
    if not enabled():
        return result
    from .auth_repository import switch_active_organization
    oid=result.get('organization_id') or principal.organization_id
    membership=switch_active_organization(user_id=principal.user_id,email=principal.email,organization_id=str(oid))
    if not membership:
        return {**result,'preparation':{'state':'blocked','reason':'Seleccioná la organización autorizada.'}}
    scoped=replace(principal,organization_id=str(oid),organization_name=membership.organization_name,role=membership.role)
    with _organization_cursor(scoped) as cur:
        cur.execute('SELECT campaign_id FROM campaign_automatic_preparations WHERE authorization_id=%s',(authorization_id,))
        job=cur.fetchone()
    if not job:
        return result
    try:
        prepared=prepare(scoped,job['campaign_id'])
    except Exception:
        prepared={'campaign_id':job['campaign_id'],'state':'blocked','reason':'El borrador está creado. Reintentá la preparación desde la campaña.'}
    return {**result,'preparation':prepared}


class SettingsInput(Contract):
    name: str = Field(min_length=1,max_length=240)
    difficulty: Literal['baja','media','alta']
    start_date: datetime
    end_date: datetime
    campaign_goal: str = Field(max_length=1200)
    expected_updated_at: datetime

    _name=field_validator('name',mode='before')(human_text)

    @model_validator(mode='after')
    def validate_window(self):
        if not self.start_date.tzinfo or not self.end_date.tzinfo or self.end_date<self.start_date:
            raise ValueError('Indicá un período válido con zona horaria.')
        return self


def settings(principal,cid,payload=None):
    with _organization_cursor(principal) as cur:
        cur.execute('SELECT id FROM campaigns WHERE id=%s FOR UPDATE',(cid,))
        if payload:
            _campaign(cur,cid,editable=True)
        cur.execute('''SELECT c.name,c.difficulty,c.start_date,c.end_date,c.campaign_goal,c.updated_at,
            a.allowed_start_date,a.allowed_end_date,p.state AS preparation_state,p.schedule_preview
            FROM campaigns c JOIN organization_authorizations a ON a.id=c.authorization_id
            LEFT JOIN campaign_automatic_preparations p ON p.campaign_id=c.id WHERE c.id=%s''',(cid,))
        data=cur.fetchone()
        if data is None:
            raise OperatorRepositoryError('La campaña no está disponible.',status_code=404)
        if payload:
            from .campaign_controls import settings as detail_settings
            if detail_settings(cur,cid) is not None:
                from .campaign_policy import validate_period
                from .campaign_scheduler import LOCAL_TIMEZONE
                cur.execute('SELECT activation_approved_at FROM campaigns WHERE id=%s',(cid,))
                approval=cur.fetchone()['activation_approved_at'] or datetime.now(timezone.utc)
                try:validate_period(payload.start_date.astimezone(LOCAL_TIMEZONE).date(),payload.end_date.astimezone(LOCAL_TIMEZONE).date(),approval)
                except ValueError as exc:raise OperatorRepositoryError(str(exc),status_code=409) from exc
                cur.execute('UPDATE campaign_operator_controls SET approved_schedule_hash=NULL WHERE campaign_id=%s',(cid,))
            if payload.expected_updated_at!=data['updated_at']:
                raise OperatorRepositoryError('La campaña cambió. Actualizá antes de guardar.',status_code=409)
            if not data['allowed_start_date']<=payload.start_date<=payload.end_date<=data['allowed_end_date']:
                raise OperatorRepositoryError('La programación debe quedar dentro del período autorizado.',status_code=409)
            content_changed=(payload.difficulty,payload.campaign_goal)!=(data['difficulty'],data['campaign_goal'] or '')
            cur.execute('''UPDATE campaigns SET name=%s,difficulty=%s,start_date=%s,end_date=%s,campaign_goal=%s,updated_at=clock_timestamp()
                WHERE id=%s''',(payload.name,payload.difficulty,payload.start_date,payload.end_date,payload.campaign_goal,cid))
            cur.execute("UPDATE campaign_automatic_preparations SET schedule_preview=NULL WHERE campaign_id=%s",(cid,))
            # New revisions are required after a context change; old evidence stays immutable.
            if content_changed:
                cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(principal.user_id,))
                cur.execute('UPDATE campaign_emails SET version=version+1,updated_at=NOW() WHERE campaign_id=%s',(cid,))
                # Execution gate also compares the context marker below.
                cur.execute("UPDATE campaigns SET content_review_required_at=clock_timestamp() WHERE id=%s",(cid,))
            _audit(cur,principal,'campaign_settings_updated','campaign',cid,{'content_review_required':content_changed})
            return {'saved':True,'content_review_required':content_changed,'execution_enabled':False}
        return data


router=APIRouter(prefix='/v1/operator/campaigns')


@router.get('/{cid}/settings')
def read_settings(cid:str,principal:AuthPrincipal=Depends(require_operator_internal_access)):
    from .main import _operator_result
    return _operator_result(lambda:settings(principal,cid))


@router.patch('/{cid}/settings')
def write_settings(cid:str,payload:SettingsInput,principal:AuthPrincipal=Depends(require_operator_manage_access)):
    from .main import _operator_result
    return _operator_result(lambda:settings(principal,cid,payload))


@router.post('/{cid}/prepare-automatic')
def retry_preparation(cid:str,principal:AuthPrincipal=Depends(require_operator_manage_access)):
    from .main import _operator_result
    return _operator_result(lambda:prepare(principal,cid))
