from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app


client = TestClient(app)
ROOT = Path(__file__).resolve().parents[5]


@pytest.fixture(autouse=True)
def local_session_and_partner_plan(monkeypatch):
    monkeypatch.setattr("app.auth._credential_stamp", lambda _user_id: "")
    monkeypatch.setattr("app.entitlements.effective", lambda _principal: {"products": ["partners"]})


def auth_headers(role="partner_analyst", organization_id="22222222-2222-4222-8222-222222222222"):
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="partner@hooklight.test",
        organization_id=organization_id,
        organization_name="Partner Andino",
        role=role,
        analysis_enabled=False,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def overview_fixture(principal):
    return {
        "partner": {"organization_id": principal.organization_id, "organization_name": principal.organization_name},
        "metrics": {
            "clients": 2, "active_clients": 1, "onboarding_clients": 1,
            "products": 3, "enabled_products": 2,
            "pending_authorizations": 1, "active_team_members": 2,
        },
        "clients": [], "team": [], "authorizations": [],
    }


def test_partner_overview_requires_partner_role_and_keeps_token_organization(monkeypatch):
    captured = {}

    def fake_overview(principal, portfolio_id=None):
        captured["organization_id"] = principal.organization_id
        return overview_fixture(principal)

    monkeypatch.setattr("app.main.partner_portfolio.overview", fake_overview)
    assert client.get("/v1/partner/overview").status_code == 401
    assert client.get("/v1/partner/overview", headers=auth_headers(role="analyst")).status_code == 403

    response = client.get("/v1/partner/overview", headers=auth_headers())
    assert response.status_code == 200
    assert captured["organization_id"] == "22222222-2222-4222-8222-222222222222"
    assert response.json()["metrics"]["clients"] == 2


def test_partner_analyst_cannot_mutate_but_manager_can_create_client(monkeypatch):
    payload = {
        "legal_name": "Cliente Uno SA", "industry": "Servicios", "size_band": "small",
        "contact_name": "Ana Cliente", "contact_email": "ana@example.com",
    }
    assert client.post("/v1/partner/organizations", headers=auth_headers(), json=payload).status_code == 403

    monkeypatch.setattr("app.main.create_partner_client", lambda principal, body: {
        "id": "33333333-3333-4333-8333-333333333333",
        "legal_name": body.legal_name,
        "onboarding_status": "draft",
        "organization_id": principal.organization_id,
    })
    response = client.post(
        "/v1/partner/organizations", headers=auth_headers(role="partner_manager"), json=payload,
    )
    assert response.status_code == 201
    assert response.json()["organization_id"] == "22222222-2222-4222-8222-222222222222"


def test_partner_manager_handles_onboarding_but_cannot_change_plan_directly(monkeypatch):
    captured = []
    monkeypatch.setattr("app.main.update_partner_onboarding", lambda _p, cid, body: captured.append((cid, body.status)) or {"status": body.status})
    headers = auth_headers(role="partner_manager")
    client_id = "33333333-3333-4333-8333-333333333333"

    assert client.patch(f"/v1/partner/organizations/{client_id}/onboarding", headers=headers, json={"status": "ready"}).status_code == 200
    assert client.put(f"/v1/partner/organizations/{client_id}/products", headers=headers, json={"product_code": "simulator", "status": "trial"}).status_code == 403
    assert len(captured) == 1
    assert client.post(f"/v1/partner/organizations/{client_id}/authorizations", headers=headers).status_code == 404


def test_partner_create_client_rejected_before_opening_database_in_production(monkeypatch):
    monkeypatch.setattr("app.partner_repository.is_local_environment", lambda: False)
    response = client.post(
        "/v1/partner/organizations", headers=auth_headers(role="partner_manager"),
        json={"legal_name": "Empresa de prueba", "industry": "Servicios", "size_band": "small",
              "contact_name": "Contacto de prueba", "contact_email": "contacto@example.com"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "En el servidor las empresas llegan por el formulario."


def test_partner_plan_request_rejects_analyst_and_requires_retry_key(monkeypatch):
    url = "/v1/partner/organizations/33333333-3333-4333-8333-333333333333/plan-requests"
    payload = {"product": "simulator", "request": "Ampliación de capacidad para Simulator"}
    assert client.post(url, headers=auth_headers(), json=payload).status_code == 403
    admin = auth_headers(role="partner_admin")
    assert client.post(url, headers=admin, json=payload).status_code == 422
    monkeypatch.setattr("app.main.partner_settings.request_plan", lambda _p, _id, body: {"id": body.idempotency_key})
    key = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert client.post(url, headers=admin, json={**payload, "idempotency_key": key}).json() == {"id": key}
    for product in ("guard", "verify", "academy"):
        assert client.post(url, headers=admin, json={**payload, "product": product, "idempotency_key": key}).status_code == 422


def test_only_partner_admin_can_assign_team_roles(monkeypatch):
    payload = {"email": "gestor@example.com", "display_name": "Gestor", "role": "partner_manager", "status": "active"}
    assert client.put("/v1/partner/team", headers=auth_headers(role="partner_manager"), json=payload).status_code == 403
    monkeypatch.setattr("app.main.upsert_partner_team_member", lambda _p, body: body.model_dump(mode="json"))
    response = client.put("/v1/partner/team", headers=auth_headers(role="partner_admin"), json=payload)
    assert response.status_code == 200
    assert response.json()["role"] == "partner_manager"


@pytest.mark.parametrize(
    "linked,signed,unused,expected",
    [(True, True, True, (True, False)), (True, True, False, (False, False)),
     (False, False, False, (False, True))],
    ids=["formulario-libre", "autorizacion-consumida", "comercial-sin-formulario"],
)
def test_partner_simulation_availability(monkeypatch, linked, signed, unused, expected):
    from app import institutional_receipts, partner_portfolio

    class Cursor:
        rows = []

        def execute(self, statement, params=()):
            self.rows = []
            if "institutional_request_id::text AS id" in statement:
                assert params == ("cliente",)
                assert "institutional_request_id IS NOT NULL" in statement
                self.rows = [{"id": "autorizacion"}] if linked else []
            elif "institutional_request_id::text AS authorization_id" in statement:
                assert params[0] == "cliente"
                self.rows = [{"authorization_id": "autorizacion" if linked else None}]
            elif "AS systems" in statement:
                assert linked and params == ("operativa", ["autorizacion"], ["autorizacion"])
                self.rows = [{"systems": [{"name": "Sistema de prueba"}]}]
            elif "organization_authorizations" in statement:
                assert signed and params == ("operativa", ["autorizacion"])
                assert "c.authorization_id=a.id" in statement
                assert "c.organization_id=a.organization_id" in statement
                self.rows = [{"available": unused}]

        def fetchall(self):
            return self.rows

        def fetchone(self):
            return self.rows[0] if self.rows else None

    @contextmanager
    def cursor(_principal):
        yield Cursor()

    @contextmanager
    def metrics_scope(_cursor, portfolio, operational):
        assert (portfolio, operational) == ("cartera", "operativa")
        yield

    monkeypatch.setattr(partner_portfolio, "resolve_portfolio", lambda p, _: p)
    monkeypatch.setattr(partner_portfolio, "_partner_cursor", cursor)
    monkeypatch.setattr(partner_portfolio, "_client_metrics_scope", metrics_scope)
    monkeypatch.setattr(partner_portfolio, "_client_results", lambda *_: {"campaigns": []})
    monkeypatch.setattr(partner_portfolio, "load_partner_overview", lambda *_, **__: {
        "clients": [{"operational_organization_id": "operativa"}], "authorizations": [],
    })
    monkeypatch.setattr(institutional_receipts, "archived_receipt_ids", lambda ids: set(ids) if signed else set())
    principal = SimpleNamespace(role="partner_admin", token_kind="user",
                                organization_id="cartera", organization_name="Cartera")
    result = partner_portfolio.detail(principal, "cliente")["client"]
    assert (result["can_start_simulation"], result["missing_signed_form"]) == expected
    assert result["authorized_systems"] == (["Sistema de prueba"] if linked else [])


@pytest.mark.parametrize("role", [
    "campaign_manager", "approver", "analyst", "partner_admin", "partner_manager", "partner_analyst",
])
def test_subscriber_directory_actions_require_platform_admin(role):
    base = "/v1/administration/entitlements"
    sid = "33333333-3333-4333-8333-333333333333"
    headers = auth_headers(role)
    for method, path, body in [
        ("GET", "/subscriber-usage", None),
        ("POST", "/subscriber-email-search", {"email": "prueba@example.test"}),
        ("GET", f"/subscribers/{sid}/history", None),
        ("POST", f"/subscribers/{sid}/notify-partner", None),
    ]:
        assert client.request(method, base + path, headers=headers, json=body).status_code == 403


def test_partner_migration_forces_isolation_and_cross_tenant_safe_relations():
    sql = (ROOT / "aplicacion" / "sql" / "schema" / "024_create_partner_client_management.sql").read_text(encoding="utf-8")
    for table in ("partner_clients", "partner_client_products", "partner_client_authorizations", "partner_team_members", "partner_audit_logs"):
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in sql
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in sql
        assert f"CREATE POLICY {table}_isolation" in sql
    assert sql.count("partner_organization_id = hooklight_current_organization_id()") >= 10
    assert "FOREIGN KEY (client_id, partner_organization_id)" in sql
    assert "partner_admin" in sql and "partner_manager" in sql and "partner_analyst" in sql
    assert "SECURITY DEFINER" in sql
    assert "hooklight_partner_provision_member" in sql
    assert "membership.user_id = requesting_user_id" in sql


def test_partner_repository_always_uses_runtime_rls_context():
    source = (ROOT / "aplicacion" / "servidor" / "api" / "app" / "partner_repository.py").read_text(encoding="utf-8")
    assert "SET LOCAL ROLE hooklight_rls_runtime" in source
    assert "set_config('hooklight.organization_id'" in source
    assert "partner_organization_id" in source


def test_partner_web_surface_is_operational_and_responsive():
    static = ROOT / "aplicacion" / "servidor" / "api" / "app" / "static"
    page = (static / "partner.html").read_text(encoding="utf-8")
    javascript = (static / "partner.js").read_text(encoding="utf-8")
    css = (static / "partner.css").read_text(encoding="utf-8")
    public_page = (ROOT / "aplicacion" / "web" / "soluciones" / "partner.html").read_text(encoding="utf-8")

    assert "Empresas" in page and "Autorizaciones" in page and "Equipo" in javascript
    assert "/v1/partner/overview" in javascript
    assert "/v1/partner/organizations" in javascript
    assert "/v1/partner/team" in javascript
    assert "@media (max-width:780px)" in css
    assert "[hidden] { display:none !important }" in css
    assert 'href="/partner/" data-partner-signin' in public_page
    assert "Prueba piloto" not in public_page
