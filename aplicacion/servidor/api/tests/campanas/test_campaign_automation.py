"""Pure contracts and role boundaries; PostgreSQL acceptance lives in the isolated validator."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.campaign_automation import enabled,SettingsInput
from app.campaign_batch_reviews import classification,BatchReviewInput
from app.authority_notification_templates import render
from app.main import app


@pytest.mark.parametrize('info,expected',[
    ({},'needs_review'),
    ({'artifacts':{'a':{'generation_mode':'ai_provider','validation_warnings':[]}}},'ready_for_batch_approval'),
    ({'artifacts':{'a':{'generation_mode':'offline_fallback','validation_warnings':['Proveedor IA no configurado. Demo.']}}},'ready_for_batch_approval'),
    ({'artifacts':{'a':{'generation_mode':'validated_fallback','validation_warnings':[]}}},'needs_review'),
    ({'artifacts':{'a':{'generation_mode':'ai_provider','validation_warnings':['Revisar contexto']}}},'needs_review'),
    ({'artifacts':{'a':{'generation_mode':'ai_provider'},'b':{'generation_mode':'validated_fallback'}}},'needs_review'),
])
def test_classification_preserves_exception_policy(info,expected):
    assert classification(info)==expected


def test_automation_requires_explicit_local_candidate_enablement(monkeypatch):
    monkeypatch.delenv('HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED',raising=False)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    assert not enabled()
    monkeypatch.setenv('HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED','true')
    assert enabled()
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','production')
    assert not enabled()


@pytest.mark.parametrize('role',['campaign_manager','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_batch_requires_human_approval_role(monkeypatch,role):
    monkeypatch.setattr('app.campaign_batch_reviews.approve_batch',lambda *args:pytest.fail('No DB write for forbidden role'))
    token=issue_access_token(Membership(str(uuid4()),'qa@example.org',str(uuid4()),'QA',role,False))
    result=TestClient(app).post('/v1/operator/campaigns/qa/batch-review',headers={'Authorization':'Bearer '+token},
        json={'idempotency_key':str(uuid4()),'preview_hash':'a'*64,'confirmation':'APROBAR VALIDADOS'})
    assert result.status_code==403


@pytest.mark.parametrize('role',['approver','analyst','member','partner_admin'])
def test_settings_writes_require_management_role(monkeypatch,role):
    monkeypatch.setattr('app.campaign_automation.settings',lambda *args:pytest.fail('No DB write for forbidden role'))
    token=issue_access_token(Membership(str(uuid4()),'qa@example.org',str(uuid4()),'QA',role,False))
    now=datetime.now(timezone.utc)
    result=TestClient(app).patch('/v1/operator/campaigns/qa/settings',headers={'Authorization':'Bearer '+token},json={
        'name':'Simulación QA','difficulty':'media','start_date':now.isoformat(),'end_date':(now+timedelta(days=4)).isoformat(),
        'campaign_goal':'Prueba','expected_updated_at':now.isoformat()})
    assert result.status_code==403


def test_settings_dont_accept_execution_or_authorization_injection():
    now=datetime.now(timezone.utc)
    fields=dict(name='Simulación QA',difficulty='media',start_date=now,end_date=now+timedelta(days=4),campaign_goal='Prueba',expected_updated_at=now)
    assert SettingsInput(**fields).name=='Simulación QA'
    for extra in ['authorization_id','organization_id','is_active','approval_status']:
        with pytest.raises(ValidationError):SettingsInput(**fields,**{extra:str(uuid4())})
    with pytest.raises(ValidationError):SettingsInput(**{**fields,'start_date':now.replace(tzinfo=None)})


@pytest.mark.parametrize('kind',['started','completed'])
def test_lifecycle_templates_escape_institutional_fields(kind):
    result=render(kind,dict(organizacion='<script>Empresa</script>',responsable='Responsable & equipo',
        fecha_inicio='01/11/2026',fecha_fin='15/11/2026',contacto='hooklightar@gmail.com'))
    assert '<script>' not in result['html_body']
    assert '&lt;script&gt;' in result['html_body']
    assert 'hooklightar@gmail.com' in result['text_body']
    assert '{{' not in result['text_body']


def test_batch_reference_has_no_recipient_or_auto_approval_override():
    with pytest.raises(ValidationError):BatchReviewInput(idempotency_key=uuid4(),preview_hash='a'*64,confirmation='APROBAR VALIDADOS',include_exceptions=True)


@pytest.mark.parametrize('kind',['started','completed'])
def test_new_lifecycle_kinds_use_existing_signed_n8n_boundary(monkeypatch,kind):
    from contextlib import contextmanager
    from app import authority_notifications as notices,campaign_schedule_repository as repository
    now=datetime.now(timezone.utc)
    source=dict(organization_name='Empresa QA',authority_first_name='Ana',authority_last_name='Ejemplo',
        start_date=now,end_date=now+timedelta(days=4))
    identity=uuid4();calls=[]
    @contextmanager
    def fake_connection():yield object()
    monkeypatch.setattr(notices,'enabled',lambda:True)
    monkeypatch.setattr(notices,'eligible_context',lambda source:None)
    monkeypatch.setattr(notices,'context_hash',lambda source:'a'*64)
    monkeypatch.setattr(notices,'is_local_live_test_mode',lambda:True)
    monkeypatch.setattr(notices,'permitted_transport',lambda *args:True)
    monkeypatch.setattr(repository,'sync_authority_notification_jobs',lambda now:None)
    monkeypatch.setattr(repository,'next_authority_notification',lambda now:({'kind':kind,'id':identity},source))
    monkeypatch.setattr(repository,'claim_authority_notification',lambda *args:True)
    monkeypatch.setattr('app.administrative_notifications.connection',fake_connection)
    monkeypatch.setattr('app.n8n_orchestrator._post_json',lambda route,body,**kwargs:calls.append((route,body,kwargs)) or {'state':'sent'})
    assert notices.process_one(now)=='sent'
    assert calls==[('hooklight-authority-notification',{'notification_email_id':str(identity)},{'resource':str(identity)})]


@pytest.mark.parametrize('environment,mode,transport,flag',[
    ('local','local_safe','mailpit','false'),
    ('local','local_live_test','mailgun','true'),
    ('production','local_safe','mailpit','true'),
])
def test_mailpit_n8n_adapter_requires_explicit_local_safe_profile(monkeypatch,environment,mode,transport,flag):
    from app import authority_notifications as notices
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT',environment)
    monkeypatch.setenv('HOOKLIGHT_MODE',mode)
    monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT',transport)
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED',flag)
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED','true')
    monkeypatch.setattr('app.administrative_notifications.connection',lambda:pytest.fail('Closed adapter must not touch DB'))
    response=TestClient(app).post('/internal/n8n/authority-notifications/mailpit',
        json={'notification_email_id':str(uuid4())},headers={'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'})
    assert response.status_code==409


def test_mailpit_n8n_adapter_accepts_no_recipient_or_content_from_caller():
    client=TestClient(app)
    assert client.post('/internal/n8n/authority-notifications/mailpit',json={'notification_email_id':str(uuid4())}).status_code==403
    assert client.post('/internal/n8n/authority-notifications/mailpit',json={'notification_email_id':str(uuid4()),'to_email':'forged@example.org'}).status_code==422
