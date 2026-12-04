"""Production WF11/12/13 keep signed callbacks, OIDC actors and one-use admission."""
from uuid import uuid4
from unittest.mock import Mock

import pytest
from fastapi import HTTPException


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT', 'production')
    monkeypatch.setenv('HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_AUTH_SIGNING_SECRET', 'qa-production-workflow-contract-'+'x'*48)
    monkeypatch.setenv('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_OPERATOR_REDIRECT_URI', 'https://api.hooklight.org/operator/')
    monkeypatch.setattr('app.platform_settings.settings', lambda *a,**kw: ({'email_transport':'mailgun','ai_provider':'none','admin_notifications':True},1))


@pytest.mark.parametrize('action', ['hooklight-local-generate', 'hooklight-admin-notification',
    'hooklight-admin-notification-complete', 'hooklight-authority-notification', 'hooklight-authority-notification-complete'])
def test_workflow_capability_is_bound_to_actor_resource_and_single_use(production, monkeypatch, action):
    from app.orchestration_security import issue_orchestration, require_orchestration
    seen = set()
    def consume(nonce, scope):
        if nonce in seen:return False
        seen.add(nonce);return True
    monkeypatch.setattr('app.orchestration_security.consume_nonce', consume)
    token = issue_orchestration(action, 'exact-resource', 'Bearer oidc-human')
    with pytest.raises(HTTPException) as wrong:
        require_orchestration(token, action, 'other-resource', 'Bearer oidc-human')
    assert wrong.value.status_code == 403
    require_orchestration(token, action, 'exact-resource', 'Bearer oidc-human')
    with pytest.raises(HTTPException) as replay:
        require_orchestration(token, action, 'exact-resource', 'Bearer oidc-human')
    assert replay.value.status_code == 409


def test_notification_profile_uses_production_link_and_not_local_recipient_registry(production, monkeypatch):
    from app import administrative_notifications as admin, authority_notifications as authority
    monkeypatch.setattr('app.campaign_execution.configuration', lambda: {'transport':'mailgun'})
    conn = Mock()
    conn.execute.return_value.fetchone.return_value = {'allowed':True}
    allowed, reason = admin._permitted(conn, {'recipient_user_id':str(uuid4()),'recipient_email':'operator@example.org'})
    assert allowed and reason is None
    assert conn.execute.call_count == 1  # active administrator, no LOCAL test-address registry
    assert authority.permitted_transport(conn, {'authority_email':'authority@example.org'}) is True
    assert admin.enabled() and authority.enabled()
    html = admin.message({'organization_name':'Empresa ficticia','request_id':uuid4(),'recipient_email':'operator@example.org'})['html_body']
    assert 'https://api.hooklight.org/operator/#/requests/' in html and '127.0.0.1' not in html
    authority.require_live_adapter('hooklight-local-orchestrator-v1')
    monkeypatch.setenv('HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED', 'false')
    assert not admin.enabled() and not authority.enabled()


def test_generation_public_route_uses_wf11_and_legacy_callback_stays_closed(production, monkeypatch):
    from app.main import operator_generate_revision, n8n_operator_generate_drafts
    from app.campaign_revisions import RevisionGenerateInput
    from app.auth import AuthPrincipal
    actor=AuthPrincipal(str(uuid4()),'operator@example.org',str(uuid4()),'QA','campaign_manager',True)
    request=RevisionGenerateInput(expected_version=2,idempotency_key=uuid4(),generation_strategy='offline',
        recipient_set_id=uuid4(),recipient_set_version=1,recipient_set_hash='a'*64)
    call=Mock(return_value={'orchestrated_by':'n8n'})
    monkeypatch.setattr('app.main.orchestrate_generation', call)
    result=operator_generate_revision('campaign',uuid4(),request,actor,'Bearer oidc-human')
    assert result == {'orchestrated_by':'n8n'}
    assert call.call_args.kwargs['revision_request']['recipient_set_hash']=='a'*64
    assert call.call_args.args == ('campaign','Bearer oidc-human')
    with pytest.raises(HTTPException) as error:
        n8n_operator_generate_drafts('campaign',principal=actor)
    assert error.value.status_code == 404
