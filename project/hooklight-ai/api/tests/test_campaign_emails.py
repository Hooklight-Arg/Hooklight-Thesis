from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_emails import (
    EmailCreateInput, EmailRenameInput, create_campaign_email, legacy_email_id,
    legacy_label, list_campaign_emails,
)
from app.main import app
from app.operator_repository import OperatorRepositoryError

client = TestClient(app)
ORG, USER = str(uuid4()), str(uuid4())
ENDPOINT = '/v1/operator/campaigns/campaign-a/emails'


def headers(role='campaign_manager'):
    return {'Authorization': 'Bearer ' + issue_access_token(Membership(USER, 'fixture@example.com', ORG, 'A', role, False))}


def body(**changes):
    return {'name': 'Acceso al portal', 'scenario': 'Portal institucional', 'idempotency_key': str(uuid4()), **changes}


@pytest.mark.parametrize('value', ['', ' ', '\n', 'Título\x00', '\u200b', None, 1, 'x' * 241])
def test_title_rejects_nonhuman_or_oversize(value):
    with pytest.raises(ValidationError):
        EmailCreateInput(**body(name=value))


@pytest.mark.parametrize('extra', ['email_id', 'campaign_id', 'organization_id', 'role', 'approved', 'selected', 'draft_id'])
def test_server_owned_fields_cannot_be_injected(extra):
    with pytest.raises(ValidationError):
        EmailCreateInput(**body(**{extra: 'injected'}))


def test_human_title_scenario_and_version_contract():
    assert EmailCreateInput(**body(name='  Acceso al portal  ')).name == 'Acceso al portal'
    assert EmailRenameInput(name='Nuevo título', expected_version=2, idempotency_key=uuid4()).expected_version == 2
    for value in ['\n', 'x' * 1001]:
        with pytest.raises(ValidationError):
            EmailCreateInput(**body(scenario=value))
    with pytest.raises(ValidationError):
        EmailCreateInput(**body(expected_version=2))


def test_legacy_identity_uses_only_original_id_not_text_variant_or_recipient():
    a, b = uuid4(), uuid4()
    assert legacy_email_id(a) == legacy_email_id(str(a))
    assert legacy_email_id(a) != legacy_email_id(b)
    assert legacy_label('   Beneficios empleados  ', 240, 'Correo histórico') == 'Beneficios empleados'
    for text in ['', str(a), 'scenario-' + str(a), 'Mal\ntexto']:
        assert legacy_label(text, 240, 'Correo histórico') == 'Correo histórico'


@pytest.mark.parametrize('role', ['platform_admin', 'campaign_manager', 'approver', 'analyst', 'member',
                                 'partner_admin', 'partner_manager', 'partner_analyst'])
def test_api_roles_and_internal_content_separation(monkeypatch, role):
    monkeypatch.setattr('app.main.create_campaign_email', lambda *args: {'email': {}, 'replayed': False})
    monkeypatch.setattr('app.main.rename_campaign_email', lambda *args: {'email': {}, 'replayed': False})
    monkeypatch.setattr('app.main.list_campaign_emails', lambda *args, **kwargs: {'items': []})
    monkeypatch.setattr('app.main.load_campaign_email', lambda *args: {'email': {}})
    monkeypatch.setattr('app.main.load_legacy_email_attributions', lambda *args: {})
    manage = role in {'platform_admin', 'campaign_manager'}
    internal = manage or role == 'approver'
    assert client.post(ENDPOINT, json=body(), headers=headers(role)).status_code == (201 if manage else 403)
    assert client.patch(ENDPOINT + '/' + str(uuid4()), json={'name': 'Título', 'expected_version': 1,
        'idempotency_key': str(uuid4())}, headers=headers(role)).status_code == (200 if manage else 403)
    assert client.get(ENDPOINT, headers=headers(role)).status_code == (200 if internal else 403)
    assert client.get(ENDPOINT + '/' + str(uuid4()), headers=headers(role)).status_code == (200 if internal else 403)
    assert client.get(ENDPOINT.replace('/emails', '/email-legacy-attribution'), headers=headers(role)).status_code == (200 if internal else 403)


def test_jwt_revocation_pagination_and_limit(monkeypatch):
    assert client.post(ENDPOINT, json=body()).status_code == 401
    monkeypatch.setattr('app.auth.resolve_session_membership', lambda _: None)
    assert client.get(ENDPOINT, headers=headers()).status_code == 401
    monkeypatch.setattr('app.auth.resolve_session_membership', lambda p: p)
    assert client.get(ENDPOINT + '?limit=101', headers=headers()).status_code == 422
    from app.rate_limit import _REQUESTS
    _REQUESTS.clear()  # Start the limit check after the deliberately denied requests.
    monkeypatch.setattr('app.main.create_campaign_email', lambda *args: {})
    for _ in range(20):
        assert client.post(ENDPOINT, json=body(), headers=headers()).status_code == 201
    assert client.post(ENDPOINT, json=body(), headers=headers()).status_code == 429


def test_role_and_rollback_gate_fail_before_database(monkeypatch):
    actor = AuthPrincipal(USER, 'fixture@example.com', ORG, 'A', 'analyst', False)
    for call in [lambda: list_campaign_emails(actor, 'a'), lambda: create_campaign_email(actor, 'a', EmailCreateInput(**body()))]:
        with pytest.raises(OperatorRepositoryError) as exc:
            call()
        assert exc.value.status_code == 403
    monkeypatch.setenv('HOOKLIGHT_EMAIL_IDENTITY_WRITES_ENABLED', 'false')
    manager = AuthPrincipal(USER, 'fixture@example.com', ORG, 'A', 'campaign_manager', False)
    with pytest.raises(OperatorRepositoryError) as exc:
        create_campaign_email(manager, 'a', EmailCreateInput(**body()))
    assert exc.value.status_code == 404
