from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from app.auth import AuthPrincipal,issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.local_test_authorizations import require_local_admin,authorize_request_addresses,is_fictional_address
from app.local_test_execution import LiveExecutionRunInput,run_authorized_live_execution
from app.operator_repository import OperatorRepositoryError
from app.runtime_config import live_test_allowlist


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_only_human_platform_admin_manages_registry(role):
    actor=AuthPrincipal(str(uuid4()),'qa@example.org',None,None,role,False)
    with pytest.raises(OperatorRepositoryError) as exc:require_local_admin(actor)
    assert exc.value.status_code==403


def test_technical_admin_and_production_cannot_manage_registry(monkeypatch):
    actor=AuthPrincipal(str(uuid4()),'qa@example.org',None,None,'platform_admin',False,'technical')
    with pytest.raises(OperatorRepositoryError):require_local_admin(actor)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','production')
    with pytest.raises(OperatorRepositoryError) as exc:require_local_admin(replace(actor,token_kind='user'))
    assert exc.value.status_code==404


@pytest.mark.parametrize('email',['a@gmail.com','b@outlook.com','test@example.org.attacker.com'])
def test_exact_real_permission_needed_for_contact_and_recipients(email):
    cursor=Mock();cursor.fetchone.return_value={'allowed':False}
    payload=SimpleNamespace(contact_email='fake@example.org',participants=[SimpleNamespace(email=email)],shared_mailboxes=[],organization_domains=[])
    with pytest.raises(OperatorRepositoryError):authorize_request_addresses(cursor,payload)
    cursor.fetchone.return_value={'allowed':True}
    authorize_request_addresses(cursor,payload)


def test_fictional_addresses_do_not_require_registry_and_domain_permission_is_not_wildcard():
    cursor=Mock()
    payload=SimpleNamespace(contact_email='a@faro.example.org',participants=[],shared_mailboxes=[],organization_domains=['faro.example.org'])
    authorize_request_addresses(cursor,payload);cursor.execute.assert_not_called()
    payload.organization_domains=['real.com']
    with pytest.raises(OperatorRepositoryError):authorize_request_addresses(cursor,payload)
    assert not is_fictional_address('a@example.org.attacker.com')


def test_environment_allowlist_is_never_a_fallback(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_LIVE_TEST_ALLOWLIST','previous@gmail.com')
    monkeypatch.delenv('HOOKLIGHT_DATABASE_URL',raising=False)
    assert live_test_allowlist()==set()


def test_real_execution_is_closed_in_safe_mode_before_any_external_call(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_MODE','local_safe');monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailpit')
    monkeypatch.setenv('HOOKLIGHT_LOCAL_BASE_URL','http://127.0.0.1:8010')
    monkeypatch.setattr('urllib.request.urlopen',lambda *a,**k:pytest.fail('No external call allowed'))
    actor=AuthPrincipal(str(uuid4()),'qa@example.org',str(uuid4()),'QA','platform_admin',False)
    payload=LiveExecutionRunInput(schedule_id=uuid4(),schedule_version=2,schedule_hash='a'*64,idempotency_key=uuid4(),confirmation='ENVIAR CORREOS REALES AUTORIZADOS')
    with pytest.raises(OperatorRepositoryError):run_authorized_live_execution(actor,'qa',payload)


def test_registry_routes_require_jwt_and_human_role(monkeypatch):
    client=TestClient(app)
    assert client.get('/v1/operator/local/authorized-tests').status_code==401
    for role in ['approver','analyst','campaign_manager','partner_admin']:
        token=issue_access_token(Membership(str(uuid4()),'qa@example.org',str(uuid4()),'QA',role,False))
        assert client.get('/v1/operator/local/authorized-tests',headers={'Authorization':'Bearer '+token}).status_code==403
    token=issue_access_token(Membership(str(uuid4()),'qa@example.org',None,None,'platform_admin',False))
    assert client.get('/v1/operator/local/authorized-tests?limit=0',headers={'Authorization':'Bearer '+token}).status_code==422


def test_live_callback_binds_adapter_credential_before_releasing_payload(monkeypatch):
    from app.campaign_execution import ExecutionDispatchInput
    client=TestClient(app)
    reference=ExecutionDispatchInput(schema_version='hooklight.execution.v1',organization_id=uuid4(),campaign_id='qa',
        schedule_id=uuid4(),schedule_version=2,intention_id=uuid4(),execution_id=uuid4(),delivery_id=uuid4(),payload_hash='a'*64)
    monkeypatch.setenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID','approved-credential')
    monkeypatch.setattr('app.main.require_orchestration',lambda *a:None)
    released=Mock(return_value={'prepared':True});monkeypatch.setattr('app.main.prepare_live_manifest_payload',released)
    headers={'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1','X-Hooklight-Mailgun-Credential-ID':'other-credential'}
    assert client.post('/internal/n8n/manifest-live/prepare',json=reference.model_dump(mode='json'),headers=headers).status_code==409
    released.assert_not_called()
    headers['X-Hooklight-Mailgun-Credential-ID']='approved-credential'
    assert client.post('/internal/n8n/manifest-live/prepare',json=reference.model_dump(mode='json'),headers=headers).status_code==200
    assert released.call_count==1
