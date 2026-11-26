from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.guard_repository import require_guard_quota
from app.models import GuardQuotaResponse, GuardStatusResponse


client = TestClient(app)
ROOT = Path(__file__).resolve().parents[4]


def auth_headers(*, role="member", analysis_enabled=False):
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="guard@hooklight.test",
        organization_id="22222222-2222-4222-8222-222222222222",
        organization_name="Organización Guard",
        role=role,
        analysis_enabled=analysis_enabled,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def test_guard_status_requires_authentication_and_uses_current_server_state(monkeypatch):
    monkeypatch.setattr("app.main.load_guard_status", lambda principal: GuardStatusResponse(
        available=True, permission_enabled=True, campaign_active=False,
    ))

    assert client.get("/v1/guard/status").status_code == 401
    response = client.get("/v1/guard/status", headers=auth_headers(analysis_enabled=False))

    assert response.status_code == 200
    assert response.json()["available"] is True
    assert response.json()["analysis_scope"] == "selected_email_only"
    assert response.json()["content_retained"] is False


def test_guard_blocks_analysis_while_simulator_campaign_is_active(monkeypatch):
    monkeypatch.setattr("app.main.load_guard_status", lambda _principal: GuardStatusResponse(
        available=False, permission_enabled=True, campaign_active=True,
        blocked_reason="Guard permanece deshabilitado mientras Simulator tiene una campaña activa.",
    ))
    monkeypatch.setattr("app.main.save_guard_analysis", lambda *_args: (_ for _ in ()).throw(AssertionError("must not persist")))

    response = client.post(
        "/v1/emails/analyze",
        headers=auth_headers(analysis_enabled=True),
        json={"sender": "demo@example.test", "subject": "Aviso", "body": "Revisar aviso"},
    )

    assert response.status_code == 409
    assert "campaña activa" in response.json()["detail"]


def test_guard_analyzes_only_the_submitted_message_and_saves_minimum_audit(monkeypatch):
    captured = {}
    monkeypatch.setattr("app.main.load_guard_status", lambda _principal: GuardStatusResponse(
        available=True, permission_enabled=True, campaign_active=False,
    ))

    def fake_save(principal, payload, analysis):
        captured.update({"organization_id": principal.organization_id, "body": payload.body, "risk": analysis.risk_level})

    monkeypatch.setattr("app.main.save_guard_analysis", fake_save)
    response = client.post(
        "/v1/emails/analyze",
        headers=auth_headers(),
        json={"sender": "Soporte <aviso@seguridad.test>", "subject": "Urgente", "body": "Verificar ahora", "links": ["http://bit.ly/demo"]},
    )

    assert response.status_code == 200
    assert captured == {
        "organization_id": "22222222-2222-4222-8222-222222222222",
        "body": "Verificar ahora",
        "risk": response.json()["risk_level"],
    }


@pytest.mark.parametrize('exhausted_at_status', [True, False])
def test_guard_quota_returns_retry_after_including_a_concurrent_exhaustion(monkeypatch, exhausted_at_status):
    quota = GuardQuotaResponse(limit=3, window_hours=168, remaining=0,
                               next_renewal_at=datetime.now(timezone.utc)+timedelta(minutes=10))
    monkeypatch.setattr('app.main.load_guard_status', lambda _: GuardStatusResponse(
        available=not exhausted_at_status, permission_enabled=True, campaign_active=False,
        quota=quota if exhausted_at_status else quota.model_copy(update={'remaining': 1})))
    monkeypatch.setattr('app.main.save_guard_analysis', lambda *_: require_guard_quota(quota))

    response = client.post('/v1/emails/analyze', headers=auth_headers(), json={'subject': 'Aviso de prueba'})

    assert response.status_code == 429
    assert int(response.headers['Retry-After']) > 0
    assert 'revisiones de Guard' in response.json()['detail']


def test_guard_authorization_separates_roles_and_requires_literal_confirmation(monkeypatch):
    monkeypatch.setattr("app.main.set_guard_authorization", lambda *_args, **_kwargs: GuardStatusResponse(
        available=True, permission_enabled=True, campaign_active=False,
    ))
    payload = {"enabled": True, "confirmation": "HABILITAR", "reason": "Prueba LOCAL autorizada"}

    member = client.post("/v1/operator/guard/authorization", headers=auth_headers(role="member"), json=payload)
    invalid = client.post(
        "/v1/operator/guard/authorization",
        headers=auth_headers(role="campaign_manager"),
        json={**payload, "confirmation": "DESHABILITAR"},
    )
    valid = client.post("/v1/operator/guard/authorization", headers=auth_headers(role="campaign_manager"), json=payload)

    assert member.status_code == 403
    assert invalid.status_code == 422
    assert valid.status_code == 200
    assert valid.json()["status"]["available"] is True


def test_guard_extension_scopes_collection_to_one_visible_open_message():
    extension = ROOT / "project" / "hooklight-ai" / "extensions" / "gmail"
    manifest = (extension / "manifest.json").read_text(encoding="utf-8")
    content = (extension / "content.js").read_text(encoding="utf-8")
    background = (extension / "background.js").read_text(encoding="utf-8")

    assert '"identity"' in manifest and '"storage"' in manifest
    assert "gmail.readonly" not in manifest.lower()
    assert "const bodies = visible(BODY_SELECTOR).filter((node) => node.innerText.trim())" in content
    assert "bodies.length !== 1" in content
    assert 'body.querySelectorAll("a[href]")' in content
    assert "document.querySelectorAll(\".a3s.aiL a[href]" not in content
    assert "fetchGuardStatus(session)" in background
    assert "/guard/status" in background


def test_guard_repository_never_retains_sender_subject_or_message_body():
    repository = (ROOT / "project" / "hooklight-ai" / "api" / "app" / "guard_repository.py").read_text(encoding="utf-8")

    assert "sender, subject, body_hash" in repository
    assert "NULL, NULL" in repository
    assert "content_hash(" in repository
    assert "is_active = TRUE OR status = 'running'" in repository
    assert "SET LOCAL ROLE hooklight_rls_runtime" in repository
