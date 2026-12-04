from dataclasses import replace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import organization_reviews as reviews
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.operator_repository import OperatorRepositoryError

ACTOR=AuthPrincipal(str(uuid4()),'operator@example.test',None,None,'platform_admin',False)


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin'])
def test_review_commands_require_human_admin_before_database(role):
    with pytest.raises(OperatorRepositoryError) as error:
        reviews.administrator(replace(ACTOR,role=role))
    assert error.value.status_code==403


def test_technical_token_cannot_review():
    with pytest.raises(OperatorRepositoryError):reviews.administrator(replace(ACTOR,token_kind='technical'))


@pytest.mark.parametrize('changes',[{'expected_version':0},{'decision':'operational'},{'reason':'breve'},{'archived':True},{'classification':'qa'}])
def test_decision_contract_is_distinct_from_classification(changes):
    with pytest.raises(ValidationError):
        reviews.ReviewDecision(**{'expected_version':1,'decision':'approved','reason':'Motivo válido de revisión.',**changes})


def test_anonymous_requests_do_not_reach_repository(monkeypatch):
    monkeypatch.setattr(reviews,'load_review',lambda *_:pytest.fail('Anonymous read'))
    monkeypatch.setattr(reviews,'decide',lambda *_:pytest.fail('Anonymous decision'))
    path=f'/v1/operator/organizations/{uuid4()}/review';client=TestClient(app)
    assert client.get(path).status_code==401
    assert client.post(path,json={'expected_version':1,'decision':'approved','reason':'Motivo válido de revisión.'}).status_code==401


def test_api_keeps_version_decision_and_reason_and_returns_conflict(monkeypatch):
    seen=[]
    def reject(principal,identity,payload):
        seen.append((principal,identity,payload))
        raise OperatorRepositoryError('La revisión cambió.',status_code=409)
    monkeypatch.setattr(reviews,'decide',reject)
    member=Membership(ACTOR.user_id,ACTOR.email,None,None,ACTOR.role,False)
    headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)}
    identity=uuid4();response=TestClient(app).post(f'/v1/operator/organizations/{identity}/review',headers=headers,json={'expected_version':7,'decision':'correction_requested','reason':'Se requiere corregir las sedes.'})
    assert response.status_code==409
    assert seen[0][0].user_id==ACTOR.user_id and seen[0][1]==identity
    assert seen[0][2].model_dump()=={'expected_version':7,'decision':'correction_requested','reason':'Se requiere corregir las sedes.'}
