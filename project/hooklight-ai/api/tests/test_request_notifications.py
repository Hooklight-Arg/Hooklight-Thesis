from uuid import uuid4
from dataclasses import replace
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.auth import AuthPrincipal,issue_access_token
from app.auth_repository import Membership
from app.institutional_requests import RequestResolutionInput
from app.administrative_notifications import enabled,prepare,NotificationReference
from app.operator_repository import OperatorRepositoryError


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_notifications_and_read_receipts_are_admin_only(role):
    client=TestClient(app)
    token=issue_access_token(Membership(str(uuid4()),'qa@example.com',str(uuid4()),'QA',role,False))
    headers={'Authorization':'Bearer '+token}
    assert client.get('/v1/operator/notifications',headers=headers).status_code==403
    assert client.post('/v1/operator/notifications/'+str(uuid4())+'/read',headers=headers).status_code==403


def test_news_require_login_and_cannot_accept_arbitrary_recipient_content():
    client=TestClient(app)
    assert client.get('/v1/operator/notifications').status_code==401
    reference={'notification_email_id':str(uuid4())}
    assert client.post('/internal/n8n/admin-notifications/prepare',json=reference).status_code==403
    assert client.post('/internal/n8n/admin-notifications/prepare',json={**reference,'to_email':'forged@attacker.com'}).status_code==422


def test_implementation_switch_closes_admin_email_before_database_or_transport(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED','false')
    monkeypatch.setattr('app.administrative_notifications.connection',lambda:pytest.fail('Must not touch DB during disabled preparation'))
    from app.administrative_notifications import dispatch_new_request_notifications
    dispatch_new_request_notifications(uuid4())
    assert not enabled()
    with pytest.raises(Exception) as exc:prepare(uuid4())
    assert exc.value.status_code==409


def test_human_organization_confirmation_has_no_test_terminology():
    payload=RequestResolutionInput(expected_version=2,idempotency_key=uuid4(),confirmation='CREAR ORGANIZACIÓN')
    assert payload.organization_id is None
