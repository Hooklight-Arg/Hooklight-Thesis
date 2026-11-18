from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.models import CampaignSchedulePreviewResponse


client = TestClient(app)


def operator_headers(role="platform_admin"):
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="operador@hooklight.test",
        organization_id="22222222-2222-4222-8222-222222222222",
        organization_name="Organizacion seleccionada",
        role=role,
        analysis_enabled=False,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def test_operator_static_assets_are_available():
    page = client.get("/operator/")
    javascript = client.get("/operator/operator.js")
    stylesheet = client.get("/operator/operator.css")

    assert page.status_code == 200
    assert "panel operativo" in page.text.lower()
    assert "Guard" in page.text
    assert 'id="sidebar"' in page.text and 'aria-label="Navegación del panel"' in page.text
    assert 'id="header-search-host"' in page.text
    assert javascript.status_code == 200
    assert stylesheet.status_code == 200


def test_local_home_static_assets_are_available():
    page = client.get("/local/")
    javascript = client.get("/local/local-home.js")
    stylesheet = client.get("/local/local-home.css")

    assert page.status_code == 200
    assert "Centro de inicio" in page.text
    assert "n8n obligatorio" in page.text
    assert javascript.status_code == 200
    assert stylesheet.status_code == 200


def test_local_home_service_status(monkeypatch):
    monkeypatch.setattr(
        "app.main.load_local_service_status",
        lambda: {"environment": "local", "api": True, "database": True, "services": {"site": True}},
    )

    response = client.get("/v1/local/services")

    assert response.status_code == 200
    assert response.json()["services"]["site"] is True


def test_operator_endpoints_require_login_and_reject_members():
    assert client.get("/v1/operator/overview").status_code == 401
    assert client.get("/v1/operator/overview", headers=operator_headers("member")).status_code == 403


def test_workbook_status_and_resolution_permissions(monkeypatch):
    monkeypatch.setattr('app.workbook_sync_repository.sync_status', lambda principal: {'organization': principal.organization_id})
    assert client.get('/v1/operator/workbook-sync').status_code == 401
    for role in ('member', 'analyst'):
        assert client.get('/v1/operator/workbook-sync', headers=operator_headers(role)).status_code == 403
    response = client.get('/v1/operator/workbook-sync', headers=operator_headers())
    assert response.json()['organization'] == '22222222-2222-4222-8222-222222222222'
    url = '/v1/operator/workbook-sync/11111111-1111-4111-8111-111111111111/resolve'
    assert client.post(url, json={}, headers=operator_headers('campaign_manager')).status_code == 403


def test_catalog_failure_has_no_internal_details(monkeypatch):
    def fail():
        raise OSError('/internal/private/other-organization.xlsx')
    monkeypatch.setattr('app.workbook_sync_repository.public_catalog', fail)
    response = client.get('/intake/catalog')
    assert response.status_code == 503
    assert '/internal' not in response.text


def test_operator_overview_uses_selected_organization(monkeypatch):
    captured = {}

    def fake_overview(principal):
        captured["organization_id"] = principal.organization_id
        return {"counts": {}, "guard": {"controls_available": False}}

    monkeypatch.setattr("app.main.load_operator_overview", fake_overview)
    response = client.get("/v1/operator/overview", headers=operator_headers())

    assert response.status_code == 200
    assert captured["organization_id"] == "22222222-2222-4222-8222-222222222222"
    assert response.json()["guard"]["controls_available"] is False


def test_individual_detail_is_denied_to_analysts_before_repository_access(monkeypatch):
    monkeypatch.setattr(
        "app.main.list_recipients",
        lambda *_args, **_kwargs: pytest.fail("repository must not receive unauthorized detail request"),
    )
    response = client.get(
        f"/v1/operator/intakes/{uuid4()}/recipients?include_individual_detail=true&reason=revision+autorizada",
        headers=operator_headers("analyst"),
    )
    assert response.status_code == 403


def test_management_and_approval_roles_are_separate(monkeypatch):
    monkeypatch.setattr("app.main.orchestrate_generation", lambda *_args: {"persisted": 4})
    manager = client.post("/v1/operator/campaigns/camp-1/drafts/generate", headers=operator_headers("campaign_manager"))
    approver_cannot_generate = client.post("/v1/operator/campaigns/camp-1/drafts/generate", headers=operator_headers("approver"))

    monkeypatch.setattr("app.main.activate_campaign", lambda *_args: {"activation_status": "authorized"})
    monkeypatch.setattr(
        "app.main.orchestrate_delivery",
        lambda *_args: {"delivery": "sent", "transport": "mailpit"},
    )
    approver = client.post(
        "/v1/operator/campaigns/camp-1/activate",
        headers=operator_headers("approver"),
        json={"confirmation": "ACTIVAR"},
    )
    manager_cannot_activate = client.post(
        "/v1/operator/campaigns/camp-1/activate",
        headers=operator_headers("campaign_manager"),
        json={"confirmation": "ACTIVAR"},
    )

    assert manager.status_code == 200
    assert approver_cannot_generate.status_code == 403
    assert approver.status_code == 200
    assert manager_cannot_activate.status_code == 403


def test_activation_requires_literal_human_confirmation(monkeypatch):
    monkeypatch.setattr("app.main.activate_campaign", lambda *_args: pytest.fail("invalid request must not activate"))
    response = client.post(
        "/v1/operator/campaigns/camp-1/activate",
        headers=operator_headers("approver"),
        json={"confirmation": "SI"},
    )
    assert response.status_code == 422


def test_results_close_requires_literal_confirmation_and_reason(monkeypatch):
    monkeypatch.setattr("app.main.close_campaign_results", lambda *_args: {"status": "completed"})
    invalid = client.post(
        "/v1/operator/campaigns/camp-1/close-results",
        headers=operator_headers("approver"),
        json={"confirmation": "CANCELAR", "reason": "Demostracion finalizada correctamente"},
    )
    valid = client.post(
        "/v1/operator/campaigns/camp-1/close-results",
        headers=operator_headers("approver"),
        json={"confirmation": "CERRAR_RESULTADOS", "reason": "Demostracion finalizada correctamente"},
    )

    assert invalid.status_code == 422
    assert valid.status_code == 200
    assert valid.json()["status"] == "completed"


def test_operator_schedule_preview_stays_disabled(monkeypatch):
    monkeypatch.setattr(
        "app.main.preview_operator_schedule",
        lambda *_args: CampaignSchedulePreviewResponse(
            campaign_id="camp-1", schedulable=True, execution_enabled=False,
            timezone="America/Argentina/Buenos_Aires", participants_count=1,
            emails_per_participant=4, scheduled_email_count=4,
            minimum_end_date=date(2026, 9, 4), tracking_mode="24x7_until_results_close",
        ),
    )
    response = client.post(
        "/v1/operator/campaigns/camp-1/schedule/preview",
        headers=operator_headers("campaign_manager"),
        json={"emails_per_participant": 4},
    )
    assert response.status_code == 200
    assert response.json()["execution_enabled"] is False


def test_draft_batch_rejects_duplicates_before_repository_access(monkeypatch):
    draft_id = str(uuid4())
    monkeypatch.setattr("app.main.review_campaign_drafts", lambda *_args: pytest.fail("invalid batch must not persist"))
    response = client.post(
        "/v1/operator/campaigns/camp-1/drafts/review",
        headers=operator_headers("approver"),
        json={"draft_ids": [draft_id, draft_id], "action": "approved"},
    )
    assert response.status_code == 422
