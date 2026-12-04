"""Production operator access without enabling LOCAL tools or changing authority."""
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth, runtime_config
from app.auth_repository import Membership
from app.main import app
from app.models import LocalLoginRequest

client = TestClient(app)
MEMBER = Membership('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa', 'operator@example.org',
                    None, None, 'platform_admin', False)


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT', 'production')
    monkeypatch.setenv('HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_ACCESS_TOKEN_SECONDS', '300')
    monkeypatch.setattr('app.login_lockout.ensure_unlocked', lambda *_: None)
    monkeypatch.setattr('app.login_lockout.register_failure', lambda *_: None)
    monkeypatch.setattr('app.login_lockout.register_success', lambda *_: None)


def credentials(**extra):
    return dict(email=MEMBER.email, password='SyntheticPassword123!', context='auto', **extra)


def test_opt_in_keeps_local_login_and_technical_access_disabled(production, monkeypatch):
    assert runtime_config.operator_password_login_enabled()
    assert not runtime_config.local_login_enabled()
    assert not runtime_config.technical_token_enabled()
    monkeypatch.delenv('HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED')
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: pytest.fail('disabled login read the database'))
    assert client.post('/v1/auth/operator-login', json=credentials()).status_code == 404
    assert not client.get('/v1/auth/capabilities').json()['operator_password_login_enabled']
    monkeypatch.setenv('HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED', 'true')
    assert client.get('/v1/auth/capabilities').json()['operator_password_login_enabled']
    assert client.post('/v1/auth/local-login', json=credentials()).status_code == 404


def test_operator_login_names_the_configured_provider(production, monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_OIDC_ISSUER','https://accounts.google.com')
    assert client.get('/v1/auth/capabilities').json()['operator_identity_provider']=='google'


@pytest.mark.parametrize('role', ['platform_admin', 'campaign_manager', 'approver', 'analyst'])
def test_success_uses_short_session_and_revokes_after_password_change(production, monkeypatch, role):
    member = MEMBER if role == 'platform_admin' else replace(MEMBER, role=role,
        organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb', organization_name='QA')
    def lookup(**kwargs):
        assert kwargs['context'] == 'auto'
        kwargs['report']['credentials_ok'] = True
        return member
    monkeypatch.setattr(auth, 'find_local_membership', lookup)
    monkeypatch.setattr(auth, '_credential_stamp', lambda _: '2026-12-01T00:00:00+00:00')
    with patch.object(auth.time, 'time', return_value=1800000000):
        response = client.post('/v1/auth/operator-login', json=credentials())
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'no-store'
        result = response.json()
        assert result['expires_in'] == 300
        assert auth.verify_access_token(result['access_token']).role == role
        monkeypatch.setattr(auth, '_credential_stamp', lambda _: '2026-12-02T00:00:00+00:00')
        with pytest.raises(HTTPException) as error:
            auth.verify_access_token(result['access_token'])
        assert error.value.status_code == 401


@pytest.mark.parametrize('role', ['member', 'partner_admin', 'partner_manager', 'partner_analyst'])
def test_customer_and_partner_accounts_cannot_enter_operator(production, monkeypatch, role):
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: replace(MEMBER, role=role))
    assert client.post('/v1/auth/operator-login', json=credentials()).status_code == 403


def test_invalid_password_counts_failure_and_lockout_stops_lookup(production, monkeypatch):
    failures = []
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: None)
    monkeypatch.setattr('app.login_lockout.register_failure', lambda *args: failures.append(args))
    assert client.post('/v1/auth/operator-login', json=credentials()).status_code == 401
    assert failures == [('panel', MEMBER.email)]
    def locked(*_):
        raise HTTPException(429, 'Esperá antes de volver a intentar.')
    monkeypatch.setattr('app.login_lockout.ensure_unlocked', locked)
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: pytest.fail('locked account read the database'))
    assert client.post('/v1/auth/operator-login', json=credentials()).status_code == 429


def test_validation_does_not_echo_password_and_ip_limit_is_shared(production, monkeypatch):
    secret = 'short!'
    response = client.post('/v1/auth/operator-login', json={'email': MEMBER.email, 'password': secret})
    assert response.status_code == 422
    assert secret not in response.text
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: None)
    responses = [client.post('/v1/auth/operator-login', json=credentials()) for _ in range(11)]
    assert responses[-1].status_code == 429


def test_operator_and_partner_recovery_share_the_production_rule(production, monkeypatch):
    from app.password_recovery import enabled
    monkeypatch.setattr('app.password_recovery.mail_enabled', lambda: True)
    enabled('operator')
    enabled('partner')
    monkeypatch.setattr('app.password_recovery.mail_enabled', lambda: False)
    for panel in ('operator', 'partner'):
        with pytest.raises(HTTPException) as error:
            enabled(panel)
        assert error.value.status_code == 404


def test_password_change_requires_current_password_once_configured(production, monkeypatch):
    from app import operator_account
    from contextlib import contextmanager
    from types import SimpleNamespace
    from unittest.mock import Mock
    connection = Mock()
    user = dict(oidc_issuer='hooklight-local',local_password_hash='existing-hash')
    @contextmanager
    def own(*_):
        yield connection, user
    monkeypatch.setattr(operator_account, 'own', own)
    monkeypatch.setattr(operator_account, 'password_limit', lambda _: None)
    monkeypatch.setattr(operator_account, 'verify_password', lambda current, encoded: current == 'CurrentPassword123!')
    monkeypatch.setattr(operator_account, 'hash_password_for_request', lambda _: 'new-hash')
    payload = operator_account.PasswordInput(current_password='CurrentPassword123!',
        new_password='NewPassword456!',confirmation='NewPassword456!')
    principal = SimpleNamespace(user_id=MEMBER.user_id)
    result = operator_account.password(payload, None, principal)
    assert result == dict(changed=True,reauthenticate=True)
    assert connection.execute.call_args.args[1] == ('new-hash',MEMBER.user_id)
    connection.reset_mock()
    user['oidc_issuer'] = 'https://identity.example.org'
    with pytest.raises(HTTPException) as error:
        operator_account.password(payload, None, principal)
    assert error.value.status_code == 409
    connection.execute.assert_not_called()



def test_production_recovery_uses_transactional_transport_and_hides_unconfigured_link(production, monkeypatch):
    from app import password_recovery
    delivered = []
    monkeypatch.setattr(password_recovery, 'send_account_message', lambda *args, **kwargs: delivered.append((args, kwargs)))
    monkeypatch.setattr(password_recovery, 'capture_email_in_mailpit', lambda *_: pytest.fail('production must not use Mailpit'))
    monkeypatch.setattr(password_recovery, 'tracking_base_url', lambda: 'https://api.example.org')
    password_recovery.send('operator', MEMBER.email, 'synthetic-token')
    assert 'https://api.example.org/operator/recupero#token=synthetic-token' in delivered[0][1]['text']
    monkeypatch.setattr('app.account_mail.mail_enabled', lambda: False)
    assert not client.get('/v1/auth/capabilities').json()['operator_password_recovery_enabled']
    monkeypatch.setattr(password_recovery, 'mail_enabled', lambda: False)
    with pytest.raises(HTTPException) as error:
        password_recovery.enabled('operator')
    assert error.value.status_code == 404
