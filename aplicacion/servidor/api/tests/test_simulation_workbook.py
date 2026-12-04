from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.auth import AuthPrincipal, require_platform_admin_access
from app.brand_catalog_repository import select_live_catalog_brand
from app.campaign_validator import validate_campaign
from app.main import app
from app.models import CampaignGenerationRequest, GeneratedCampaign, OrganizationContext, ParticipantContext
from app.prompt_builder import build_privacy_safe_prompt_payload
from app.simulation_workbook import SimulationWorkbookError, parse_brand_catalog, parse_company_systems


def workbook_bytes(*, authorization="Autorizado", duplicate=False, system=False):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Catálogo de marcas"
    sheet.append([
        "Organización / marca", "Sector", "Sitio web oficial",
        "Fuente pública utilizada", "Servicios digitales / contexto",
        "Autorización para simulaciones", "ID marca",
    ])
    sheet.append(["Banco Nación", "Bancario", "https://www.bna.com.ar/", "https://www.bna.com.ar/", "Canales digitales", authorization, str(uuid4())])
    if duplicate:
        sheet.append(["Banco Nacion", "Bancario", None, None, None, "Autorizado", str(uuid4())])
    systems = workbook.create_sheet("Sistemas por empresa")
    systems.append(["Empresa", "Sistema o marca", "Tipo", "Uso declarado", "Contexto local", "Rubro", "Contexto efectivo"])
    if system:
        systems.append(["Empresa de Prueba", "Banco Nación", "Producto comercial de uso interno", "Cobros", "Portal", "Bancario", "Portal de cobros"])
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_catalog_import_reads_authorized_brands_and_rejects_ambiguous_rows():
    brands = parse_brand_catalog(workbook_bytes())
    assert len(brands) == 1
    assert brands[0]["canonical_name"] == "Banco Nación"
    assert brands[0]["local_context"] == "Canales digitales"
    with pytest.raises(SimulationWorkbookError, match="no indica Autorizado"):
        parse_brand_catalog(workbook_bytes(authorization="Pendiente"))
    with pytest.raises(SimulationWorkbookError, match="duplicada"):
        parse_brand_catalog(workbook_bytes(duplicate=True))
    assert parse_company_systems(workbook_bytes()) == []
    assert parse_company_systems(workbook_bytes(system=True))[0]["company_name"] == "Empresa de Prueba"


def test_public_brand_context_reaches_ai_without_recipient_identity():
    request = CampaignGenerationRequest(
        organization=OrganizationContext(
            company_name="Empresa de Prueba", industry="Bancario",
            authorized_brand_names=["Banco Nación"],
            brand_contexts=[{"name": "Banco Nación", "sector": "Bancario", "context": "Canales digitales"}],
            system_names=["Banco Nación"],
        ),
        participant=ParticipantContext(first_name="Lucía", email="lucia@example.com", area="Administración"),
    )
    payload = build_privacy_safe_prompt_payload(request)
    assert payload["academic_brand_catalog_names"] == ["Banco Nación"]
    assert payload["relevant_public_brand_context"][0]["context"] == "Canales digitales"
    assert "lucia@example.com" not in str(payload)
    assert "Empresa de Prueba" not in str(payload)


def test_live_selects_one_catalog_brand_and_requires_it_in_the_email():
    brands = [
        {"name": "Banco Nación", "sector": "Bancario", "context": "Canales digitales"},
        {"name": "ARCA", "sector": "Tributario", "context": "Trámites digitales"},
    ]
    selected = select_live_catalog_brand("live-123", brands)
    assert selected == select_live_catalog_brand("live-123", list(reversed(brands)))
    request = CampaignGenerationRequest(
        organization=OrganizationContext(
            company_name="Empresa ficticia", industry="Organización ficticia de prueba",
            authorized_brand_names=[brand["name"] for brand in brands],
            brand_contexts=brands, preferred_brand_name=selected,
        ),
        participant=ParticipantContext(first_name="Persona", email="persona@example.com"),
    )
    payload = build_privacy_safe_prompt_payload(request)
    assert payload["selected_brand_context"]["name"] == selected
    campaign = GeneratedCampaign(
        scenario="Aviso educativo", subject="Aviso simulado", sender_name="Equipo de prueba",
        sender_email="no-reply@mg.hooklight.org",
        html_body="<html><body>Revisá el aviso {{TRACKING_LINK}}{{OPEN_PIXEL}}</body></html>",
        landing_html="<html><body>Capacitación</body></html>",
        risk_signals=["Remitente inesperado"], ethical_notes=["Simulación educativa"],
    )
    assert any("marca seleccionada" in warning for warning in validate_campaign(campaign, request).warnings)
    campaign.subject = f"Aviso de {selected}"
    assert not any("marca seleccionada" in warning for warning in validate_campaign(campaign, request).warnings)


def test_operator_can_preview_then_import_without_generating(monkeypatch):
    from app import main

    principal = AuthPrincipal(str(uuid4()), "admin@example.com", str(uuid4()), "Empresa de Prueba", "platform_admin", False)
    app.dependency_overrides[require_platform_admin_access] = lambda: principal
    monkeypatch.setattr(main, "import_brand_catalog", lambda actor, rows, systems: {
        "imported_brands": len(rows), "systems_for_organization": len(systems), "systems_needing_review": len(systems),
    })
    try:
        client = TestClient(app)
        headers = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
        content = workbook_bytes(system=True)
        preview = client.post("/v1/operator/brand-catalog/preview", content=content, headers=headers)
        imported = client.post("/v1/operator/brand-catalog/import", content=content, headers=headers)
        assert preview.status_code == 200
        assert preview.json()["authorized"] == 1
        assert preview.json()["systems_for_organization"] == 1
        assert imported.status_code == 200
        assert imported.json() == {"imported_brands": 1, "systems_for_organization": 1, "systems_needing_review": 1}
    finally:
        app.dependency_overrides.clear()
