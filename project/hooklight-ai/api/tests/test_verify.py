from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.models import VerifyConsultationRequest, VerifyPlanChangeRequest, VerifyPlanChangeResponse, VerifyQuotaResponse
from app import verify_repository, verify_service


VISITOR_ID = UUID("66666666-6666-4666-8666-666666666666")
client = TestClient(app)


def request_payload(**changes):
    values = {
        "consultation_type": "email",
        "sender": "Soporte <alerta@seguridad-ejemplo.com>",
        "subject": "Urgente: verificar ahora",
        "content": "Ingrese al enlace para confirmar su clave.",
        "links": ["http://192.0.2.1/verificar"],
        "attachment_names": [],
        "voluntary_submission": True,
    }
    values.update(changes)
    return VerifyConsultationRequest(**values)


def test_verify_requires_explicit_voluntary_submission():
    with pytest.raises(ValidationError):
        request_payload(voluntary_submission=False)


def test_verify_analyzes_without_persisting_raw_content(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_VERIFY_HASH_SECRET", "test-verify-secret-at-least-32-bytes-long")
    monkeypatch.setenv("HOOKLIGHT_DATABASE_URL", "postgresql://user:password@postgres/hooklight_app")
    saved = {}

    def fake_save(**kwargs):
        saved.update(kwargs)
        return verify_repository.VerifyUsage("free", None, 0, datetime.now(timezone.utc) + timedelta(days=7))

    monkeypatch.setattr(verify_service, "save_verify_consultation", fake_save)
    response = verify_service.create_verify_consultation(VISITOR_ID, request_payload())

    assert response.analysis.risk_level in {"Alto", "Critico"}
    assert response.content_retained is False
    assert saved["hashed_content"] != request_payload().content
    assert request_payload().content not in repr(saved)
    assert saved["hashed_visitor"] != str(VISITOR_ID)


def test_free_plan_allows_one_consultation_each_seven_days():
    now = datetime.now(timezone.utc)
    available = verify_repository.VerifyUsage("free", None, 1, None)
    verify_repository._enforce_quota(available)

    exhausted = verify_repository.VerifyUsage("free", None, 0, now + timedelta(days=6))
    with pytest.raises(verify_repository.VerifyQuotaExceededError) as error:
        verify_repository._enforce_quota(exhausted)
    assert error.value.retry_after_seconds > 0


def test_active_plus_has_no_commercial_quota_but_keeps_abuse_control():
    now = datetime.now(timezone.utc)
    verify_repository._enforce_quota(verify_repository.VerifyUsage("plus", now + timedelta(days=20), None, None))

    with pytest.raises(verify_repository.VerifyQuotaExceededError):
        verify_repository._enforce_quota(
            verify_repository.VerifyUsage("plus", now + timedelta(days=20), None, now + timedelta(hours=1))
        )


def plan_headers(role: str):
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="admin@hooklight.test",
        organization_id="22222222-2222-4222-8222-222222222222",
        organization_name="Hooklight",
        role=role,
        analysis_enabled=False,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def test_plus_change_requires_matching_literal_confirmation():
    with pytest.raises(ValidationError):
        VerifyPlanChangeRequest(
            visitor_id=VISITOR_ID,
            action="activate_plus",
            confirmation="REVOCAR_PLUS",
            commercial_reference="PAGO-001",
        )


def test_only_platform_admin_can_activate_plus(monkeypatch):
    payload = {
        "visitor_id": str(VISITOR_ID), "action": "activate_plus",
        "confirmation": "ACTIVAR_PLUS", "commercial_reference": "PAGO-001",
    }
    assert client.post("/v1/operator/verify/plan", headers=plan_headers("partner_admin"), json=payload).status_code == 403

    expected = VerifyPlanChangeResponse(
        visitor_hash_prefix="abcdef123456",
        quota=VerifyQuotaResponse(
            plan="plus", remaining=None,
            plus_expires_at=datetime.now(timezone.utc) + timedelta(days=30), next_available_at=None,
        ),
        action="activate_plus", commercial_reference="PAGO-001",
    )
    monkeypatch.setattr("app.main.update_verify_plan", lambda _principal, _payload: expected)
    response = client.post("/v1/operator/verify/plan", headers=plan_headers("platform_admin"), json=payload)
    assert response.status_code == 200
    assert response.json()["quota"]["plan"] == "plus"
    assert response.json()["visitor_hash_prefix"] == "abcdef123456"


def test_plus_activation_is_monthly_audited_and_keeps_raw_visitor_private():
    root = Path(__file__).resolve().parents[4]
    migration = (root / "project" / "sql" / "schema" / "025_create_verify_plus_plan_audit.sql").read_text(encoding="utf-8")
    repository = (root / "project" / "hooklight-ai" / "api" / "app" / "verify_repository.py").read_text(encoding="utf-8")
    assert "verify_plan_changes" in migration
    assert "commercial_reference" in migration
    assert "INTERVAL '30 days'" in repository
    assert "visitor_hash(payload.visitor_id)" in repository
    assert "INSERT INTO verify_plan_changes" in repository
