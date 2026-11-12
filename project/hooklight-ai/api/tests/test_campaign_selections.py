from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_selections import SelectionPreviewInput, SelectionConfirmInput, SelectionDeselectInput, confirm_execution_selection
from app.main import app
from app.operator_repository import OperatorRepositoryError

ORG, USER, EMAIL, SELECTION = map(str, (uuid4(), uuid4(), uuid4(), uuid4()))
ROOT = '/v1/operator/campaigns/a/execution-selection'
client = TestClient(app)


def headers(role='campaign_manager'):
    return {'Authorization': 'Bearer ' + issue_access_token(Membership(USER, 'qa@example.com', ORG, 'A', role, False))}


def body(**changes):
    return {'idempotency_key': str(uuid4()), 'expected_version': 1, 'email_ids': [EMAIL],
        'selection_id': SELECTION, 'selection_hash': 'a'*64, 'preview_hash': 'b'*64, **changes}


@pytest.mark.parametrize('changes', [{'expected_version': True}, {'expected_version': 0}, {'email_ids': []},
    {'email_ids': [EMAIL, EMAIL]}, {'selection_hash': 'bad'}, {'preview_hash': 'bad'}, {'selection_id': 'bad'},
    {'role': 'platform_admin'}, {'organization_id': ORG}, {'approved': True}, {'selected': True},
    {'send': True}, {'activate': True}, {'scheduled_for': '2026-10-05'}, {'recipients': [EMAIL]},
    {'revision_id': EMAIL}, {'artifacts': []}])
def test_selection_never_accepts_client_authority(changes):
    with pytest.raises(ValidationError):
        SelectionConfirmInput(**body(**changes))


@pytest.mark.parametrize('role', ['platform_admin', 'campaign_manager', 'approver', 'analyst', 'member', 'partner_admin', 'partner_manager', 'partner_analyst'])
def test_routes_distinguish_read_select_and_approve(monkeypatch, role):
    monkeypatch.setattr('app.main.load_execution_selection', lambda *a, **kw: {})
    monkeypatch.setattr('app.main.preview_execution_selection', lambda *a: {})
    monkeypatch.setattr('app.main.confirm_execution_selection', lambda *a, **kw: {})
    internal = role in {'platform_admin', 'campaign_manager', 'approver'}
    manage = role in {'platform_admin', 'campaign_manager'}
    assert client.get(ROOT, headers=headers(role)).status_code == (200 if internal else 403)
    assert client.post(ROOT+'/preview', json={'email_ids': [EMAIL]}, headers=headers(role)).status_code == (200 if internal else 403)
    assert client.post(ROOT+'/select', json=body(), headers=headers(role)).status_code == (200 if manage else 403)
    deselect = {k: v for k, v in body().items() if k not in {'email_ids', 'preview_hash'}}
    assert client.post(ROOT+'/deselect', json=deselect, headers=headers(role)).status_code == (200 if manage else 403)


def test_no_auth_and_revocation(monkeypatch):
    assert client.get(ROOT).status_code == 401
    monkeypatch.setattr('app.auth.resolve_session_membership', lambda _: None)
    assert client.post(ROOT+'/select', json=body(), headers=headers()).status_code == 401


def test_disable_writes_keeps_read_api(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_EXECUTION_SELECTION_WRITES_ENABLED', 'false')
    actor = AuthPrincipal(USER, 'qa@example.com', ORG, 'A', 'campaign_manager', False)
    with pytest.raises(OperatorRepositoryError) as exc:
        confirm_execution_selection(actor, 'a', SelectionConfirmInput(**body()))
    assert exc.value.status_code == 404
    monkeypatch.setattr('app.main.load_execution_selection', lambda *a, **kw: {'execution_enabled': False})
    assert client.get(ROOT, headers=headers()).json()['execution_enabled'] is False


def test_repository_rejects_approver_selecting():
    actor = AuthPrincipal(USER, 'qa@example.com', ORG, 'A', 'approver', False)
    with pytest.raises(OperatorRepositoryError) as exc:
        confirm_execution_selection(actor, 'a', SelectionConfirmInput(**body()))
    assert exc.value.status_code == 403


def test_preview_is_a_candidate_list_and_deselection_is_a_reference():
    assert SelectionPreviewInput(email_ids=[EMAIL]).email_ids
    with pytest.raises(ValidationError):
        SelectionPreviewInput(email_ids=[EMAIL], idempotency_key=str(uuid4()))
    with pytest.raises(ValidationError):
        SelectionDeselectInput(**body())


def test_preview_and_select_errors_are_visible(monkeypatch):
    def stale(*a, **kw):
        raise OperatorRepositoryError('El preview cambió.', status_code=409)
    monkeypatch.setattr('app.main.confirm_execution_selection', stale)
    assert client.post(ROOT+'/select', json=body(), headers=headers()).status_code == 409
