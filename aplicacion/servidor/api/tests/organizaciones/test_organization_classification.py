from dataclasses import replace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.models import OrganizationClassificationUpdateRequest
from app.operator_repository import OperatorRepositoryError
from app.organization_repository import update_organization_classification

client = TestClient(app)
ORG = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'


def headers(role):
    return {'Authorization': 'Bearer ' + issue_access_token(Membership(
        '33333333-3333-4333-8333-333333333333', 'fixture@example.com', ORG, 'Fixture', role, False), lifetime=300)}


def payload(**changes):
    return {'classification': 'qa', 'archived': False, 'expected_version': 1,
            'reason': 'Clasificación administrativa explícita', **changes}


@pytest.mark.parametrize('role,allowed', [
    ('platform_admin', True), ('campaign_manager', True), ('approver', True), ('analyst', True),
    ('member', False), ('partner_admin', False), ('partner_manager', False), ('partner_analyst', False),
])
def test_directory_keeps_operator_and_client_boundary(monkeypatch, role, allowed):
    calls = []
    def directory(principal, **filters):
        calls.append((principal, filters))
        return {'organizations': [], 'selected_organization_id': principal.organization_id,
                'selected_organization': None, 'total': 0, 'alerts': []}
    monkeypatch.setattr('app.main.load_organization_directory', directory)
    response = client.get('/v1/auth/organizations', headers=headers(role))
    assert response.status_code == (200 if allowed else 403)
    assert len(calls) == int(allowed)
    if allowed:
        assert calls[0][0].organization_id == ORG
        assert calls[0][1]['include_tests'] is False
        assert calls[0][1]['include_archived'] is False


def test_filters_pagination_and_alerts_are_backend_contract(monkeypatch):
    def directory(principal, **filters):
        assert filters == dict(include_tests=True, include_archived=True, classification='unclassified', search='QA', limit=2, offset=2)
        return {'organizations': [], 'total': 0, 'alerts': [{'organization_id': OTHER, 'state': 'failed_or_uncertain'}]}
    monkeypatch.setattr('app.main.load_organization_directory', directory)
    response = client.get('/v1/auth/organizations?include_tests=true&include_archived=true&classification=unclassified&search=QA&limit=2&offset=2', headers=headers('platform_admin'))
    assert response.status_code == 200 and len(response.json()['alerts']) == 1
    assert client.get('/v1/auth/organizations').status_code == 401


@pytest.mark.parametrize('query', ['limit=0', 'limit=101', 'offset=-1', 'classification=org_admin', 'include_tests=unknown'])
def test_invalid_filters_rejected_before_repository(monkeypatch, query):
    monkeypatch.setattr('app.main.load_organization_directory', lambda *a, **k: pytest.fail('invalid filter reached DB'))
    assert client.get('/v1/auth/organizations?' + query, headers=headers('platform_admin')).status_code == 422


@pytest.mark.parametrize('role', ['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_classification_requires_platform_admin(monkeypatch, role):
    calls = []
    def update(principal, org, body):
        calls.append(principal.role)
        return {'classification': body.classification, 'organization_id': str(org)}
    monkeypatch.setattr('app.main.update_organization_classification', update)
    response = client.patch(f'/v1/operator/organizations/{ORG}/classification', headers=headers(role), json=payload())
    assert response.status_code == (200 if role == 'platform_admin' else 403)
    assert len(calls) == int(role == 'platform_admin')


def test_admin_must_select_context_and_failure_does_not_leak_database(monkeypatch):
    actor = AuthPrincipal('33333333-3333-4333-8333-333333333333','fixture@example.com',ORG,'Fixture','platform_admin',False)
    for principal, target in ((actor, OTHER), (replace(actor, role='partner_admin'), ORG)):
        with pytest.raises(OperatorRepositoryError) as denied:
            update_organization_classification(principal, UUID(target), OrganizationClassificationUpdateRequest(**payload()))
        assert denied.value.status_code == 403
    def stale(*a):
        raise OperatorRepositoryError('Actualizá la versión.', status_code=409)
    monkeypatch.setattr('app.main.update_organization_classification', stale)
    assert client.patch(f'/v1/operator/organizations/{ORG}/classification', headers=headers('platform_admin'), json=payload()).status_code == 409


@pytest.mark.parametrize('changes', [{'classification':'customer'}, {'source':'name_pattern'}, {'role':'platform_admin'},
                                    {'archived':'false'}, {'expected_version':0}, {'reason':'corto'}])
def test_classification_schema_is_explicit(changes):
    with pytest.raises(ValidationError):
        OrganizationClassificationUpdateRequest(**payload(**changes))


def test_selector_assets_and_accessible_controls():
    html = client.get('/operator/').text
    assert 'organization-show-tests' in html and 'Mostrar archivadas' in html
    assert 'organization-alerts' in html and 'organization-classification-badge' in html
    assert client.get('/operator/organization-selector.js').status_code == 200
