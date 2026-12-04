from .platform_settings import runtime_value
"""B10: durable admission of exact due B09 intentions, LOCAL Mailpit only.

Transport admission is at most once. A dispatch with an unknown outcome is never
leased/reclaimed: SMTP cannot promise exactly once after response loss.
"""
import json
import os
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from pydantic import Field, ConfigDict

from . import auth
from .campaign_emails import _campaign, _access
from .campaign_manifest_schedule import _latest, schedule_hash
from .campaign_selections import _current, _read_selection
from .domain_commands import ActivateRequest
from .domain_contracts import Contract, Digest, ExecutionSelection, document_hash
from .email_transport import validate_campaign_sender
from .local_tracking import render_local_delivery_html
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor, audit_simulation_delivery
from .runtime_config import (is_local_environment, is_local_safe_mode, live_campaign_mode,
    production_campaigns_enabled, oidc_is_configured, tracking_base_url, RuntimeConfigurationError)
from .models import OperatorCampaignActivationRequest


class LegacyActivationInput(OperatorCampaignActivationRequest):
    model_config = ConfigDict(extra='forbid')


class ExecutionActivationInput(Contract):
    schedule_id: UUID
    schedule_version: int = Field(ge=2, strict=True)
    schedule_hash: Digest
    selection_id: UUID
    selection_hash: Digest
    expected_version: int = Field(ge=2, strict=True)
    preview_hash: Digest
    idempotency_key: UUID
    confirmation: Literal['ACTIVAR']
    notes: str = Field(default='', max_length=2000)


class ExecutionDispatchInput(Contract):
    schema_version: Literal['hooklight.execution.v1']
    organization_id: UUID
    campaign_id: str
    schedule_id: UUID
    schedule_version: int = Field(ge=2, strict=True)
    intention_id: UUID
    execution_id: UUID
    delivery_id: UUID
    payload_hash: Digest


class ExecutionCompletionInput(ExecutionDispatchInput):
    outcome: Literal['sent', 'failed', 'uncertain']


class ExecutionRunInput(Contract):
    schedule_id: UUID
    schedule_version: int = Field(ge=2,strict=True)
    schedule_hash: Digest
    confirmation: Literal['ENVIAR A MAILPIT']
    max_units: int = Field(default=20,ge=1,le=20,strict=True)


def mailpit_preflight():
    """NOOP only: an unavailable sink must fail before claiming any new unit."""
    import smtplib
    config=configuration()
    if config['transport']!='mailpit':
        raise OperatorRepositoryError('Esta acción sólo captura en Mailpit.',status_code=409)
    if len(os.getenv('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN',''))<16:
        raise OperatorRepositoryError('El transporte LOCAL no está configurado. No se reservó ninguna entrega.',status_code=503)
    try:
        with smtplib.SMTP(config['mailpit_host'],int(config['mailpit_port']),timeout=5) as smtp:
            if smtp.noop()[0]!=250:raise OSError('Mailpit not ready')
    except (OSError,ValueError,smtplib.SMTPException) as exc:
        raise OperatorRepositoryError('Mailpit no está disponible. No se reservó ni envió ninguna entrega nueva; iniciá el buzón LOCAL y volvé a comprobar.',status_code=503) from exc


def run_authorized_mailpit_execution(principal,cid,payload):
    """Human dispatch of due, already-authorized B10 units; never legacy transport."""
    if principal.token_kind!='user' or principal.role not in {'platform_admin','approver'}:
        raise OperatorRepositoryError('Se requiere un aprobador humano.',status_code=403)
    mailpit_preflight()
    with _organization_cursor(principal,read_only=True) as cursor:
        cursor.execute('SELECT id FROM campaigns WHERE id=%s',(cid,))
        if cursor.fetchone() is None:
            raise OperatorRepositoryError('La campaña no existe en esta organización.',status_code=404)
        schedule=_latest(cursor,cid)
        if not schedule or (schedule['schedule_id'],schedule['version'],schedule['content_hash'])!=(str(payload.schedule_id),payload.schedule_version,payload.schedule_hash):
            raise OperatorRepositoryError('Cambió la agenda autorizada.',status_code=409)
    results=[]
    for _ in range(payload.max_units):
        membership=auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin','approver'}:
            raise OperatorRepositoryError('El permiso fue revocado.',status_code=401)
        claimed=claim_manifest_execution(principal,cid)
        if claimed['delivery']!='claimed':break
        result=dispatch_manifest_execution(principal,ExecutionDispatchInput(**claimed['unit']))
        results.append(result)
        if result.get('delivery')!='sent':break
    return {'transport':'mailpit','results':results,'execution':load_manifest_execution(principal,cid)}


def configuration():
    if live_campaign_mode():
        if production_campaigns_enabled() and not oidc_is_configured():
            raise OperatorRepositoryError('Falta configurar el ingreso OIDC para campañas de producción.',status_code=409)
        from .runtime_config import mailgun_webhook_signing_key
        if (runtime_value('HOOKLIGHT_LIVE_TEST_SEND_ENABLED')!='true' or os.getenv('HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY')!='true'
            or not os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID','').strip() or len(mailgun_webhook_signing_key())<16):
            raise OperatorRepositoryError('El perfil de envío real LOCAL no está preparado. No se reservó ni envió correo.',status_code=409)
        try:
            url=tracking_base_url()
        except RuntimeConfigurationError as exc:
            raise OperatorRepositoryError('Falta el túnel temporal HTTPS para tracking.',status_code=409) from exc
        # Preserve the existing persisted transport enum and frozen manifests.
        # Authentication and public origin retain their actual production profile.
        return {'mode':'local_live_test','transport':'mailgun','tracking_url':url,
            'credential_id':os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID')}
    if not is_local_environment() or not is_local_safe_mode() or runtime_value('HOOKLIGHT_EMAIL_TRANSPORT','disabled') != 'mailpit':
        raise OperatorRepositoryError('La ejecución B10 exige LOCAL safe y Mailpit.', status_code=409)
    try:
        url = tracking_base_url()
    except RuntimeConfigurationError as exc:
        raise OperatorRepositoryError('Tracking LOCAL incompatible.',status_code=409) from exc
    host = os.getenv('HOOKLIGHT_MAILPIT_HOST','mailpit')
    # This consumer deliberately has no public tracking / arbitrary SMTP boundary.
    if urlsplit(url).hostname not in {'localhost','127.0.0.1','hooklight-ai'} or host not in {'mailpit','localhost','127.0.0.1'}:
        raise OperatorRepositoryError('La configuración B10 debe permanecer en transporte y tracking LOCAL.', status_code=409)
    return {'mode':'local_safe','transport':'mailpit','tracking_url':url,
        'mailpit_host':host,'mailpit_port':os.getenv('HOOKLIGHT_MAILPIT_PORT','1025')}


def _enabled():
    if os.getenv('HOOKLIGHT_MANIFEST_EXECUTION_ENABLED','true').lower() not in {'true','1','yes'}:
        raise OperatorRepositoryError('La admisión de ejecución B10 está cerrada.', status_code=409)


def _lock(cursor, principal, cid):
    # Same order as schedule confirmation: organization slots -> B08 -> campaign -> emails.
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b09:slots:{principal.organization_id}',))
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b08:{principal.organization_id}:{cid}',))
    cursor.execute('SELECT id FROM campaigns WHERE id=%s FOR UPDATE',(cid,))
    if cursor.fetchone() is None:
        raise OperatorRepositoryError('La campaña no existe en esta organización.',status_code=404)


def _validate(cursor, cid, schedule, *, active):
    import psycopg
    try:
        cursor.execute('SELECT hooklight_validate_manifest_execution(%s,%s,%s,%s)',
            (cid,schedule['schedule_id'],schedule['version'],active))
    except psycopg.errors.CheckViolation as exc:
        raise OperatorRepositoryError('La agenda perdió vigencia, consentimiento, aprobación o ventana; no se ejecutará.',status_code=409) from exc
    doc=schedule['document']
    if schedule_hash('schedule',doc)!=schedule['content_hash']:
        raise OperatorRepositoryError('Hash de agenda incompatible.',status_code=409)
    selection=_current(cursor,cid)
    manifest=ExecutionSelection.model_validate(selection['document'])
    if document_hash('execution_selection',manifest)!=selection['content_hash']:
        raise OperatorRepositoryError('Hash de selección incompatible.',status_code=409)
    # Read exact immutable references, never latest revision or current roster for payload.
    for item in manifest.items:
        if configuration()['transport']=='mailgun':
            from .local_test_authorizations import require_authorized_address
            for recipient in item.recipients.recipients:
                require_authorized_address(cursor,recipient.address)
        cursor.execute('SELECT document,content_hash FROM campaign_email_revisions WHERE id=%s',(item.revision.revision_id,))
        stored=cursor.fetchone()
        if stored['document']!=item.revision.model_dump(mode='json') or stored['content_hash']!=document_hash('revision',item.revision):
            raise OperatorRepositoryError('Revisión incompatible.',status_code=409)
        cursor.execute('SELECT document FROM campaign_revision_reviews WHERE id=%s',(item.approval.approval_id,))
        if cursor.fetchone()['document']!=item.approval.model_dump(mode='json'):
            raise OperatorRepositoryError('Aprobación incompatible.',status_code=409)
        cursor.execute('SELECT document,content_hash FROM campaign_email_recipient_sets WHERE id=%s AND version=%s',
            (item.recipients.recipient_set_id,item.recipients.version))
        recipients=cursor.fetchone()
        if recipients['document']!=item.recipients.model_dump(mode='json') or recipients['content_hash']!=document_hash('recipient_set',item.recipients):
            raise OperatorRepositoryError('Conjunto incompatible.',status_code=409)
        for artifact in item.revision.artifacts:
            cursor.execute('SELECT document,content_hash FROM campaign_email_artifacts WHERE id=%s',(artifact.artifact_id,))
            stored=cursor.fetchone()
            if stored['document']!=artifact.model_dump(mode='json') or stored['content_hash']!=document_hash('artifact',artifact):
                raise OperatorRepositoryError('Artefacto incompatible.',status_code=409)
            validate_campaign_sender(artifact.content.sender_email)
    cursor.execute('SELECT document FROM campaign_schedule_intentions WHERE schedule_id=%s AND schedule_version=%s ORDER BY position',
        (schedule['schedule_id'],schedule['version']))
    if [r['document'] for r in cursor.fetchall()]!=doc['items']:
        raise OperatorRepositoryError('Agenda incompleta.',status_code=409)
    return manifest


def _preview(cursor, principal, cid):
    _campaign(cursor,cid,editable=True)
    schedule=_latest(cursor,cid)
    if schedule is None:
        raise OperatorRepositoryError('Confirmá la agenda antes de activar.',status_code=409)
    _validate(cursor,cid,schedule,active=False)
    # Reuse B07 validation while editorial state is still draft, with no provider calls.
    state=_read_selection(cursor,cid,_current(cursor,cid))
    if not state['usable']:
        raise OperatorRepositoryError('La selección ya no es utilizable.',status_code=409)
    config=configuration()
    cursor.execute('SELECT execution_mode FROM campaigns WHERE id=%s',(cid,))
    if cursor.fetchone()['execution_mode']!=config['mode']:
        raise OperatorRepositoryError('La campaña pertenece a otro perfil LOCAL. Creá la prueba con el perfil preparado.',status_code=409)
    evidence={'schedule_hash':schedule['content_hash'],'configuration':config}
    return {'schedule_id':schedule['schedule_id'],'schedule_version':schedule['version'],'schedule_hash':schedule['content_hash'],
        'selection_id':schedule['selection_id'],'selection_hash':schedule['selection_hash'],'expected_version':schedule['version'],
        'preview_hash':schedule_hash('activation_preview',evidence),'configuration':config,'items':state['items'],
        'scheduled_deliveries':len(schedule['document']['items']),'deliveries_created':0,'sent':0,
        'first_email_at':schedule['document']['items'][0]['scheduled_at'],'last_email_at':schedule['document']['items'][-1]['scheduled_at']}


def preview_execution_activation(principal,cid):
    if principal.token_kind!='user' or principal.role not in {'platform_admin','approver'}:
        raise OperatorRepositoryError('Sólo Admin y aprobador pueden activar.',status_code=403)
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid)
        return _preview(cursor,principal,cid)


def activate_manifest_execution(principal,cid,payload):
    if principal.token_kind!='user' or principal.role not in {'platform_admin','approver'}:
        raise OperatorRepositoryError('Sólo Admin y aprobador pueden activar.',status_code=403)
    _enabled()
    command=ActivateRequest(organization_id=principal.organization_id,campaign_id=cid,
        **{k:v for k,v in payload.model_dump().items() if k in ActivateRequest.model_fields})
    digest=schedule_hash('activation_request',{'command':command.model_dump(mode='json'),'request':payload.model_dump(mode='json')})
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid)
        membership=auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin','approver'}:
            raise OperatorRepositoryError('La autoridad de sesión fue revocada.',status_code=401)
        cursor.execute('SELECT * FROM campaign_execution_activations WHERE campaign_id=%s AND idempotency_key=%s',(cid,payload.idempotency_key))
        previous=cursor.fetchone()
        if previous:
            if str(previous['idempotency_key'])!=str(payload.idempotency_key) or str(previous['actor_user_id'])!=principal.user_id or previous['request_hash']!=digest:
                raise OperatorRepositoryError('La activación ya fue registrada; no se puede reemplazar.',status_code=409)
            return {**previous['result'],'replayed':True}
        preview=_preview(cursor,principal,cid)
        if any(str(getattr(payload,k))!=str(preview[k]) for k in ('schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash')):
            raise OperatorRepositoryError('El resumen de activación cambió; revisalo nuevamente.',status_code=409)
        cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(principal.user_id,))
        result={'model':'domain_v1','status':'running','activation_status':'authorized','local_delivery':'idle',
            'schedule_id':preview['schedule_id'],'schedule_version':preview['schedule_version'],'replayed':False}
        cursor.execute('''INSERT INTO campaign_execution_activations(organization_id,campaign_id,schedule_id,schedule_version,
            schedule_hash,configuration,configuration_hash,actor_user_id,idempotency_key,request_hash,result)
            VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id,cid,preview['schedule_id'],preview['schedule_version'],preview['schedule_hash'],json.dumps(preview['configuration']),
             schedule_hash('execution_configuration',preview['configuration']),principal.user_id,payload.idempotency_key,digest,json.dumps(result)))
        cursor.execute('''UPDATE campaigns SET status='running',is_active=true,activation_status='authorized',tracking_status='open',
            activation_approved_by=%s,activation_approved_at=COALESCE(activation_approved_at,NOW()),first_scheduled_email_at=(SELECT min(scheduled_for) FROM campaign_schedule_intentions WHERE campaign_id=%s AND schedule_version=%s),
            last_scheduled_email_at=(SELECT max(scheduled_for) FROM campaign_schedule_intentions WHERE campaign_id=%s AND schedule_version=%s),
            results_close_at=(SELECT COALESCE((s.document->>'results_close_at')::timestamptz,(SELECT max(i.scheduled_for)+INTERVAL '72 hours' FROM campaign_schedule_intentions i WHERE i.schedule_id=s.id AND i.schedule_version=s.version)) FROM campaign_manifest_schedules s WHERE s.campaign_id=%s AND s.version=%s)
            WHERE id=%s''',(principal.user_id,cid,preview['schedule_version'],cid,preview['schedule_version'],cid,preview['schedule_version'],cid))
        _audit(cursor,principal,'activate_manifest_execution','campaign',cid,{'schedule_version':preview['schedule_version']})
        return result


def _unit(row):
    return {'schema_version':'hooklight.execution.v1','organization_id':str(row['organization_id']),
        'campaign_id':row['campaign_id'],'schedule_id':str(row['schedule_id']),'schedule_version':row['schedule_version'],
        'intention_id':str(row['intention_id']),'execution_id':str(row['id']),'delivery_id':str(row['delivery_id']),
        'payload_hash':row['payload_hash']}


def claim_manifest_execution(principal,cid):
    _enabled()
    config=configuration()
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,cid)
        cursor.execute('SELECT * FROM campaign_execution_activations WHERE campaign_id=%s ORDER BY schedule_version DESC LIMIT 1',(cid,))
        activation=cursor.fetchone()
        if not activation:
            raise OperatorRepositoryError('No hay activación explícita B10.',status_code=409)
        if activation['configuration']!=config:
            raise OperatorRepositoryError('Cambió la configuración autorizada.',status_code=409)
        schedule=_latest(cursor,cid)
        manifest=_validate(cursor,cid,schedule,active=True)
        cursor.execute("SELECT * FROM campaign_execution_units WHERE campaign_id=%s AND state='claimed' ORDER BY created_at LIMIT 1",(cid,))
        existing=cursor.fetchone()
        if existing:
            return {'delivery':'claimed','unit':_unit(existing),'replayed':True}
        cursor.execute('''SELECT i.* FROM campaign_schedule_intentions i WHERE i.campaign_id=%s AND i.schedule_version=%s
            AND i.scheduled_for<=hooklight_execution_now() AND NOT EXISTS(SELECT 1 FROM campaign_execution_units u
              WHERE u.schedule_id=i.schedule_id AND u.schedule_version=i.schedule_version AND u.intention_id=i.intention_id)
            AND NOT EXISTS(SELECT 1 FROM campaign_schedule_intentions earlier WHERE earlier.schedule_id=i.schedule_id
              AND earlier.schedule_version=i.schedule_version AND earlier.participant_id=i.participant_id AND earlier.sequence_number<i.sequence_number
              AND NOT EXISTS(SELECT 1 FROM campaign_execution_units u WHERE u.schedule_id=earlier.schedule_id
                AND u.schedule_version=earlier.schedule_version AND u.intention_id=earlier.intention_id AND u.state='sent'))
            ORDER BY i.scheduled_for,i.position LIMIT 1''',(cid,schedule['version']))
        intention=cursor.fetchone()
        if intention is None:
            return {'delivery':'idle'}
        execution_id=uuid5(UUID(schedule['schedule_id']),f"{schedule['version']}:{intention['intention_id']}")
        delivery_id=uuid5(execution_id,'delivery')
        artifact=next(a for item in manifest.items for a in item.revision.artifacts if str(a.artifact_id)==str(intention['artifact_id']))
        content=artifact.content.model_dump(mode='json')
        current_url=urlsplit(config['tracking_url'])
        if content['public_origin']!=f'{current_url.scheme}://{current_url.netloc}':
            raise OperatorRepositoryError('Cambió el origen del contenido aprobado.',status_code=409)
        payload={**intention['document'],'schema_version':'hooklight.execution.payload.v1','organization_id':principal.organization_id,
            'campaign_id':cid,'schedule_id':schedule['schedule_id'],'schedule_version':schedule['version'],
            'execution_id':str(execution_id),'delivery_id':str(delivery_id),'recipient':artifact.recipient.model_dump(mode='json'),
            'content':content,'rendered_html':render_local_delivery_html(content['html_body'],delivery_id),'configuration':config}
        digest=schedule_hash('execution_payload',payload)
        cursor.execute('''INSERT INTO campaign_execution_units(id,organization_id,campaign_id,schedule_id,schedule_version,intention_id,
            delivery_id,payload,payload_hash,state) VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,'claimed') RETURNING *''',
            (execution_id,principal.organization_id,cid,schedule['schedule_id'],schedule['version'],intention['intention_id'],delivery_id,json.dumps(payload),digest))
        unit=cursor.fetchone()
        cursor.execute('''INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,
            scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,claimed_at,claim_owner,execution_unit_id,transport)
            SELECT %s,organization_id,campaign_id,participant_id,draft_id,sequence_number,scheduled_for,
              (scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::date,
              (scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::time,
              extract(hour FROM scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::int*60+
              extract(minute FROM scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::int,
              'claimed',NOW(),'hooklight-b10',%s,%s
            FROM campaign_schedule_intentions WHERE schedule_id=%s AND schedule_version=%s AND intention_id=%s''',
            (delivery_id,execution_id,config['transport'],schedule['schedule_id'],schedule['version'],intention['intention_id']))
        return {'delivery':'claimed','unit':_unit(unit)}


def _load_unit(cursor, principal, reference):
    if str(reference.organization_id)!=principal.organization_id:
        raise OperatorRepositoryError('Unidad fuera de la organización.',status_code=404)
    cursor.execute('SELECT * FROM campaign_execution_units WHERE id=%s AND campaign_id=%s FOR UPDATE',
        (reference.execution_id,reference.campaign_id))
    row=cursor.fetchone()
    if row is None or _unit(row)!=ExecutionDispatchInput.model_validate(reference.model_dump(include=set(ExecutionDispatchInput.model_fields))).model_dump(mode='json'):
        raise OperatorRepositoryError('Identidad o hash de unidad incompatible.',status_code=409)
    return row


def complete_manifest_execution(principal,reference):
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,reference.campaign_id)
        row=_load_unit(cursor,principal,reference)
        if row['completion'] is not None:
            if row['state']!=reference.outcome:
                raise OperatorRepositoryError('La unidad ya tiene otro resultado terminal.',status_code=409)
            if getattr(reference,'provider_message_id',None) and row['completion'].get('provider_message_id')!=reference.provider_message_id:
                raise OperatorRepositoryError('El identificador del proveedor no coincide con el resultado conservado.',status_code=409)
            return {**row['completion'],'replayed':True}
        if row['state']!='dispatching':
            raise OperatorRepositoryError('La unidad no inició transporte.',status_code=409)
        result={'delivery':reference.outcome,'delivery_id':str(reference.delivery_id),'transport':row['payload']['configuration']['transport'],'replayed':False}
        if getattr(reference,'provider_message_id',None):result['provider_message_id']=reference.provider_message_id
        cursor.execute('UPDATE campaign_execution_units SET state=%s,completion=%s::jsonb,updated_at=NOW() WHERE id=%s',
            (reference.outcome,json.dumps(result),reference.execution_id))
        if reference.outcome=='sent':
            cursor.execute("UPDATE campaign_deliveries SET status='sent',sent_at=NOW(),provider_message_id=%s,updated_at=NOW() WHERE id=%s AND status='claimed'",(getattr(reference,'provider_message_id',None),reference.delivery_id))
            cursor.execute("INSERT INTO events(delivery_id,user_id,campaign_id,event_type,event_time,ip,user_agent,country) VALUES(%s,%s,%s,'sent',NOW(),'','hooklight-b10','') ON CONFLICT DO NOTHING",
                (reference.delivery_id,row['payload']['participant_id'],reference.campaign_id))
        elif reference.outcome=='failed':
            cursor.execute("UPDATE campaign_deliveries SET status='failed',failure_reason='B10 transport failure',updated_at=NOW() WHERE id=%s AND status='claimed'",(reference.delivery_id,))
        audit_simulation_delivery(cursor, principal.organization_id, reference.campaign_id, reference.delivery_id,
                                  transport=result['transport'], outcome=reference.outcome)
        return result


def dispatch_manifest_execution(principal,reference):
    _enabled()
    config=configuration()
    if config['transport']!='mailpit':
        raise OperatorRepositoryError('El envío real requiere confirmación humana desde Programación.',status_code=409)
    with _organization_cursor(principal) as cursor:
        _lock(cursor,principal,reference.campaign_id)
        row=_load_unit(cursor,principal,reference)
        if row['state']!='claimed':
            return {**row['completion'],'replayed':True} if row['completion'] else {'delivery':'uncertain','delivery_id':str(reference.delivery_id),'replayed':True}
        payload=row['payload']
        if payload['configuration']!=config or schedule_hash('execution_payload',payload)!=row['payload_hash']:
            raise OperatorRepositoryError('Cambió configuración o payload.',status_code=409)
        validate_campaign_sender(payload['content']['sender_email'])
        schedule=_latest(cursor,reference.campaign_id)
        _validate(cursor,reference.campaign_id,schedule,active=True)
        if render_local_delivery_html(payload['content']['html_body'],reference.delivery_id)!=payload['rendered_html']:
            raise OperatorRepositoryError('Cambió el tracking autorizado.',status_code=409)
        cursor.execute("UPDATE campaign_execution_units SET state='dispatching',updated_at=NOW() WHERE id=%s",(reference.execution_id,))
    # Admission above commits BEFORE SMTP. No retry can enter transport again.
    from .email_transport import capture_email_in_mailpit
    from .models import LocalEmailCaptureRequest
    content=payload['content']
    message=LocalEmailCaptureRequest(delivery_id=reference.delivery_id,to_email=payload['recipient']['address'],
        subject=content['subject'],html_body=payload['rendered_html'],from_name=content['sender_name'],from_email=content['sender_email'])
    try:
        capture_email_in_mailpit(message,os.getenv('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN',''),simulation=True)
    except Exception:
        outcome='uncertain'  # SMTP exceptions may follow acceptance; never auto resend.
    else:
        outcome='sent'
    return complete_manifest_execution(principal,ExecutionCompletionInput(**reference.model_dump(),outcome=outcome))


def load_manifest_execution(principal,cid):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor,cid)
        cursor.execute('SELECT schedule_id::text,schedule_version,created_at FROM campaign_execution_activations WHERE campaign_id=%s ORDER BY schedule_version DESC LIMIT 1',(cid,))
        activation=cursor.fetchone()
        cursor.execute('SELECT id::text,delivery_id::text,intention_id::text,state,created_at,updated_at FROM campaign_execution_units WHERE campaign_id=%s ORDER BY created_at',(cid,))
        items=cursor.fetchall()
        cursor.execute('SELECT execution_mode FROM campaigns WHERE id=%s',(cid,))
        mode=cursor.fetchone()['execution_mode']
        return {'activation':activation,'items':items,'transport':'mailgun' if mode=='local_live_test' else 'mailpit'}


def technical_principal(organization_id):
    """Scope supplied only by a verified internal capability or trusted DB inventory."""
    return auth.AuthPrincipal('00000000-0000-0000-0000-000000000000','worker@example.com',str(organization_id),'LOCAL worker','approver',False)
