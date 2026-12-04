import base64
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.final_report import CampaignFinalReportData
from app.models import IntakeSubmissionResponse
from app.pdf_documents import build_authorization_receipt


client = TestClient(app)
STATIC_DIR = Path(__file__).resolve().parents[2] / "app" / "static"


def test_chrome_extension_cors_preflight_is_allowed():
    response = client.options(
        "/v1/emails/analyze",
        headers={
            "Origin": "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    assert "access-control-allow-private-network" not in response.headers


def test_unknown_chrome_extension_origin_is_rejected():
    response = client.options(
        "/v1/emails/analyze",
        headers={
            "Origin": "chrome-extension://bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert response.status_code == 400


def auth_headers(*, analysis_enabled=True, role="analyst"):
    membership = Membership(
        user_id=str(uuid4()),
        email="analista@hooklight.test",
        organization_id=str(uuid4()),
        organization_name="Empresa Demo",
        role=role,
        analysis_enabled=analysis_enabled,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


def campaign_request():
    return {
        "organization": {
            "company_name": "Empresa Demo",
            "industry": "tecnologia",
            "corporate_domain": "empresa.test",
            "authorized_brand_names": [],
        },
        "participant": {
            "first_name": "Ana",
            "last_name": "Prueba",
            "email": "ana@example.com",
            "area": "Administracion",
            "role": "Analista",
        },
        "campaign": {"campaign_goal": "medir validacion de enlaces", "difficulty": "media"},
    }


def intake_request():
    start_date = date.today() + timedelta(days=2)
    end_date = start_date + timedelta(days=7)
    return {
        "organization_name": "Empresa Demo",
        "organization_sector": "tecnologia",
        "organization_domain": "empresa.com",
        "email_setup_type": "corporate_domain",
        "recipient_mode": "individual",
        "organization_country": "Argentina",
        "organization_province": "Mendoza",
        "organization_department": "Capital",
        "contact_name": "Responsable Demo",
        "contact_role": "Seguridad",
        "contact_email": "responsable@example.com",
        "participant_source": "manual",
        "allowed_start_date": start_date.isoformat(),
        "allowed_end_date": end_date.isoformat(),
        "participants": [{
            "first_name": "Ana",
            "last_name": "Prueba",
            "email": "ana@empresa.com",
            "area": "Administracion",
            "role": "Analista",
            "age": "26-35",
            "location": "Mendoza",
        }],
        "campaign_goal": "piloto controlado",
        "campaign_difficulty": "media",
        "authorization_confirmed": True,
        "participants_informed": True,
        "detailed_information_opened": True,
        "information_acknowledged": True,
        "accepts_no_real_credentials": True,
        "accepts_educational_use": True,
        "accepts_aggregate_reporting": True,
        "accepts_data_minimization": True,
        "systems": [{
            "name": "Sistema interno de prueba",
            "sector": "tecnologia",
            "declared_usage": "pruebas internas autorizadas",
            "visibility": "custom_internal",
        }],
    }


class FakeResponse:
    def __init__(self, payload=None, status=200):
        self.status = status
        self.payload = payload or {}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_health_and_static_intake_assets_are_available():
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "service": "hooklight-ia"}
    assert client.get("/intake/").status_code == 200
    assert client.get("/intake/intake.css").status_code == 200
    assert client.get("/intake/intake.js").status_code == 200
    assert client.get("/intake/documento_informativo_previo_hooklight.pdf").status_code == 200
    assert client.get("/intake/plantilla-participantes.xlsx").status_code == 200
    terms = client.get("/intake/terminos").text
    assert "72 horas después del último correo" in terms
    assert "aperturas y los clics" in terms


def test_readiness_never_exposes_configuration_values():
    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert set(response.json()["checks"].values()) <= {"ok", "missing_or_invalid"}
    assert "test-only-signing-secret" not in response.text
    assert "HOOKLIGHT_DATABASE_URL" not in response.text


def test_participant_template_is_parsed():
    workbook = load_workbook(STATIC_DIR / "plantilla_participantes_hooklight.xlsx")
    sheet = workbook["Participantes"]
    values = ["Ana", "Prueba", "ana@example.com", "Administracion", "Analista", "26-35", "Mendoza"]
    for column, value in enumerate(values, start=1):
        sheet.cell(row=6, column=column, value=value)
    stream = BytesIO()
    workbook.save(stream)
    content = stream.getvalue()
    response = client.post(
        "/intake/participants/parse",
        content=content,
        headers={"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] is True
    assert body["count"] >= 1
    assert body["participants"][0]["email"]


def test_participant_parser_rejects_wrong_media_type():
    response = client.post(
        "/intake/participants/parse",
        content=b"not-an-xlsx",
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 200
    assert response.json()["accepted"] is False


def test_public_brand_logos_are_local_png_assets():
    response=client.get('/intake/brand-logos/manifest.json')
    assert response.status_code==200
    manifest=response.json()
    assert manifest and response.headers['cache-control']=='no-cache'
    image=client.get('/intake/brand-logos/'+manifest['arca']['file'])
    assert image.status_code==200 and image.headers['content-type']=='image/png'
    assert image.content.startswith(b'\x89PNG\r\n\x1a\n')


@pytest.mark.parametrize('filename',['main.py','unknown.png','asset.svg','manifest.tmp','a'*20+'.png'])
def test_brand_logo_route_does_not_expose_other_files(filename):
    assert client.get('/intake/brand-logos/'+filename).status_code==404


def test_intake_validation_rejects_missing_authorization():
    payload = intake_request()
    payload["authorization_confirmed"] = False
    response = client.post("/intake/submissions", json=payload)
    assert response.status_code == 422


def test_intake_validation_rejects_an_end_date_before_start_date():
    payload = intake_request()
    payload["allowed_end_date"] = (date.today()).isoformat()
    response = client.post("/intake/submissions", json=payload)
    assert response.status_code == 422


def test_intake_accepts_shared_mailboxes_without_individual_participants(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_URL", "https://n8n.invalid/webhook/intake")
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setattr(
        "app.institutional_requests.receive_request",
        lambda saved,key,*_tokens: {'id':str(key),'replayed':False,'receipt':b'%PDF-1.4 fixture'},
    )
    payload = intake_request()
    payload.update({
        "organization_domain": None,
        "organization_domains": [],
        "email_setup_type": "external_service",
        "recipient_mode": "shared",
        "participants": [],
        "shared_mailboxes": [{
            "label": "Administracion",
            "email": "administracion@example.com",
            "usage_scope": "organization",
            "area": "Administracion y finanzas",
            "estimated_users": 3,
            "location": "Mendoza",
        }],
    })

    response = client.post("/intake/submissions", json=payload)

    assert response.status_code == 200
    assert response.json()["accepted"] is True


def test_intake_mixed_mode_requires_people_and_shared_mailboxes():
    payload = intake_request()
    payload.update({
        "organization_domains": ["empresa.example.com"],
        "email_setup_type": "mixed",
        "recipient_mode": "mixed",
        "shared_mailboxes": [],
    })

    response = client.post("/intake/submissions", json=payload)

    assert response.status_code == 422


def test_intake_rejects_duplicate_with_both_recipient_positions():
    payload = intake_request()
    payload.update(recipient_mode="mixed", shared_mailboxes=[{
        "label": "Administracion", "email": "ANA@empresa.com", "area": "Administracion", "estimated_users": 2,
    }])
    response = client.post('/intake/submissions',json=payload)
    assert response.status_code == 422
    message = response.json()['detail'][0]['msg']
    assert 'ana@empresa.com' in message
    assert 'persona 1' in message and 'casilla compartida 1' in message


def test_intake_rejects_external_address_when_only_corporate_domain_is_selected():
    payload = intake_request()
    payload["participants"][0]["email"] = "ana@gmail.com"

    response = client.post("/intake/submissions", json=payload)

    assert response.status_code == 422
    assert "dominios propios autorizados" in response.text


def test_intake_mixed_origin_requires_corporate_and_external_addresses():
    payload = intake_request()
    payload["email_setup_type"] = "mixed"

    response = client.post("/intake/submissions", json=payload)

    assert response.status_code == 422
    assert "ambos orígenes" in response.text


def test_intake_accepts_corporate_and_external_addresses_together(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_URL", "https://n8n.invalid/webhook/intake")
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setattr(
        "app.institutional_requests.receive_request",
        lambda saved,key,*_tokens: {'id':str(key),'replayed':False,'receipt':b'%PDF-1.4 fixture'},
    )
    payload = intake_request()
    payload["email_setup_type"] = "mixed"
    payload["participants"].append({
        "first_name": "Beatriz",
        "last_name": "Externa",
        "email": "beatriz@gmail.com",
        "area": "Ventas",
        "role": "Analista",
        "age": "26-35",
        "location": "Mendoza",
    })

    response = client.post("/intake/submissions", json=payload)

    assert response.status_code == 200
    assert response.json()["accepted"] is True


def test_intake_submission_receives_pending_request_and_returns_receipt(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_URL", "https://n8n.invalid/webhook/intake")
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_SECRET", "test-secret")
    persisted_payload = []
    def fake_receive(saved,key,*_tokens):
        persisted_payload.append(saved)
        submission_id = str(uuid4())
        from app.pdf_documents import build_authorization_receipt
        return {'id':submission_id,'replayed':False,
                'receipt':build_authorization_receipt(saved,submission_id,include_roster=True)}

    monkeypatch.setattr("app.institutional_requests.receive_request", fake_receive)
    payload = intake_request()
    response = client.post("/intake/submissions", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] is True
    assert len(base64.b64decode(body["receipt_pdf_base64"])) > 500
    assert persisted_payload[0].allowed_start_date.isoformat() == payload["allowed_start_date"]
    assert persisted_payload[0].allowed_end_date.isoformat() == payload["allowed_end_date"]
    assert persisted_payload[0].email_setup_type == "corporate_domain"
    assert persisted_payload[0].recipient_mode == "individual"


def test_campaign_generation_and_batch_keep_safety_contract(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "none")
    single = client.post("/campaigns/generate", headers=auth_headers(role="campaign_manager"), json=campaign_request())
    assert single.status_code == 200
    campaign = single.json()
    assert campaign["requires_human_approval"] is True
    assert "{{TRACKING_LINK}}" in campaign["html_body"]
    assert "{{OPEN_PIXEL}}" in campaign["html_body"]
    assert campaign["generation_mode"] == "offline_fallback"

    batch = client.post("/campaigns/generate-batch", headers=auth_headers(role="campaign_manager"), json={"items": [campaign_request(), campaign_request()]})
    assert batch.status_code == 200
    assert batch.json()["generated_items"] == 2


def test_generation_from_row_is_deterministic(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "none")
    row = {
        "organization_name": "Empresa Demo",
        "organization_industry": "tecnologia",
        "campaign_id": "pilot-01",
        "first_name": "Ana",
        "email": "ANA@EXAMPLE.COM",
        "area": "Administracion",
        "role": "Analista",
    }
    first = client.post("/campaigns/generate-from-row", headers=auth_headers(role="campaign_manager"), json=row)
    second = client.post("/campaigns/generate-from-row", headers=auth_headers(role="campaign_manager"), json=row)
    assert first.status_code == 200
    assert first.json()["user_id"] == second.json()["user_id"]
    assert first.json()["email"] == "ana@example.com"
    assert first.json()["approval_status"] == "ready_for_batch_approval"


def test_generation_from_row_creates_four_distinct_safe_variants(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "none")
    row = {
        "organization_name": "Empresa Demo",
        "organization_industry": "tecnologia",
        "campaign_id": "pilot-variants-01",
        "first_name": "Ana",
        "email": "ANA@EXAMPLE.COM",
        "area": "Administracion",
        "role": "Analista",
    }

    response = client.post("/campaigns/generate-variants-from-row", headers=auth_headers(role="campaign_manager"), json=row)

    assert response.status_code == 200
    body = response.json()
    assert body["requested_variants"] == 4
    assert body["generated_variants"] == 4
    assert body["requires_human_approval"] is True
    variants = body["variants"]
    assert [variant["variant_number"] for variant in variants] == [1, 2, 3, 4]
    assert len({variant["campaign"]["subject"] for variant in variants}) == 4
    assert len({variant["campaign"]["scenario"] for variant in variants}) == 4
    for variant in variants:
        campaign = variant["campaign"]
        assert campaign["generation_mode"] == "offline_fallback"
        assert campaign["requires_human_approval"] is True
        assert "{{TRACKING_LINK}}" in campaign["html_body"]
        assert "{{OPEN_PIXEL}}" in campaign["html_body"]


def test_generation_for_shared_mailbox_keeps_process_level_identity(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "none")
    row = {
        "organization_name": "Empresa Demo",
        "organization_industry": "comercio",
        "campaign_id": "pilot-shared-01",
        "first_name": "Administracion",
        "email": "administracion@example.com",
        "area": "Administracion y finanzas",
        "role": "Casilla compartida",
        "recipient_type": "shared_mailbox",
        "shared_mailbox_label": "Administracion",
        "shared_mailbox_usage_scope": "multiple_areas",
        "shared_mailbox_estimated_users": 4,
    }

    response = client.post("/campaigns/generate-variants-from-row", headers=auth_headers(role="campaign_manager"), json=row)

    assert response.status_code == 200
    variants = response.json()["variants"]
    assert len(variants) == 4
    assert {variant["recipient_type"] for variant in variants} == {"shared_mailbox"}
    assert {variant["recipient_label"] for variant in variants} == {"Administracion"}
    assert {variant["shared_mailbox_usage_scope"] for variant in variants} == {"multiple_areas"}
    for variant in variants:
        html = variant["campaign"]["html_body"]
        assert "Hola equipo de Administracion" in html
        assert "Hola Administracion," not in html
        assert "contextualizacion por casilla y proceso" in variant["campaign"]["risk_signals"]


def test_local_mailpit_transport_is_explicit_and_never_external(monkeypatch):
    captured_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert host == "mailpit"
            assert port == 1025
            assert timeout == 10

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def send_message(self, message, *, from_addr, to_addrs):
            captured_messages.append((message, from_addr, to_addrs))

    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_EMAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("HOOKLIGHT_MAILPIT_HOST", "mailpit")
    monkeypatch.setenv("HOOKLIGHT_MAILPIT_PORT", "1025")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_TRANSPORT_TOKEN", "test-local-transport-token")
    monkeypatch.setattr("app.email_transport.smtplib.SMTP", FakeSMTP)
    payload = {
        "delivery_id": "33333333-3333-4333-8333-333333333333",
        "to_email": "participant@example.com",
        "subject": "Captura segura LOCAL",
        "html_body": "<html><body>Prueba Mailpit</body></html>",
    }

    unauthorized = client.post("/internal/local-email-capture", json=payload)
    response = client.post(
        "/internal/local-email-capture",
        json=payload,
        headers={"X-Hooklight-Local-Transport-Token": "test-local-transport-token"},
    )

    assert unauthorized.status_code == 401
    assert response.status_code == 200
    assert response.json()["captured"] is True
    assert response.json()["transport"] == "mailpit"
    assert response.json()["external_delivery"] is False
    assert len(captured_messages) == 1
    message, from_addr, to_addrs = captured_messages[0]
    assert message["X-Hooklight-Transport"] == "mailpit-local-capture"
    assert from_addr == "no-reply@local.hooklight.test"
    assert to_addrs == [payload["to_email"]]


def test_final_report_endpoint_returns_pdf_after_results_close(monkeypatch):
    now = datetime(2026, 8, 24, 18, 0, tzinfo=timezone.utc)
    report = CampaignFinalReportData(
        campaign_id="pilot-final-01", campaign_name="Piloto final", organization_name="Empresa Demo",
        authorized_start_at=now - timedelta(days=10), authorized_end_at=now - timedelta(days=4),
        results_close_at=now - timedelta(days=1), generated_at=now, participant_count=4,
        planned_deliveries=16, sent_deliveries=16, failed_deliveries=0,
        open_events=12, unique_openers=3, click_events=5, unique_clickers=2,
        individual_recipient_count=3, shared_mailbox_count=1,
    )
    monkeypatch.setattr("app.main.load_campaign_final_report", lambda *_args: report)

    response = client.post(
        "/v1/campaigns/pilot-final-01/final-report",
        headers=auth_headers(role="campaign_manager"),
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "hooklight-informe-final-pilot-final-01.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 1500


def test_email_analysis_scores_common_phishing_signals(monkeypatch):
    from app.models import GuardStatusResponse

    monkeypatch.setattr("app.main.load_guard_status", lambda *_args: GuardStatusResponse(available=True, permission_enabled=True, campaign_active=False))
    monkeypatch.setattr("app.main.save_guard_analysis", lambda *_args: None)
    response = client.post("/v1/emails/analyze", headers=auth_headers(), json={
        "sender": "soporte@seguridad-ejemplo.test",
        "subject": "Urgente: verificar ahora",
        "body": "Ingrese su password en http://192.0.2.10/login",
        "links": ["https://bit.ly/demo"],
        "attachments": ["factura.xlsm"],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["risk_level"] == "Critico"
    assert body["risk_score"] >= 75
    assert {reason["code"] for reason in body["reasons"]} >= {"urgent_language", "sensitive_request", "dangerous_attachment"}


def test_email_analysis_detects_action_link_and_trusted_identity(monkeypatch):
    from app.models import GuardStatusResponse

    monkeypatch.setattr("app.main.load_guard_status", lambda *_args: GuardStatusResponse(available=True, permission_enabled=True, campaign_active=False))
    monkeypatch.setattr("app.main.save_guard_analysis", lambda *_args: None)
    response = client.post("/v1/emails/analyze", headers=auth_headers(), json={
        "sender": "Mesa de Ayuda Interna <no-reply@mg.hooklight.org>",
        "subject": "Revision pendiente para Seguridad",
        "body": "Para continuar con el proceso operativo, revisa el aviso desde el siguiente enlace.",
        "links": ["https://n8n.hooklight.org/webhook/phishing-click"],
        "attachments": [],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["risk_level"] == "Medio"
    assert body["risk_score"] == 35
    assert {reason["code"] for reason in body["reasons"]} >= {"links_present", "action_link", "trusted_identity"}


def test_email_analysis_requires_login_and_post_campaign_enablement(monkeypatch):
    from app.models import GuardStatusResponse

    payload = {"sender": "demo@example.com", "subject": "Prueba", "body": "Contenido"}
    assert client.post("/v1/emails/analyze", json=payload).status_code == 401
    monkeypatch.setattr("app.main.load_guard_status", lambda *_args: GuardStatusResponse(
        available=False, permission_enabled=False, campaign_active=False,
        blocked_reason="Guard no está habilitado para esta cuenta u organización.",
    ))
    disabled = client.post("/v1/emails/analyze", headers=auth_headers(analysis_enabled=False), json=payload)
    assert disabled.status_code == 403
    assert "no está habilitado" in disabled.json()["detail"]


def test_auth_config_exposes_only_public_browser_values():
    response = client.get("/v1/auth/config")
    assert response.status_code == 200
    assert response.json() == {
        "authorization_endpoint": "https://identity.example.test/authorize",
        "client_id": "hooklight-extension-test",
        "scope": "openid email profile",
        "operator_redirect_uri": "https://operator.example.test/operator/",
        "partner_redirect_uri": None,
    }
    assert "secret" not in response.text.lower()


def test_local_auth_capabilities_are_explicit_and_do_not_expose_secrets(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_LOGIN_ENABLED", "true")
    monkeypatch.setenv("HOOKLIGHT_TECHNICAL_TOKEN_ENABLED", "true")

    response = client.get("/v1/auth/capabilities")

    assert response.status_code == 200
    assert response.json() == {
        "environment": "local",
        "oidc_enabled": False,
        "local_login_enabled": True,
        "technical_token_enabled": True,
        "operator_password_login_enabled": True,
        "operator_password_recovery_enabled": True,
        "operator_identity_provider": None,
        "partner_password_login_enabled": True,
        "partner_password_recovery_enabled": True,
        "partner_oidc_enabled": False,
    }
    assert "secret" not in response.text.lower()


def test_local_login_issues_a_short_operator_token(monkeypatch):
    membership = Membership(
        user_id=str(uuid4()), email="admin@example.com", organization_id=str(uuid4()),
        organization_name="Hooklight", role="platform_admin", analysis_enabled=False,
    )
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_LOGIN_ENABLED", "true")
    monkeypatch.setattr("app.auth.find_local_membership", lambda **_kwargs: membership)

    response = client.post("/v1/auth/local-login", json={
        "email": membership.email,
        "password": "local-password-long-enough",
    })

    assert response.status_code == 200
    body = response.json()
    assert body["user"]["role"] == "platform_admin"
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["organization_name"] == "Hooklight"


def test_local_login_and_technical_token_fail_closed_outside_local(monkeypatch):
    membership = Membership(
        user_id=str(uuid4()), email="admin@example.com", organization_id=str(uuid4()),
        organization_name="Hooklight", role="platform_admin", analysis_enabled=False,
    )
    technical_token = issue_access_token(membership, lifetime=300, token_kind="technical")
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_LOGIN_ENABLED", "true")
    monkeypatch.setenv("HOOKLIGHT_TECHNICAL_TOKEN_ENABLED", "true")
    monkeypatch.setattr("app.auth.find_local_membership", lambda **_kwargs: pytest.fail("repository must not be called"))

    login = client.post("/v1/auth/local-login", json={
        "email": membership.email,
        "password": "local-password-long-enough",
    })
    technical = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {technical_token}"})

    assert login.status_code == 404
    assert technical.status_code == 401
    assert "solo están disponibles en LOCAL" in technical.json()["detail"]


def test_oidc_exchange_issues_short_hooklight_token(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    membership = Membership(
        user_id=str(uuid4()),
        email="persona@example.com",
        organization_id=str(uuid4()),
        organization_name="Empresa Demo",
        role="member",
        analysis_enabled=True,
    )
    monkeypatch.setattr("app.auth._post_form_json", lambda *_args, **_kwargs: {"access_token": "provider-token"})
    monkeypatch.setattr(
        "app.auth._get_json",
        lambda *_args, **_kwargs: {"sub": "provider-user-1", "email": membership.email, "email_verified": True},
    )
    monkeypatch.setattr("app.auth.find_active_membership", lambda **_kwargs: membership)

    response = client.post("/v1/auth/exchange", json={
        "code": "authorization-code",
        "code_verifier": "a" * 64,
        "redirect_uri": "https://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.chromiumapp.org/oidc",
    })
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer"
    assert 60 <= body["expires_in"] <= 900
    assert body["user"]["organization_id"] == membership.organization_id
    assert body["user"]["analysis_enabled"] is True
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == membership.email


def test_approval_confirmation_forwards_valid_decision(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    monkeypatch.setenv("HOOKLIGHT_APPROVAL_WEBHOOK_URL", "https://n8n.invalid/webhook/approval")
    monkeypatch.setenv("HOOKLIGHT_APPROVAL_WEBHOOK_SECRET", "test-secret")
    monkeypatch.setattr(
        "app.intake_service.urllib.request.urlopen",
        lambda *_args, **_kwargs: FakeResponse({"accepted": True, "message": "Decision registrada"}),
    )
    response = client.post("/reviews/confirm", json={"token": str(uuid4()), "action": "approved"})
    assert response.status_code == 200
    assert response.json()["accepted"] is True


def test_public_brands_match_is_rate_limited():
    payload = {"submitted_name": "Marca Prueba"}
    codes = [client.post("/brands/match", json=payload).status_code for _ in range(40)]
    # Below the limit the endpoint answers normally; beyond it, requests are throttled.
    assert 200 in codes
    assert 429 in codes


def test_public_intake_submission_is_rate_limited():
    payload = intake_request()
    codes = [client.post("/intake/submissions", json=payload).status_code for _ in range(14)]
    # The orchestration target is unreachable in tests (503), but once the limit is
    # exceeded the request is rejected before reaching the handler (429).
    assert 429 in codes


def test_public_participants_parse_is_rate_limited():
    headers = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
    codes = [
        client.post("/intake/participants/parse", content=b"x", headers=headers).status_code
        for _ in range(20)
    ]
    assert 429 in codes
