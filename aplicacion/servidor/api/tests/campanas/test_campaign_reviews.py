from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_reviews import RevisionReviewInput, review_revision
from app.main import app
from app.operator_repository import OperatorRepositoryError

ORG,USER,EMAIL,REVISION = map(str,(uuid4(),uuid4(),uuid4(),uuid4()))
ROOT = '/v1/operator/campaigns/a/emails/'+EMAIL
PATH = ROOT+'/revisions/'+REVISION
client = TestClient(app)


def headers(role='approver'):
    return {'Authorization':'Bearer '+issue_access_token(Membership(USER,'qa@example.com',ORG,'A',role,False))}


def body(**changes):
    return {'idempotency_key':str(uuid4()),'expected_version':1,'revision_hash':'a'*64,'decision':'approved',**changes}


@pytest.mark.parametrize('changes',[{'expected_version':True},{'expected_version':0},{'revision_hash':'bad'},
    {'decision':'sent'},{'revision_id':REVISION},{'organization_id':ORG},{'role':'approver'},
    {'selected':True},{'send':True},{'notes':'\x00'},{'notes':'a'*2001}])
def test_untrusted_contract(changes):
    with pytest.raises(ValidationError):
        RevisionReviewInput(**body(**changes))


@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_routes_authority(monkeypatch,role):
    monkeypatch.setattr('app.main.review_revision',lambda *a:{})
    monkeypatch.setattr('app.main.preview_revision_review',lambda *a:{})
    monkeypatch.setattr('app.main.load_effective_content',lambda *a:{})
    monkeypatch.setattr('app.main.list_revision_reviews',lambda *a,**kw:{})
    assert client.post(PATH+'/review',json=body(),headers=headers(role)).status_code == (200 if role in {'platform_admin','approver'} else 403)
    for path in (PATH+'/preview',ROOT+'/reviews',ROOT+'/effective-content'):
        assert client.get(path,headers=headers(role)).status_code == (200 if role in {'platform_admin','campaign_manager','approver'} else 403)


def test_revoked_session_and_missing_auth(monkeypatch):
    assert client.get(ROOT+'/reviews').status_code==401
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda _:None)
    assert client.post(PATH+'/review',json=body(),headers=headers()).status_code==401


def test_reject_and_correction_are_explicit():
    assert RevisionReviewInput(**body(decision='rejected')).decision=='rejected'
    assert RevisionReviewInput(**body(decision='correction_requested')).decision=='correction_requested'


def test_logical_rollback_before_database(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_REVISION_REVIEW_WRITES_ENABLED','false')
    actor = AuthPrincipal(USER,'qa@example.com',ORG,'A','approver',False)
    with pytest.raises(OperatorRepositoryError) as exc:
        review_revision(actor,'a',EMAIL,REVISION,RevisionReviewInput(**body()))
    assert exc.value.status_code==404


def test_manage_role_cannot_use_repository_directly():
    actor = AuthPrincipal(USER,'qa@example.com',ORG,'A','campaign_manager',False)
    with pytest.raises(OperatorRepositoryError) as exc:
        review_revision(actor,'a',EMAIL,REVISION,RevisionReviewInput(**body()))
    assert exc.value.status_code==403
