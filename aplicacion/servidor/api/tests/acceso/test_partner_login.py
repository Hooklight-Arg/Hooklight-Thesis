"""Acceso al panel Partner en el servidor: contraseña con la llave de Operativo y Google con su propia vuelta."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.auth_repository import Membership
from app.main import app

client = TestClient(app)
PARTNER = Membership('cccccccc-cccc-4ccc-8ccc-cccccccccccc', 'partner@example.org',
                     'dddddddd-dddd-4ddd-8ddd-dddddddddddd', 'Partner QA', 'partner_admin', False)
PARTNER_RETURN = 'https://operator.example.test/partner/'


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT', 'production')
    monkeypatch.setenv('HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED', 'true')
    monkeypatch.setenv('HOOKLIGHT_ACCESS_TOKEN_SECONDS', '300')
    monkeypatch.setattr('app.login_lockout.ensure_unlocked', lambda *_: None)
    monkeypatch.setattr('app.login_lockout.register_failure', lambda *_: None)
    monkeypatch.setattr('app.login_lockout.register_success', lambda *_: None)


def credentials(**extra):
    return {'email': PARTNER.email, 'password': 'SyntheticPassword123!', 'context': 'auto', **extra}


def accept(member):
    def lookup(**kwargs):
        assert kwargs['context'] == 'auto'
        kwargs['report']['credentials_ok'] = True
        return member
    return lookup


@pytest.mark.parametrize('role', ['partner_admin', 'partner_manager', 'partner_analyst', 'platform_admin'])
def test_partner_roles_enter_with_password_in_production(production, monkeypatch, role):
    member = replace(PARTNER, role=role) if role != 'platform_admin' else replace(
        PARTNER, role=role, organization_id=None, organization_name=None)
    monkeypatch.setattr(auth, 'find_local_membership', accept(member))
    monkeypatch.setattr(auth, '_credential_stamp', lambda _: '2026-12-01T00:00:00+00:00')
    response = client.post('/v1/auth/partner-login', json=credentials())
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert auth.verify_access_token(response.json()['access_token']).role == role


@pytest.mark.parametrize('role', ['campaign_manager', 'approver', 'analyst', 'member'])
def test_operator_and_customer_accounts_cannot_enter_partner(production, monkeypatch, role):
    monkeypatch.setattr(auth, 'find_local_membership', accept(replace(PARTNER, role=role)))
    response = client.post('/v1/auth/partner-login', json=credentials())
    assert response.status_code == 403
    assert response.json()['detail'] == 'Tu cuenta no tiene acceso al panel de Partner.'


def test_partner_password_follows_the_operator_switch_and_wrong_password_counts(production, monkeypatch):
    failures = []
    monkeypatch.setattr('app.login_lockout.register_failure', lambda *args: failures.append(args))
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: None)
    assert client.post('/v1/auth/partner-login', json=credentials()).status_code == 401
    assert failures == [('panel', PARTNER.email)]
    assert client.post('/v1/auth/partner-login', json=credentials(context='global')).status_code == 422
    monkeypatch.delenv('HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED')
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: pytest.fail('disabled login read the database'))
    assert client.post('/v1/auth/partner-login', json=credentials()).status_code == 404
    capabilities = client.get('/v1/auth/capabilities').json()
    assert not capabilities['partner_password_login_enabled']
    assert not capabilities['operator_password_login_enabled']


def test_partner_password_shares_the_ip_limit_with_operator(production, monkeypatch):
    monkeypatch.setattr(auth, 'find_local_membership', lambda **_: None)
    answers = [client.post('/v1/auth/partner-login', json=credentials()) for _ in range(6)]
    answers += [client.post('/v1/auth/operator-login', json=credentials()) for _ in range(5)]
    assert answers[-1].status_code == 429


def test_partner_google_appears_only_with_its_own_return(production, monkeypatch):
    for name, value in {'HOOKLIGHT_OIDC_ISSUER': 'https://accounts.google.com',
                        'HOOKLIGHT_OIDC_TOKEN_ENDPOINT': 'https://oauth2.googleapis.com/token',
                        'HOOKLIGHT_OIDC_USERINFO_ENDPOINT': 'https://openidconnect.googleapis.com/v1/userinfo'}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(auth, 'oidc_is_configured', lambda: True)
    monkeypatch.delenv('HOOKLIGHT_PARTNER_REDIRECT_URI', raising=False)
    assert not client.get('/v1/auth/capabilities').json()['partner_oidc_enabled']
    assert client.get('/v1/auth/config').json()['partner_redirect_uri'] is None
    monkeypatch.setenv('HOOKLIGHT_PARTNER_REDIRECT_URI', PARTNER_RETURN)
    capabilities = client.get('/v1/auth/capabilities').json()
    assert capabilities['partner_oidc_enabled'] and capabilities['operator_identity_provider'] == 'google'
    assert client.get('/v1/auth/config').json()['partner_redirect_uri'] == PARTNER_RETURN


def test_exchange_accepts_the_partner_return_and_nothing_else(production, monkeypatch):
    sent = []
    monkeypatch.setattr('app.auth._post_form_json', lambda _url, form: sent.append(form) or {'access_token': 'provider-token'})
    monkeypatch.setattr('app.auth._get_json', lambda *_a, **_k: {'sub': 'google-1', 'email': PARTNER.email, 'email_verified': True})
    monkeypatch.setattr('app.auth.find_active_membership', lambda **_: PARTNER)
    body = {'code': 'authorization-code', 'code_verifier': 'a' * 64, 'context': 'auto'}
    monkeypatch.delenv('HOOKLIGHT_PARTNER_REDIRECT_URI', raising=False)
    assert client.post('/v1/auth/exchange', json={**body, 'redirect_uri': PARTNER_RETURN}).status_code == 400
    monkeypatch.setenv('HOOKLIGHT_PARTNER_REDIRECT_URI', PARTNER_RETURN)
    for other in (PARTNER_RETURN + 'x', 'https://evil.example/partner/', PARTNER_RETURN.rstrip('/')):
        assert client.post('/v1/auth/exchange', json={**body, 'redirect_uri': other}).status_code == 400
    assert sent == []
    response = client.post('/v1/auth/exchange', json={**body, 'redirect_uri': PARTNER_RETURN})
    assert response.status_code == 200
    assert response.json()['user']['role'] == 'partner_admin'
    assert sent[0]['redirect_uri'] == PARTNER_RETURN
    operator = client.post('/v1/auth/exchange', json={**body, 'redirect_uri': 'https://operator.example.test/operator/'})
    assert operator.status_code == 200


def test_production_partner_recovery_link_uses_the_transactional_transport(production, monkeypatch):
    from app import password_recovery
    delivered = []
    monkeypatch.setattr(password_recovery, 'send_account_message', lambda *a, **k: delivered.append(k))
    monkeypatch.setattr(password_recovery, 'capture_email_in_mailpit', lambda *_: pytest.fail('production must not use Mailpit'))
    monkeypatch.setattr(password_recovery, 'tracking_base_url', lambda: 'https://api.example.org')
    password_recovery.send('partner', PARTNER.email, 'synthetic-token')
    assert 'https://api.example.org/partner/recupero#token=synthetic-token' in delivered[0]['text']
    monkeypatch.setattr('app.account_mail.mail_enabled', lambda: True)
    assert client.get('/v1/auth/capabilities').json()['partner_password_recovery_enabled']
    monkeypatch.setattr('app.account_mail.mail_enabled', lambda: False)
    assert not client.get('/v1/auth/capabilities').json()['partner_password_recovery_enabled']
