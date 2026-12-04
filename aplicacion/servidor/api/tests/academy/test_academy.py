from pathlib import Path
from uuid import UUID

from fastapi.testclient import TestClient

from app.academy_service import build_personal_path
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.main import app


client = TestClient(app)
learner_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def operator_headers(role="analyst"):
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="academy@hooklight.test",
        organization_id="22222222-2222-4222-8222-222222222222",
        organization_name="Organización Academy",
        role=role,
        analysis_enabled=True,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def test_personal_path_prioritizes_verify_signals_without_exposing_answers():
    path = build_personal_path({
        "verify": {"signal_codes": ["short_url", "sensitive_request"], "maximum_risk_score": 70},
        "progress": [],
    })

    # Both signals score equally; personalization breaks ties by slug.
    assert [item.lesson_slug for item in path.recommendations] == ["proteger-datos", "verificar-enlaces"]
    assert path.recommendations[0].priority == "alta"
    assert path.lessons[0].slug == "proteger-datos"
    assert "answer" not in path.lessons[0].exercise.model_dump()
    assert path.completion_percent == 0


def test_personal_path_reports_progress_with_private_identifier_only():
    path = build_personal_path({
        "verify": {"signal_codes": [], "maximum_risk_score": 0},
        "progress": [{"lesson_slug": "verificar-remitente", "attempts": 2, "completed": True}],
    })

    assert path.completed_lessons == 1
    assert path.lessons[0].attempts == 2
    assert "identificador irreversible" in path.privacy_notice


def test_academy_path_requires_a_valid_private_learner_header(monkeypatch):
    missing = client.get("/v1/academy/path")
    invalid = client.get("/v1/academy/path", headers={"X-Hooklight-Academy-Learner": "not-a-uuid"})

    assert missing.status_code == 422
    assert invalid.status_code == 422


def test_academy_path_endpoint_returns_the_adaptive_catalog(monkeypatch):
    expected = build_personal_path({"verify": {"signal_codes": ["urgent_language"], "maximum_risk_score": 30}, "progress": []})
    captured = {}

    def fake_path(value: UUID):
        captured["learner_id"] = value
        return expected

    monkeypatch.setattr("app.main.personal_academy_path", fake_path)
    response = client.get("/v1/academy/path", headers={"X-Hooklight-Academy-Learner": learner_id})

    assert response.status_code == 200
    assert str(captured["learner_id"]) == learner_id
    assert response.json()["recommendations"][0]["lesson_slug"] == "pausa-ante-urgencia"


def test_unknown_academy_lesson_returns_not_found(monkeypatch):
    monkeypatch.setattr("app.main.submit_personal_attempt", lambda *_args: (_ for _ in ()).throw(KeyError("missing")))
    response = client.post(
        "/v1/academy/lessons/no-existe/attempts",
        headers={"X-Hooklight-Academy-Learner": learner_id},
        json={"answer": "opción"},
    )

    assert response.status_code == 404


def test_organization_overview_is_authenticated_and_aggregated(monkeypatch):
    captured = {}

    def fake_overview(principal):
        captured["organization_id"] = principal.organization_id
        return organization_academy_overview_from_fixture(principal)

    monkeypatch.setattr("app.main.organization_academy_overview", fake_overview)
    assert client.get("/v1/academy/organization/overview").status_code == 401

    response = client.get("/v1/academy/organization/overview", headers=operator_headers())

    assert response.status_code == 200
    assert captured["organization_id"] == "22222222-2222-4222-8222-222222222222"
    body = response.json()
    assert "learners" not in body
    assert "ranking" in body["privacy_notice"].lower()
    assert "casillas compartidas" in body["privacy_notice"]


def organization_academy_overview_from_fixture(principal: AuthPrincipal):
    from app.models import AcademyOrganizationOverviewResponse, AcademyRecommendationResponse

    return AcademyOrganizationOverviewResponse(
        organization_name=principal.organization_name,
        active_learners=4,
        attempted_exercises=8,
        completed_exercises=6,
        completion_percent=75,
        simulator_click_rate_percent=25,
        verify_risk_counts={"Alto": 2},
        recommendations=[AcademyRecommendationResponse(
            lesson_slug="pausa-ante-urgencia", source="Simulator",
            reason="Tendencia agregada.", priority="alta",
        )],
        lesson_metrics=[],
        privacy_notice="Métricas agregadas, sin rankings. Las casillas compartidas se tratan por casilla y proceso.",
    )


def test_organization_rules_are_enforced_by_the_migration():
    migration = Path(__file__).parents[4] / "sql" / "schema" / "023_create_academy_learning.sql"
    sql = migration.read_text(encoding="utf-8")

    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "hooklight_current_organization_id()" in sql
    assert "subject_type IN ('member', 'shared_mailbox')" in sql
    assert "learning_subject_hash" in sql


def test_academy_web_surface_is_operational_and_not_marked_as_coming_soon():
    web_root = Path(__file__).parents[4] / "web"
    page = (web_root / "soluciones" / "academy.html").read_text(encoding="utf-8")
    javascript = (web_root / "academy.js").read_text(encoding="utf-8")

    assert 'id="practicas"' in page
    assert 'data-product-section="academy"' in page
    assert '/product-acquisition.js?' in page
    assert "Próximamente" not in page
    assert "Progreso privado" in page
    assert "Solo vos podés ver tu avance. Tu organización ve resultados del equipo." in page
    assert "/v1/academy/path" in javascript
    assert "X-Hooklight-Academy-Learner" in javascript
