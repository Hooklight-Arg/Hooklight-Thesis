import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.campaign_execution import ExecutionActivationInput,ExecutionDispatchInput,configuration
from app.main import app
from app.orchestration_security import issue_orchestration,execution_resource,require_execution_capability
from app.operator_repository import OperatorRepositoryError

client=TestClient(app)
ORG,USER=map(str,(uuid4(),uuid4()))


def reference():
    return ExecutionDispatchInput(schema_version='hooklight.execution.v1',organization_id=ORG,campaign_id='campaign-a',
        schedule_id=uuid4(),schedule_version=2,intention_id=uuid4(),execution_id=uuid4(),delivery_id=uuid4(),payload_hash='a'*64)


def activation():
    return dict(schedule_id=str(uuid4()),schedule_version=2,schedule_hash='a'*64,selection_id=str(uuid4()),selection_hash='b'*64,
        expected_version=2,preview_hash='c'*64,idempotency_key=str(uuid4()),confirmation='ACTIVAR')


def headers(role):
    return {'Authorization':'Bearer '+issue_access_token(Membership(USER,'qa@example.com',ORG,'Synthetic',role,False))}


@pytest.mark.parametrize('role',['platform_admin','approver','campaign_manager','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_activation_roles_b01_and_read_access(monkeypatch,role):
    monkeypatch.setattr('app.main.preview_execution_activation',lambda *a:{})
    monkeypatch.setattr('app.main.activate_manifest_execution',lambda *a:{})
    monkeypatch.setattr('app.main.load_manifest_execution',lambda *a:{})
    allowed=role in {'platform_admin','approver'}
    assert client.post('/v1/operator/campaigns/a/execution/preview',headers=headers(role)).status_code==(200 if allowed else 403)
    assert client.post('/v1/operator/campaigns/a/activate',json=activation(),headers=headers(role)).status_code==(200 if allowed else 403)
    assert client.get('/v1/operator/campaigns/a/execution',headers=headers(role)).status_code==(200 if role in {'platform_admin','approver','campaign_manager'} else 403)


def test_revoked_session_and_no_jwt(monkeypatch):
    assert client.post('/v1/operator/campaigns/a/activate',json=activation()).status_code==401
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda _:None)
    assert client.post('/v1/operator/campaigns/a/activate',json=activation(),headers=headers('approver')).status_code==401


@pytest.mark.parametrize('key,value',[('subject','forged'),('to_email','evil@example.com'),('html_body','<p>forged</p>'),
    ('revision_id',str(uuid4())),('organization_id',ORG),('schedule_version',True),('schedule_version',1),
    ('confirmation','ENVIAR'),('schedule_hash','wrong')])
def test_activation_closed_contract_never_falls_through_legacy(monkeypatch,key,value):
    monkeypatch.setattr('app.main.activate_campaign',lambda *a:pytest.fail('legacy fallback'))
    with pytest.raises(ValidationError):ExecutionActivationInput(**{**activation(),key:value})
    assert client.post('/v1/operator/campaigns/a/activate',json={**activation(),key:value},headers=headers('approver')).status_code==422


def test_capability_retry_uses_durable_execution_not_legacy_nonce(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setattr('app.orchestration_security.consume_nonce',lambda *a:pytest.fail('B10 cannot consume nonce on retry'))
    ref=reference();token=issue_orchestration('hooklight-manifest-execute',execution_resource(ref))
    require_execution_capability(token,ref);require_execution_capability(token,ref)


@pytest.mark.parametrize('key',['organization_id','campaign_id','schedule_id','schedule_version','intention_id','execution_id','delivery_id','payload_hash'])
def test_capability_binds_all_scope_snapshot_and_idempotency_fields(monkeypatch,key):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    ref=reference();token=issue_orchestration('hooklight-manifest-execute',execution_resource(ref))
    value={'campaign_id':'other','schedule_version':3,'payload_hash':'b'*64}.get(key,str(uuid4()))
    wrong=ExecutionDispatchInput(**{**ref.model_dump(),key:value})
    with pytest.raises(HTTPException) as exc:require_execution_capability(token,wrong)
    assert exc.value.status_code==403


def test_internal_endpoint_signed_reference_only_and_repeat_callback(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    ref=reference();data=ref.model_dump(mode='json')
    assert client.post('/internal/n8n/manifest-execute',json=data).status_code==403
    token=issue_orchestration('hooklight-manifest-execute',execution_resource(ref))
    h={'X-Hooklight-Orchestration':token,'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'}
    monkeypatch.setattr('app.main.dispatch_manifest_execution',lambda *a:{'delivery':'sent'})
    for _ in range(2):assert client.post('/internal/n8n/manifest-execute',json=data,headers=h).json()=={'delivery':'sent'}
    assert client.post('/internal/n8n/manifest-execute',json={**data,'recipient':'evil@example.com'},headers=h).status_code==422
    monkeypatch.setattr('app.orchestration_security.time.time',lambda:10**10)
    assert client.post('/internal/n8n/manifest-execute',json=data,headers=h).status_code==403


@pytest.mark.parametrize('changes',[{'HOOKLIGHT_ENVIRONMENT':'production'},{'HOOKLIGHT_EMAIL_TRANSPORT':'disabled'},
    {'HOOKLIGHT_EMAIL_TRANSPORT':'mailgun'},{'HOOKLIGHT_MAILPIT_HOST':'external.example.com'},
    {'HOOKLIGHT_LOCAL_BASE_URL':'https://external.example.com'}])
def test_execution_cannot_cross_local_transport_boundary(monkeypatch,changes):
    for key,value in {'HOOKLIGHT_ENVIRONMENT':'local','HOOKLIGHT_MODE':'local_safe','HOOKLIGHT_EMAIL_TRANSPORT':'mailpit',
        'HOOKLIGHT_MAILPIT_HOST':'mailpit','HOOKLIGHT_PUBLIC_BASE_URL':'http://127.0.0.1:8010',**changes}.items():monkeypatch.setenv(key,value)
    with pytest.raises(OperatorRepositoryError):configuration()


def test_workflow_manifest_branch_contains_no_transport_or_secret():
    path=Path(__file__).resolve().parents[4]/'project/workflows/import-disabled/Workflow 9 - Hooklight LOCAL Safe and Live Orchestrator.json'
    w=json.loads(path.read_text(encoding='utf-8'))
    assert w['active'] is False
    assert w['connections']['Manifest Unit Webhook']['main']==[[{'node':'Execute Exact Manifest Unit in Backend','type':'main','index':0}]]
    n=next(n for n in w['nodes'] if n['name']=='Execute Exact Manifest Unit in Backend')
    assert n['type']=='n8n-nodes-base.httpRequest' and 'credentials' not in n
    assert n['parameters']['url'].endswith('/internal/n8n/manifest-execute')
