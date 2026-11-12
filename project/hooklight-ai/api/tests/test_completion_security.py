from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth, orchestration_security as security
from app.auth_repository import Membership
from app.main import app
from app.campaign_generator import generate_campaign
from app.ai_provider import AIProviderError
from app.final_report import CampaignFinalReportData, _observation_description


def test_internal_capability_is_resource_bearer_bound_and_single_use(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT', 'local')
    consumed = set()
    def consume(nonce, action):
        if nonce in consumed: return False
        consumed.add(nonce)
        return True
    monkeypatch.setattr(security, 'consume_nonce', consume)
    token = security.issue_orchestration('deliver', 'org-a-campaign', 'Bearer session-a')
    for resource, bearer in [('org-b-campaign','Bearer session-a'),('org-a-campaign','Bearer session-b')]:
        with pytest.raises(HTTPException) as error:
            security.require_orchestration(token,'deliver',resource,bearer)
        assert error.value.status_code == 403
    assert not consumed
    security.require_orchestration(token,'deliver','org-a-campaign','Bearer session-a')
    with pytest.raises(HTTPException) as error:
        security.require_orchestration(token,'deliver','org-a-campaign','Bearer session-a')
    assert error.value.status_code == 409


def test_expired_internal_capability_never_reaches_database(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setattr(security.time,'time',lambda:1000)
    token=security.issue_orchestration('tick','')
    monkeypatch.setattr(security.time,'time',lambda:1121)
    monkeypatch.setattr(security,'consume_nonce',lambda *_:pytest.fail('expired token reached DB'))
    with pytest.raises(HTTPException) as error: security.require_orchestration(token,'tick','')
    assert error.value.status_code == 403


def test_revoked_membership_and_changed_role_invalidate_existing_session(monkeypatch):
    member=Membership(str(uuid4()),'qa@example.com',str(uuid4()),'QA','approver',True)
    header='Bearer '+auth.issue_access_token(member,lifetime=300)
    for current in (None, replace(member,role='member')):
        monkeypatch.setattr(auth,'resolve_session_membership',lambda _p:current)
        with pytest.raises(HTTPException) as error: auth.require_authenticated_user(header)
        assert error.value.status_code == 401
    monkeypatch.setattr(auth,'resolve_session_membership',lambda _p:replace(member,analysis_enabled=False))
    assert auth.require_authenticated_user(header).analysis_enabled is False


def test_legacy_generation_is_not_public():
    client=TestClient(app)
    for route in ['/campaigns/generate','/campaigns/generate-from-row','/campaigns/generate-batch','/brands/enrich']:
        assert client.post(route,json={}).status_code == 401


def test_missing_provider_key_uses_identified_fallback(monkeypatch):
    from test_api import campaign_request
    from app.models import CampaignGenerationRequest
    def missing(): raise AIProviderError('missing key')
    monkeypatch.setattr('app.campaign_generator.get_ai_provider',missing)
    result=generate_campaign(CampaignGenerationRequest(**campaign_request()))
    assert result.generation_mode=='offline_fallback'
    assert result.requires_human_approval


def test_partner_link_requires_platform_admin_before_repository(monkeypatch):
    member=Membership(str(uuid4()),'qa@example.com',str(uuid4()),'QA','partner_admin',False)
    monkeypatch.setattr('app.main.link_partner_organization',lambda *_:pytest.fail('unauthorized link'))
    response=TestClient(app).post(f'/v1/partner/organizations/{uuid4()}/link',
        headers={'Authorization':'Bearer '+auth.issue_access_token(member,lifetime=300)},
        json={'organization_id':str(uuid4()),'confirmation':'VINCULAR'})
    assert response.status_code==403


def test_brand_matching_does_not_reject_revisar_but_rejects_visa():
    from test_api import campaign_request
    from app.models import CampaignGenerationRequest
    from app.campaign_validator import validate_campaign
    request=CampaignGenerationRequest(**campaign_request())
    campaign=generate_campaign(request,force_offline=True)
    campaign.subject='Revisar documento operativo'
    assert not any('visa' in w for w in validate_campaign(campaign,request).warnings)
    campaign.subject='Verificar su tarjeta Visa'
    assert any('visa' in w for w in validate_campaign(campaign,request).warnings)


@pytest.mark.parametrize('mode,transport,allowed',[('local_safe','mailpit',True),('local_live_test','mailpit',False),('local_safe','mailgun',False)])
def test_quick_demo_never_bypasses_mode_or_transport(monkeypatch,mode,transport,allowed):
    from datetime import datetime,date
    from app import campaign_scheduler as scheduler
    from app.models import CampaignSchedulePreviewRequest
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return cls(2026,9,23,10,30,tzinfo=tz)
    monkeypatch.setattr(scheduler,'datetime',Clock)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setenv('HOOKLIGHT_MODE',mode)
    monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT',transport)
    request=CampaignSchedulePreviewRequest(campaign_id='qa',participants=[{'participant_id':'qa','email':'qa@example.com'}],allowed_start_date=date(2026,9,23),allowed_end_date=date(2026,9,23),emails_per_participant=1,local_quick_demo=True)
    result=scheduler.build_campaign_schedule_preview(request)
    assert result.schedulable is allowed
    assert len(result.deliveries)==int(allowed)
    if allowed:assert result.deliveries[0].scheduled_at.minute==32
