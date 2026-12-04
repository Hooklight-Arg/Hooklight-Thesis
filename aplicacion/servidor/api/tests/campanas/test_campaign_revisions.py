from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_revisions import RevisionGenerateInput, RevisionEditInput, append_email_revision, _request_for, _validate_content
from app.campaign_generator import generate_campaign
from app.domain_contracts import Content
from app.main import app
from app.operator_repository import OperatorRepositoryError


ORG, USER, EMAIL = str(uuid4()), str(uuid4()), str(uuid4())
PATH = '/v1/operator/campaigns/a/emails/'+EMAIL+'/revisions'
client = TestClient(app)


def headers(role='campaign_manager'):
    return {'Authorization':'Bearer '+issue_access_token(Membership(USER,'fixture@example.com',ORG,'A',role,False))}


def body(**changes):
    return {'idempotency_key':str(uuid4()),'expected_version':1,**changes}


@pytest.mark.parametrize('changes',[{'expected_version':0},{'expected_version':True},{'parent_revision_id':str(uuid4())},
    {'parent_revision_hash':'a'*64},{'role':'platform_admin'},{'approved':True},{'provider':'groq'},{'organization_id':ORG}])
def test_untrusted_or_incomplete_contract(changes):
    with pytest.raises(ValidationError):
        RevisionGenerateInput(**body(**changes))


def test_edit_requires_parent():
    with pytest.raises(ValidationError):
        RevisionEditInput(**body(replacement_artifacts=[]))


@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_routes_roles(monkeypatch,role):
    monkeypatch.setattr('app.main.append_email_revision',lambda *args,**kw:{'revision_id':'fixture','review':'unreviewed'})
    monkeypatch.setattr('app.main.list_email_revisions',lambda *args,**kw:{'items':[]})
    monkeypatch.setattr('app.main.load_email_revision',lambda *args,**kw:{})
    assert client.post(PATH+'/generate',json=body(),headers=headers(role)).status_code == (201 if role in {'platform_admin','campaign_manager'} else 403)
    internal = role in {'platform_admin','campaign_manager','approver'}
    assert client.get(PATH,headers=headers(role)).status_code == (200 if internal else 403)
    assert client.get(PATH+'/'+str(uuid4()),headers=headers(role)).status_code == (200 if internal else 403)


def test_auth_revocation_and_invalid_pair(monkeypatch):
    assert client.post(PATH+'/generate',json=body()).status_code == 401
    assert client.post(PATH+'/generate',json=body(parent_revision_id=str(uuid4())),headers=headers()).status_code==422
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda _:None)
    assert client.get(PATH,headers=headers()).status_code==401


def test_rollback_before_db(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_EMAIL_REVISION_WRITES_ENABLED','false')
    actor=AuthPrincipal(USER,'fixture@example.com',ORG,'A','campaign_manager',False)
    with pytest.raises(OperatorRepositoryError) as exc:
        append_email_revision(actor,'a',uuid4(),RevisionGenerateInput(**body()))
    assert exc.value.status_code==404


def generation_request():
    row={'participant_id':str(uuid4()),'organization_name':'Institución sintética','organization_industry':'Education',
         'campaign_id':'a','first_name':'Ana','email':'ana@example.com','recipient_type':'individual',
         'authority_first_name':'Autoridad','authority_last_name':'Sintética','authority_role':'Directora',
         'authority_email':'authority@example.com','authorization_confirmed':True,
         'allowed_start_date':'2026-01-01','allowed_end_date':'2027-01-01'}
    return _request_for(row,{'scenario':'Recibo disponible'})


def test_fallback_and_validation(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_MODE','local_safe')
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setattr('app.campaign_generator.get_ai_provider',lambda:None)
    request=generation_request()
    generated=generate_campaign(request)
    content=Content(**generated.model_dump(include={'subject','sender_name','sender_email','html_body','landing_html'}),public_origin='http://127.0.0.1:8010')
    _validate_content(content,request,generated.model_dump(),'Recibo disponible')
    assert generated.generation_mode=='offline_fallback'
    dangerous=Content(**{**content.model_dump(),'subject':'Ingrese su password'})
    with pytest.raises(OperatorRepositoryError) as exc:
        _validate_content(dangerous,request,generated.model_dump(),'Recibo disponible')
    assert exc.value.status_code==422


def test_n8n_optional_revision_envelope(monkeypatch):
    from app.n8n_orchestrator import orchestrate_generation,N8nOrchestrationError
    monkeypatch.setattr('app.n8n_orchestrator._post_json',lambda path,payload,**kw:payload)
    command=body(recipient_set_id=str(uuid4()),recipient_set_version=1,recipient_set_hash='a'*64)
    assert orchestrate_generation('a','fixture',email_id=EMAIL,revision_request=command)=={'campaign_id':'a','email_id':EMAIL,'revision_request':command}
    assert orchestrate_generation('a','fixture')=={'campaign_id':'a'}
    with pytest.raises(N8nOrchestrationError):
        orchestrate_generation('a','fixture',email_id=EMAIL)


@pytest.mark.parametrize('company_name',['Institución sintética','Institución & Educación'])
def test_revision_fallback_respects_stable_scenario(monkeypatch,company_name):
    from app.campaign_generator import generate_revision_content
    monkeypatch.setattr('app.campaign_generator.get_ai_provider',lambda:None)
    request=generation_request()
    request.organization.company_name=company_name
    campaign=generate_revision_content(request)
    assert campaign.subject==campaign.scenario=='Recibo disponible'
    assert 'Recibo disponible' in campaign.html_body
    assert campaign.generation_mode=='offline_fallback'
