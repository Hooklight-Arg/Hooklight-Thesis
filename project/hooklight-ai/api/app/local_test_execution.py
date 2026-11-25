"""Human-only B10 real execution, durable run keys and one-shot payload release."""
import json
from typing import Literal
from uuid import UUID

from pydantic import Field
from .domain_contracts import Contract
from .operator_repository import OperatorRepositoryError, _organization_cursor, _audit
from . import auth
from .campaign_execution import (configuration, _lock, _latest, _validate, _load_unit,
    claim_manifest_execution, load_manifest_execution, ExecutionDispatchInput,
    ExecutionCompletionInput, complete_manifest_execution)
from .campaign_manifest_schedule import schedule_hash
from .email_transport import validate_campaign_sender
from .local_test_authorizations import require_authorized_address
from .local_tracking import render_local_delivery_html


class LiveExecutionRunInput(Contract):
    schedule_id: UUID
    schedule_version: int = Field(ge=2,strict=True)
    schedule_hash: str = Field(pattern='^[a-f0-9]{64}$')
    idempotency_key: UUID
    confirmation: Literal['ENVIAR CORREOS REALES AUTORIZADOS']
    max_units: int = Field(default=1,ge=1,le=20,strict=True)


class LiveExecutionCompletionInput(ExecutionCompletionInput):
    provider_message_id: str | None = Field(default=None,max_length=500)


def run_authorized_live_execution(principal,cid,payload):
    if principal.token_kind!='user' or principal.role!='platform_admin':
        raise OperatorRepositoryError('El envío real exige un platform_admin humano.',status_code=403)
    config=configuration()
    if config['transport']!='mailgun':
        raise OperatorRepositoryError('El perfil actual captura en Mailpit. El envío real está cerrado.',status_code=409)
    from .live_test import verify_public_tracking_origin
    # Read-only tunnel challenge; this function is never used by the registry or tests.
    verify_public_tracking_origin()
    digest=schedule_hash('local_live_run',payload.model_dump(mode='json'))
    with _organization_cursor(principal) as cur:
        _lock(cur,principal,cid)
        cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)",(principal.user_id,))
        membership=auth.resolve_session_membership(principal)
        if membership is None or membership.role!='platform_admin':
            raise OperatorRepositoryError('Sesión revocada.',status_code=401)
        cur.execute('SELECT * FROM local_test_execution_runs WHERE id=%s',(payload.idempotency_key,))
        previous=cur.fetchone()
        if previous:
            if previous['request_hash']!=digest or str(previous['actor_user_id'])!=principal.user_id or previous['campaign_id']!=cid:
                raise OperatorRepositoryError('El intento ya fue usado con otros datos.',status_code=409)
            return {'replayed':True,'results':previous['results'],'state':previous['state'],'transport':'mailgun'}
        cur.execute("SELECT 1 FROM local_test_execution_runs WHERE campaign_id=%s AND state='running' UNION ALL SELECT 1 FROM campaign_execution_units WHERE campaign_id=%s AND state IN ('dispatching','uncertain') LIMIT 1",(cid,cid))
        if cur.fetchone():
            raise OperatorRepositoryError('Hay un envío en curso o incierto. Revisá la evidencia antes de otra ejecución.',status_code=409)
        schedule=_latest(cur,cid)
        if not schedule or (schedule['schedule_id'],schedule['version'],schedule['content_hash'])!=(str(payload.schedule_id),payload.schedule_version,payload.schedule_hash):
            raise OperatorRepositoryError('Cambió la agenda autorizada.',status_code=409)
        _validate(cur,cid,schedule,active=True)
        cur.execute('INSERT INTO local_test_execution_runs(id,organization_id,campaign_id,actor_user_id,request_hash) VALUES(%s,%s,%s,%s,%s)',
            (payload.idempotency_key,principal.organization_id,cid,principal.user_id,digest))
        _audit(cur,principal,'local_real_execution_requested','campaign',cid,{'run_id':str(payload.idempotency_key),'max_units':payload.max_units})
    results=[]
    try:
        for _ in range(payload.max_units):
            membership=auth.resolve_session_membership(principal)
            if membership is None or membership.role!='platform_admin':
                raise OperatorRepositoryError('Autoridad revocada.',status_code=401)
            claim=claim_manifest_execution(principal,cid)
            if claim['delivery']!='claimed':break
            reference=ExecutionDispatchInput(**claim['unit'])
            with _organization_cursor(principal) as cur:
                _lock(cur,principal,cid)
                row=_load_unit(cur,principal,reference)
                if row['state']!='claimed':break
                validate_campaign_sender(row['payload']['content']['sender_email'])
                require_authorized_address(cur,row['payload']['recipient']['address'])
                _validate(cur,cid,_latest(cur,cid),active=True)
                cur.execute('INSERT INTO local_test_send_intents(execution_id,organization_id,run_id) VALUES(%s,%s,%s)',
                    (reference.execution_id,principal.organization_id,payload.idempotency_key))
                cur.execute("UPDATE campaign_execution_units SET state='dispatching',updated_at=NOW() WHERE id=%s",(reference.execution_id,))
            # Commit before requesting n8n. Timeouts must never restart this unit.
            from .n8n_orchestrator import _post_json
            from .orchestration_security import execution_resource
            try:
                result=_post_json('hooklight-manifest-live',reference.model_dump(mode='json'),resource=execution_resource(reference))
                if result.get('delivery') not in {'sent','failed','uncertain'}:raise ValueError('Unknown transport result')
            except Exception:
                # A completion might have won the race; preserve it instead of guessing.
                with _organization_cursor(principal) as cur:
                    row=_load_unit(cur,principal,reference)
                    result=row['completion']
                if not result:
                    result=complete_manifest_execution(principal,ExecutionCompletionInput(**reference.model_dump(),outcome='uncertain'))
            results.append(result)
            if result['delivery']!='sent':break
    finally:
        with _organization_cursor(principal) as cur:
            cur.execute("UPDATE local_test_execution_runs SET state=%s,results=%s::jsonb WHERE id=%s",
                ('completed' if results and all(r['delivery']=='sent' for r in results) else 'requires_action',json.dumps(results),payload.idempotency_key))
    return {'transport':'mailgun','results':results,'execution':load_manifest_execution(principal,cid)}


def prepare_live_manifest_payload(principal,reference):
    config=configuration()
    if config['transport']!='mailgun':
        raise OperatorRepositoryError('El transporte real está cerrado.',status_code=409)
    with _organization_cursor(principal) as cur:
        _lock(cur,principal,reference.campaign_id)
        row=_load_unit(cur,principal,reference)
        cur.execute('''SELECT i.*,r.actor_user_id FROM local_test_send_intents i JOIN local_test_execution_runs r ON r.id=i.run_id
            WHERE i.execution_id=%s FOR UPDATE OF i''',(reference.execution_id,))
        intent=cur.fetchone()
        if not intent or intent['prepared_at'] is not None or row['state']!='dispatching':
            raise OperatorRepositoryError('La entrega ya fue admitida o carece de confirmación humana; no se reenvía.',status_code=409)
        cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(str(intent['actor_user_id']),))
        cur.execute("SELECT hooklight_read_authority(NULL,'platform_admin') AS allowed")
        if not cur.fetchone()['allowed']:
            raise OperatorRepositoryError('La autoridad humana fue revocada.',status_code=403)
        _validate(cur,reference.campaign_id,_latest(cur,reference.campaign_id),active=True)
        payload=row['payload']
        if payload['configuration']!=config or schedule_hash('execution_payload',payload)!=row['payload_hash']:
            raise OperatorRepositoryError('Cambió el contenido o configuración.',status_code=409)
        content=payload['content']
        validate_campaign_sender(content['sender_email'])
        if render_local_delivery_html(content['html_body'],reference.delivery_id)!=payload['rendered_html']:
            raise OperatorRepositoryError('Cambió el tracking autorizado.',status_code=409)
        require_authorized_address(cur,payload['recipient']['address'])
        cur.execute('UPDATE local_test_send_intents SET prepared_at=NOW() WHERE execution_id=%s',(reference.execution_id,))
        from .orchestration_security import issue_orchestration,execution_resource
        return {'to_email':payload['recipient']['address'],'subject':content['subject'],'html_body':payload['rendered_html'],
            'sender_name':content['sender_name'],'sender_email':content['sender_email'],'reference':reference.model_dump(mode='json'),
            'completion_capability':issue_orchestration('hooklight-manifest-live-complete',execution_resource(reference))}


def complete_live_manifest(principal,payload):
    if payload.outcome=='sent' and not (payload.provider_message_id or '').strip():
        raise OperatorRepositoryError('Falta el identificador Mailgun; el resultado sigue incierto.',status_code=409)
    with _organization_cursor(principal) as cur:
        _lock(cur,principal,payload.campaign_id)
        row=_load_unit(cur,principal,payload)
        cur.execute('SELECT prepared_at FROM local_test_send_intents WHERE execution_id=%s',(payload.execution_id,))
        intent=cur.fetchone()
        if not intent or intent['prepared_at'] is None:
            raise OperatorRepositoryError('La unidad no admitió transporte real.',status_code=409)
    result=complete_manifest_execution(principal,payload)
    if payload.outcome=='sent':
        from .mailgun_webhooks import reconcile_pending_webhooks
        reconcile_pending_webhooks(payload.delivery_id,payload.provider_message_id)
    return result
