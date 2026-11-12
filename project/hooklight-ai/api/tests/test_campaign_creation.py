from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_creation import CampaignCreateInput, create_context_campaign, list_context_campaigns
from app.main import app

client = TestClient(app)
ORG = str(uuid4())
USER = str(uuid4())


@pytest.mark.parametrize('facts,expected', [
    ({'total':0,'confirmed':0,'expired':0,'unreviewed':0,'latest_end':None},'missing'),
    ({'total':2,'confirmed':2,'expired':2,'unreviewed':0,'latest_end':'2026-10-15T02:00:00Z'},'expired'),
    ({'total':2,'confirmed':1,'expired':1,'unreviewed':1,'latest_end':'2026-11-01T02:00:00Z'},'review_required'),
    ({'total':1,'confirmed':0,'expired':0,'unreviewed':0,'latest_end':None},'unavailable'),
])
def test_empty_options_explain_real_blocker_in_read_only_organization_scope(monkeypatch,facts,expected):
    from contextlib import contextmanager
    from app import campaign_creation as creation
    principal=AuthPrincipal(USER,'fixture@example.com',ORG,'Organización de muestra','campaign_manager',False)
    class Cursor:
        calls=[]
        def execute(self,statement,params):self.calls.append((statement,params))
        def fetchone(self):return {'id':ORG,'name':'Organización de muestra'} if len(self.calls)==1 else facts
        def fetchall(self):return []
    cur=Cursor()
    @contextmanager
    def read(actor,*,read_only=False):
        assert actor==principal and read_only
        yield cur
    monkeypatch.setattr(creation,'_organization_cursor',read)
    result=creation.campaign_creation_options(principal,ORG)
    assert result['authorizations']==[] and result['authorization_availability']['code']==expected
    assert all(params==(ORG,) for _,params in cur.calls)
    assert result['authorization_availability']['latest_end']==(facts['latest_end'] if expected=='expired' else None)
    assert result['authorization_availability']['renewal_available']==bool(facts['confirmed'])


def body(**changes):
    return {"name": "Concientización Octubre 2026", "authorization_id": str(uuid4()),
            "idempotency_key": str(uuid4()), **changes}


def headers(role="campaign_manager"):
    member = Membership(USER, "fixture@example.com", ORG, "AXION energy", role, False)
    return {"Authorization": "Bearer " + issue_access_token(member)}


@pytest.mark.parametrize("name", ["", "  ", "\t", "\u200b", "Campaña\nOculta", "x" * 241, 7, None])
def test_invalid_names(name):
    with pytest.raises(ValidationError):
        CampaignCreateInput(**body(name=name))


@pytest.mark.parametrize("name", ["Campaña A", "Ética y seguridad", "A", "2026", "QA elegida por el usuario"])
def test_human_names_are_not_fabricated(name):
    assert CampaignCreateInput(**body(name="  " + name + "  ")).name == name


@pytest.mark.parametrize("extra", ["organization_id", "campaign_id", "role", "is_active", "execution_mode", "expected_version"])
def test_server_owned_fields_rejected(extra):
    with pytest.raises(ValidationError):
        CampaignCreateInput(**body(**{extra: "injected"}))


@pytest.mark.parametrize("role", ["platform_admin", "campaign_manager", "approver", "analyst", "member",
                                   "partner_admin", "partner_manager", "partner_analyst"])
def test_create_permission_and_read_only_options(monkeypatch, role):
    calls = []
    monkeypatch.setattr("app.main.create_context_campaign", lambda *args: calls.append(args) or {"campaign": {}, "replayed": False})
    monkeypatch.setattr("app.main.campaign_creation_options", lambda *args: {"authorizations": []})
    allowed = role in {"platform_admin", "campaign_manager"}
    endpoint = f"/v1/operator/organizations/{ORG}"
    assert client.post(endpoint + "/campaigns", json=body(), headers=headers(role)).status_code == (201 if allowed else 403)
    assert client.get(endpoint + "/campaign-options", headers=headers(role)).status_code == (200 if allowed else 403)
    assert len(calls) == int(allowed)


def test_auth_revocation_validation_and_rate_limit(monkeypatch):
    endpoint = f"/v1/operator/organizations/{ORG}/campaigns"
    assert client.post(endpoint, json=body()).status_code == 401
    assert client.post(endpoint, json=body(name="  "), headers=headers()).status_code == 422
    monkeypatch.setattr("app.auth.resolve_session_membership", lambda _: None)
    assert client.post(endpoint, json=body(), headers=headers()).status_code == 401
    monkeypatch.setattr("app.auth.resolve_session_membership", lambda actor: actor)
    monkeypatch.setattr("app.main.create_context_campaign", lambda *args: {})
    from app.rate_limit import _REQUESTS
    _REQUESTS.clear()
    for _ in range(20):
        assert client.post(endpoint, json=body(), headers=headers()).status_code == 201
    assert client.post(endpoint, json=body(), headers=headers()).status_code == 429


def test_repository_rejects_role_and_target_before_database():
    from app.operator_repository import OperatorRepositoryError
    actor = AuthPrincipal(USER, "fixture@example.com", ORG, "AXION energy", "campaign_manager", False)
    for principal, target in [(actor, uuid4()), (replace(actor, role="approver"), ORG)]:
        with pytest.raises(OperatorRepositoryError) as error:
            create_context_campaign(principal, target, CampaignCreateInput(**body()))
        assert error.value.status_code == 403
    with pytest.raises(OperatorRepositoryError) as error:
        list_context_campaigns(actor, uuid4())
    assert error.value.status_code == 403


def test_error_contract_and_pagination(monkeypatch):
    from app.operator_repository import OperatorRepositoryError
    def absent(*args):
        raise OperatorRepositoryError("La organización ya no está disponible.", status_code=404)
    monkeypatch.setattr("app.main.create_context_campaign", absent)
    endpoint = f"/v1/operator/organizations/{ORG}/campaigns"
    response = client.post(endpoint, json=body(), headers=headers())
    assert response.status_code == 404 and "organización" in response.json()["detail"]
    assert client.get(endpoint + "?limit=101", headers=headers()).status_code == 422


def test_public_intake_cannot_inject_existing_organization():
    # B03 deliberately adds no public path into an existing tenant.
    from app.models import IntakeSubmissionRequest
    assert "organization_id" not in IntakeSubmissionRequest.model_fields
