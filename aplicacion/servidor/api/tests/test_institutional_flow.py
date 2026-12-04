"""Validation boundaries; real RLS/transitions are checked separately in PG."""
from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.auth import AuthPrincipal
from app.institutional_requests import _admin,receive_request,RequestResolutionInput
from app.campaign_execution import ExecutionRunInput,run_authorized_mailpit_execution
from app.campaign_revisions import RevisionGenerateInput
from app.operator_repository import OperatorRepositoryError


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_pending_request_requires_human_global_authority(role):
    with pytest.raises(OperatorRepositoryError) as error:
        _admin(AuthPrincipal(str(uuid4()),'fixture@example.org',None,None,role,False))
    assert error.value.status_code==403


def test_technical_admin_cannot_admit_request():
    with pytest.raises(OperatorRepositoryError):
        _admin(AuthPrincipal(str(uuid4()),'fixture@example.org',None,None,'platform_admin',False,'technical'))


@pytest.mark.parametrize('domain',['gmail.com','real-company.com','example.org.attacker.com'])
def test_local_intake_rejects_unauthorized_real_addresses(domain):
    from app.local_test_authorizations import authorize_request_addresses
    class Cursor:
        def execute(self,*args):pass
        def fetchone(self):return {'allowed':False}
    payload=SimpleNamespace(contact_email='person@'+domain,participants=[],shared_mailboxes=[],organization_domains=[],
        accepts_no_real_credentials=True,accepts_educational_use=True,accepts_aggregate_reporting=True,accepts_data_minimization=True)
    with pytest.raises(OperatorRepositoryError) as error:authorize_request_addresses(Cursor(),payload)
    assert error.value.status_code==422


@pytest.mark.parametrize('count',[0,21,1000])
def test_manual_dispatch_is_bounded(count):
    with pytest.raises(ValidationError):ExecutionRunInput(schedule_id=uuid4(),schedule_version=2,schedule_hash='a'*64,confirmation='ENVIAR A MAILPIT',max_units=count)


def test_mailgun_mode_never_enters_manual_mailpit_dispatch(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_MODE','local_live_test');monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailgun')
    actor=AuthPrincipal(str(uuid4()),'fixture@example.org',str(uuid4()),'Fixture','platform_admin',False)
    with pytest.raises(OperatorRepositoryError) as error:
        run_authorized_mailpit_execution(actor,'fixture',ExecutionRunInput(schedule_id=uuid4(),schedule_version=2,schedule_hash='a'*64,confirmation='ENVIAR A MAILPIT'))
    assert error.value.status_code==409


def test_groq_requirement_is_explicit_and_does_not_redefine_parent_contract():
    with pytest.raises(ValidationError):RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,required_provider='invented')
    with pytest.raises(ValidationError):RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,parent_revision_id=uuid4())


def test_unavailable_mailpit_cannot_claim_or_send(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_MODE','local_safe');monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailpit')
    monkeypatch.setenv('HOOKLIGHT_LOCAL_BASE_URL','http://127.0.0.1:8010');monkeypatch.setenv('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN','synthetic-test-token-only')
    def unavailable(*args,**kwargs):raise OSError('Synthetic unavailable sink')
    def forbidden(*args,**kwargs):raise AssertionError('Must not claim after failed preflight')
    monkeypatch.setattr('smtplib.SMTP',unavailable);monkeypatch.setattr('app.campaign_execution.claim_manifest_execution',forbidden)
    actor=AuthPrincipal(str(uuid4()),'fixture@example.org',str(uuid4()),'Fixture','platform_admin',False)
    with pytest.raises(OperatorRepositoryError) as error:
        run_authorized_mailpit_execution(actor,'fixture',ExecutionRunInput(schedule_id=uuid4(),schedule_version=2,schedule_hash='a'*64,confirmation='ENVIAR A MAILPIT'))
    assert error.value.status_code==503
