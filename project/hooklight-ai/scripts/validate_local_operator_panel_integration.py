"""Validacion aislada del panel operativo. No activa workflows ni transporta correo."""

import atexit
import os
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


API_DIR = Path(__file__).resolve().parents[1] / "api"
sys.path.insert(0, str(API_DIR))

os.environ["HOOKLIGHT_ENVIRONMENT"] = os.environ.get("HOOKLIGHT_ENVIRONMENT") or "local"
os.environ["HOOKLIGHT_STRICT_STARTUP"] = "false"
os.environ["HOOKLIGHT_LOCAL_LOGIN_ENABLED"] = "true"
os.environ["HOOKLIGHT_TECHNICAL_TOKEN_ENABLED"] = "true"
os.environ["HOOKLIGHT_AI_PROVIDER"] = "none"
os.environ["HOOKLIGHT_AUTH_SIGNING_SECRET"] = (
    os.environ.get("HOOKLIGHT_AUTH_SIGNING_SECRET")
    or "operator-integration-test-signing-secret-64-bytes-long-only-local"
)
os.environ["HOOKLIGHT_OIDC_ISSUER"] = os.environ.get("HOOKLIGHT_OIDC_ISSUER") or "https://identity.example.test"
os.environ["HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT"] = (
    os.environ.get("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT") or "https://identity.example.test/authorize"
)
os.environ["HOOKLIGHT_OIDC_TOKEN_ENDPOINT"] = (
    os.environ.get("HOOKLIGHT_OIDC_TOKEN_ENDPOINT") or "https://identity.example.test/token"
)
os.environ["HOOKLIGHT_OIDC_USERINFO_ENDPOINT"] = (
    os.environ.get("HOOKLIGHT_OIDC_USERINFO_ENDPOINT") or "https://identity.example.test/userinfo"
)
os.environ["HOOKLIGHT_OIDC_CLIENT_ID"] = os.environ.get("HOOKLIGHT_OIDC_CLIENT_ID") or "hooklight-local-integration"
os.environ["HOOKLIGHT_OPERATOR_REDIRECT_URI"] = (
    os.environ.get("HOOKLIGHT_OPERATOR_REDIRECT_URI") or "http://127.0.0.1:8010/operator/"
)

import psycopg
import uvicorn

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.passwords import hash_password


DATABASE_URL = os.environ["HOOKLIGHT_DATABASE_URL"]
USER_ID = "11111111-1111-4111-8111-111111111111"
INTERNAL_ORG_ID = "22222222-2222-4222-8222-222222222222"
CLIENT_ORG_ID = "33333333-3333-4333-8333-333333333333"
INTAKE_ID = "44444444-4444-4444-8444-444444444444"
SYSTEM_ID = "55555555-5555-4555-8555-555555555555"
PERSON_ID = "66666666-6666-4666-8666-666666666666"
MAILBOX_ID = "77777777-7777-4777-8777-777777777777"
CAMPAIGN_ID = "operator-integration"
LOCAL_EMAIL = "operador@example.com"
LOCAL_PASSWORD = "operator-local-test-password"


class LocalResponse:
    def __init__(self, status_code, headers, content):
        self.status_code = status_code
        self.headers = headers
        self.content = content
        self.text = content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content)


class LocalHttpClient:
    def __init__(self, base_url):
        self.base_url = base_url

    def request(self, method, path, headers=None, json=None):
        body = None
        request_headers = dict(headers or {})
        if json is not None:
            body = globals()["json"].dumps(json).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        outbound = urllib.request.Request(
            f"{self.base_url}{path}", data=body, headers=request_headers, method=method,
        )
        try:
            with urllib.request.urlopen(outbound, timeout=10) as inbound:
                return LocalResponse(inbound.status, inbound.headers, inbound.read())
        except urllib.error.HTTPError as exc:
            return LocalResponse(exc.code, exc.headers, exc.read())

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)


def start_local_api():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    client = LocalHttpClient(f"http://127.0.0.1:{port}")
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            if client.get("/health").status_code == 200:
                return client, server, thread
        except OSError:
            pass
        time.sleep(0.05)
    server.should_exit = True
    thread.join(timeout=5)
    raise RuntimeError("Local API did not start")


def seed_database():
    start = date.today() + timedelta(days=1)
    end = start + timedelta(days=40)
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (INTERNAL_ORG_ID,))
            cursor.execute(
                "INSERT INTO organizations (id, name, industry) VALUES (%s::uuid, 'Hooklight Operaciones', 'seguridad') ON CONFLICT (id) DO NOTHING",
                (INTERNAL_ORG_ID,),
            )
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (CLIENT_ORG_ID,))
            cursor.execute(
                "INSERT INTO organizations (id, name, industry, corporate_domain) VALUES (%s::uuid, 'Cliente Integracion', 'tecnologia', 'cliente.example.com') ON CONFLICT (id) DO NOTHING",
                (CLIENT_ORG_ID,),
            )
            cursor.execute(
                """
                INSERT INTO app_users (
                  id, oidc_issuer, oidc_subject, email, display_name,
                  local_password_hash, local_password_changed_at
                ) VALUES (%s::uuid, 'hooklight-local', NULL, %s, 'Operador Hooklight', %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                  oidc_issuer = 'hooklight-local', oidc_subject = NULL, email = EXCLUDED.email,
                  local_password_hash = EXCLUDED.local_password_hash,
                  local_password_changed_at = NOW()
                """,
                (USER_ID, LOCAL_EMAIL, hash_password(LOCAL_PASSWORD)),
            )
            cursor.execute(
                """
                INSERT INTO organization_memberships (id, user_id, organization_id, role)
                VALUES ('88888888-8888-4888-8888-888888888888'::uuid, %s::uuid, %s::uuid, 'platform_admin')
                ON CONFLICT (user_id, organization_id) DO UPDATE SET role = 'platform_admin', is_active = TRUE
                """,
                (USER_ID, INTERNAL_ORG_ID),
            )
            cursor.execute(
                "INSERT INTO organization_entitlements (organization_id, email_analysis_enabled) VALUES (%s::uuid, FALSE) ON CONFLICT (organization_id) DO NOTHING",
                (CLIENT_ORG_ID,),
            )
            cursor.execute(
                """
                INSERT INTO organization_authorizations (
                  id, organization_id, authority_first_name, authority_last_name, authority_role,
                  authority_email, authorization_confirmed, authorized_scope, allowed_start_date,
                  allowed_end_date, authorized_brand_names, individual_detail_allowed
                ) VALUES (%s::uuid, %s::uuid, 'Responsable', 'Demo', 'Seguridad',
                  'responsable@cliente.example.com', TRUE, 'simulacion_controlada_de_phishing',
                  hooklight_campaign_window_start(%s), hooklight_campaign_window_end(%s),
                  'Sistema interno', FALSE)
                ON CONFLICT (id) DO UPDATE SET
                  allowed_start_date = EXCLUDED.allowed_start_date,
                  allowed_end_date = EXCLUDED.allowed_end_date,
                  authorization_confirmed = TRUE
                """,
                (INTAKE_ID, CLIENT_ORG_ID, start, end),
            )
            cursor.execute(
                """
                INSERT INTO intake_submissions (
                  id, organization_id, contact_name, contact_role, contact_email, payload,
                  processing_status, operator_review_status
                ) VALUES (%s::uuid, %s::uuid, 'Responsable Demo', 'Seguridad',
                  'responsable@cliente.example.com', '{}'::jsonb, 'completed', 'pending')
                ON CONFLICT (id) DO UPDATE SET
                  processing_status = 'completed',
                  operator_review_status = 'pending'
                """,
                (INTAKE_ID, CLIENT_ORG_ID),
            )
            cursor.execute(
                """
                INSERT INTO campaigns (
                  id, name, description, is_active, start_date, end_date, organization_id,
                  authorization_id, campaign_goal, difficulty, status, schedule_timezone
                ) VALUES (%s, 'Campana integracion operador', 'Validacion LOCAL', FALSE,
                  hooklight_campaign_window_start(%s), hooklight_campaign_window_end(%s),
                  %s::uuid, %s::uuid, 'validar flujo interno', 'media', 'draft',
                  'America/Argentina/Buenos_Aires')
                ON CONFLICT (id) DO UPDATE SET
                  start_date = EXCLUDED.start_date,
                  end_date = EXCLUDED.end_date,
                  is_active = FALSE,
                  status = 'draft',
                  activation_status = 'pending',
                  activation_approved_by = NULL,
                  activation_approved_at = NULL
                """,
                (CAMPAIGN_ID, start, end, CLIENT_ORG_ID, INTAKE_ID),
            )
            cursor.execute(
                """
                INSERT INTO company_systems (
                  id, organization_id, submitted_name, normalized_submitted_name, sector,
                  system_visibility, declared_usage, approval_status
                ) VALUES (%s::uuid, %s::uuid, 'Sistema interno', 'sistemainterno', 'tecnologia',
                  'custom_internal', 'Proceso autorizado', 'pending_review')
                ON CONFLICT (id) DO UPDATE SET approval_status = 'pending_review'
                """,
                (SYSTEM_ID, CLIENT_ORG_ID),
            )
            cursor.execute(
                """
                INSERT INTO participants (
                  id, name, email, consent, organization_id, first_name, last_name, area, role,
                  age_range, recipient_type, intake_submission_id
                ) VALUES (%s::uuid, 'Persona Demo', 'persona@cliente.example.com', TRUE,
                  %s::uuid, 'Persona', 'Demo', 'Administracion', 'Analista', '25-34',
                  'individual', %s::uuid)
                ON CONFLICT (organization_id, email) WHERE organization_id IS NOT NULL
                DO UPDATE SET
                  intake_submission_id = EXCLUDED.intake_submission_id, recipient_type = 'individual'
                """,
                (PERSON_ID, CLIENT_ORG_ID, INTAKE_ID),
            )
            cursor.execute(
                """
                INSERT INTO participants (
                  id, name, email, consent, organization_id, first_name, area, role,
                  recipient_type, shared_mailbox_label, shared_mailbox_usage_scope,
                  shared_mailbox_estimated_users, intake_submission_id
                ) VALUES (%s::uuid, 'Administracion', 'administracion@cliente.example.com', TRUE,
                  %s::uuid, 'Administracion', 'Administracion', 'Casilla compartida',
                  'shared_mailbox', 'Administracion', 'single_area', 4, %s::uuid)
                ON CONFLICT (organization_id, email) WHERE organization_id IS NOT NULL
                DO UPDATE SET
                  intake_submission_id = EXCLUDED.intake_submission_id,
                  recipient_type = 'shared_mailbox', shared_mailbox_label = 'Administracion',
                  shared_mailbox_usage_scope = 'single_area', shared_mailbox_estimated_users = 4
                """,
                (MAILBOX_ID, CLIENT_ORG_ID, INTAKE_ID),
            )


def cleanup_database():
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (CLIENT_ORG_ID,))
            cursor.execute("DELETE FROM events WHERE campaign_id = %s", (CAMPAIGN_ID,))
            cursor.execute("DELETE FROM campaign_deliveries WHERE campaign_id = %s", (CAMPAIGN_ID,))
            cursor.execute("DELETE FROM campaign_schedule_transitions WHERE campaign_id = %s", (CAMPAIGN_ID,))
            cursor.execute("DELETE FROM ai_campaign_drafts WHERE campaign_id = %s", (CAMPAIGN_ID,))
            cursor.execute("DELETE FROM security_audit_logs WHERE organization_id = %s::uuid", (CLIENT_ORG_ID,))
            cursor.execute("DELETE FROM approval_actions WHERE company_system_id = %s::uuid", (SYSTEM_ID,))
            cursor.execute("DELETE FROM approval_tokens WHERE company_system_id = %s::uuid", (SYSTEM_ID,))
            cursor.execute("DELETE FROM participants WHERE id IN (%s::uuid, %s::uuid)", (PERSON_ID, MAILBOX_ID))
            cursor.execute("DELETE FROM campaigns WHERE id = %s", (CAMPAIGN_ID,))
            cursor.execute("DELETE FROM company_systems WHERE id = %s::uuid", (SYSTEM_ID,))
            cursor.execute("DELETE FROM intake_submissions WHERE id = %s::uuid", (INTAKE_ID,))
            cursor.execute("DELETE FROM organization_authorizations WHERE id = %s::uuid", (INTAKE_ID,))
            cursor.execute("DELETE FROM organization_entitlements WHERE organization_id = %s::uuid", (CLIENT_ORG_ID,))
            cursor.execute("DELETE FROM organizations WHERE id = %s::uuid", (CLIENT_ORG_ID,))
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (INTERNAL_ORG_ID,))
            cursor.execute("DELETE FROM security_audit_logs WHERE organization_id = %s::uuid", (INTERNAL_ORG_ID,))
            cursor.execute("DELETE FROM organization_memberships WHERE user_id = %s::uuid", (USER_ID,))
            cursor.execute("DELETE FROM organization_entitlements WHERE organization_id = %s::uuid", (INTERNAL_ORG_ID,))
            cursor.execute("DELETE FROM app_users WHERE id = %s::uuid", (USER_ID,))
            cursor.execute("DELETE FROM organizations WHERE id = %s::uuid", (INTERNAL_ORG_ID,))


def request(client, method, path, token, **kwargs):
    response = client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
    assert response.status_code < 400, f"{method} {path}: {response.status_code} {response.text}"
    return response


def main():
    cleanup_database()
    atexit.register(cleanup_database)
    seed_database()
    client, server, server_thread = start_local_api()
    login = client.request("POST", "/v1/auth/local-login", json={"email": LOCAL_EMAIL, "password": LOCAL_PASSWORD})
    assert login.status_code == 200, f"local login: {login.status_code} {login.text}"
    initial_token = login.json()["access_token"]
    technical = Membership(USER_ID, LOCAL_EMAIL, INTERNAL_ORG_ID, "Hooklight Operaciones", "platform_admin", False)
    technical_token = issue_access_token(technical, lifetime=60, token_kind="technical")
    assert request(client, "GET", "/v1/auth/me", technical_token).json()["role"] == "platform_admin"
    organizations = request(client, "GET", "/v1/auth/organizations", initial_token).json()["organizations"]
    assert {item["organization_id"] for item in organizations} >= {INTERNAL_ORG_ID, CLIENT_ORG_ID}
    switched = request(
        client, "POST", "/v1/auth/organization", initial_token,
        json={"organization_id": CLIENT_ORG_ID},
    ).json()
    token = switched["access_token"]

    overview = request(client, "GET", "/v1/operator/overview", token).json()
    assert overview["organization"]["id"] == CLIENT_ORG_ID
    assert overview["counts"]["individual_count"] == 1
    assert overview["counts"]["shared_count"] == 1

    hidden = request(client, "GET", f"/v1/operator/intakes/{INTAKE_ID}/recipients", token).json()
    individual = next(item for item in hidden["recipients"] if item["recipient_type"] == "individual")
    mailbox = next(item for item in hidden["recipients"] if item["recipient_type"] == "shared_mailbox")
    assert individual["email"] is None
    assert mailbox["email"] == "administracion@cliente.example.com"

    cross_org = client.get(f"/v1/operator/intakes/{INTAKE_ID}", headers={"Authorization": f"Bearer {initial_token}"})
    assert cross_org.status_code == 404

    request(client, "POST", f"/v1/operator/intakes/{INTAKE_ID}/review", token, json={"action": "approved"})
    request(client, "POST", f"/v1/operator/systems/{SYSTEM_ID}/review", token, json={"action": "approved"})
    generated = request(client, "POST", f"/v1/operator/campaigns/{CAMPAIGN_ID}/drafts/generate", token).json()
    assert generated["generated_variants"] == 8
    assert generated["execution_enabled"] is False
    drafts = request(client, "GET", f"/v1/operator/campaigns/{CAMPAIGN_ID}/drafts", token).json()["items"]
    assert len(drafts) == 8
    approved = request(
        client, "POST", f"/v1/operator/campaigns/{CAMPAIGN_ID}/drafts/review", token,
        json={"draft_ids": [item["id"] for item in drafts], "action": "approved"},
    ).json()
    assert approved["campaign_ready"] is True

    preview = request(
        client, "POST", f"/v1/operator/campaigns/{CAMPAIGN_ID}/schedule/preview", token,
        json={"emails_per_participant": 4},
    ).json()
    assert preview["scheduled_email_count"] == 8 and preview["execution_enabled"] is False
    committed = request(
        client, "POST", f"/v1/operator/campaigns/{CAMPAIGN_ID}/schedule/confirm", token,
        json={"emails_per_participant": 4},
    ).json()
    assert committed["persisted_delivery_count"] == 8 and committed["execution_enabled"] is False

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (CLIENT_ORG_ID,))
            try:
                cursor.execute("UPDATE campaigns SET is_active = TRUE WHERE id = %s", (CAMPAIGN_ID,))
            except psycopg.Error:
                connection.rollback()
            else:
                raise AssertionError("PostgreSQL accepted activation without human approval")

    activation = request(
        client, "POST", f"/v1/operator/campaigns/{CAMPAIGN_ID}/activate", token,
        json={"confirmation": "ACTIVAR", "notes": "Validacion LOCAL"},
    ).json()
    assert activation["activation_status"] == "authorized"

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (CLIENT_ORG_ID,))
            cursor.execute(
                "SELECT id, participant_id FROM campaign_deliveries WHERE campaign_id = %s ORDER BY scheduled_for LIMIT 2",
                (CAMPAIGN_ID,),
            )
            first, second = cursor.fetchall()
            cursor.execute("UPDATE campaign_deliveries SET status='sent', sent_at=NOW() WHERE id=%s", (first[0],))
            cursor.execute("UPDATE campaign_deliveries SET status='failed', failure_reason='local synthetic bounce' WHERE id=%s", (second[0],))
            cursor.execute(
                "INSERT INTO events (user_id,campaign_id,delivery_id,event_type,event_time) VALUES (%s,%s,%s,'sent',NOW()),(%s,%s,%s,'open',NOW()),(%s,%s,%s,'click',NOW()),(%s,%s,%s,'bounce',NOW())",
                (first[1], CAMPAIGN_ID, first[0], first[1], CAMPAIGN_ID, first[0], first[1], CAMPAIGN_ID, first[0], second[1], CAMPAIGN_ID, second[0]),
            )
            cursor.execute(
                "UPDATE campaigns SET results_close_at=NOW()-INTERVAL '1 minute', results_closed_at=NOW(), status='completed', tracking_status='closed', is_active=FALSE WHERE id=%s",
                (CAMPAIGN_ID,),
            )

    monitoring = request(client, "GET", f"/v1/operator/campaigns/{CAMPAIGN_ID}/monitoring", token).json()
    event_counts = {item["event_type"]: item["events"] for item in monitoring["events"]}
    assert event_counts == {"bounce": 1, "click": 1, "open": 1, "sent": 1}
    assert {item["recipient_type"] for item in monitoring["recipient_metrics"]} == {"individual", "shared_mailbox"}
    report = request(client, "GET", f"/v1/operator/campaigns/{CAMPAIGN_ID}/report.pdf", token)
    assert report.headers["content-type"].startswith("application/pdf") and report.content.startswith(b"%PDF")
    audit = request(client, "GET", "/v1/operator/audit", token).json()["items"]
    assert len(audit) >= 5

    server.should_exit = True
    server_thread.join(timeout=5)
    print("operator organizations: 2")
    print("recipients: 1 individual + 1 shared mailbox")
    print("drafts and planned deliveries: 8 + 8")
    print("events: sent=1 open=1 click=1 bounce=1")
    print("external email deliveries: 0")
    print("operator audit entries: >=5")
    cleanup_database()
    atexit.unregister(cleanup_database)


if __name__ == "__main__":
    main()
