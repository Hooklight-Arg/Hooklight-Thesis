"""End-to-end LOCAL-safe QA through the public API and the real n8n workflow.

The script reuses existing app users, creates no administrator and emits no
technical token. Short-lived ordinary user sessions exist only in memory.
Every record created by this script is tied to one QA organization and removed
in the final cleanup block. Existing organizations and campaigns are untouched.
"""

import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID, uuid4


API_ROOT = Path(__file__).resolve().parents[1] / "api"
for import_root in (API_ROOT, Path("/app")):
    if import_root.exists() and str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from app.auth import issue_access_token
from app.auth_repository import Membership


API_BASE = os.getenv("HOOKLIGHT_QA_API_BASE", "http://127.0.0.1:8010").rstrip("/")
MAILPIT_BASE = os.getenv("HOOKLIGHT_QA_MAILPIT_BASE", "http://mailpit:8025").rstrip("/")


def main() -> None:
    _require_safe_runtime()
    before_database_counts = _database_counts()
    before_mail_ids = _mailpit_ids()
    created_mail_ids: set[str] = set()
    organization_id: str | None = None
    membership_ids: list[str] = []
    retained_for_visual = False

    try:
        payload = _intake_payload()
        intake = _request_json("POST", "/intake/submissions", payload)
        submission_id = str(intake["submission_id"])
        organization_id, organization_name = _load_qa_organization(submission_id)
        manager_user_id, approver_user_id = _existing_user_ids()
        membership_ids = _create_qa_memberships(
            organization_id,
            manager_user_id=manager_user_id,
            approver_user_id=approver_user_id,
        )
        manager_token = _user_token(manager_user_id, organization_id, organization_name, "campaign_manager")
        approver_token = _user_token(approver_user_id, organization_id, organization_name, "approver")
        campaign_id = f"intake-{submission_id}"

        _request_json(
            "POST",
            f"/v1/operator/intakes/{submission_id}/review",
            {"action": "approved", "notes": "QA local_safe revisada."},
            approver_token,
        )
        intake_detail = _request_json("GET", f"/v1/operator/intakes/{submission_id}", token=manager_token)
        for system in intake_detail["systems"]:
            _request_json(
                "POST",
                f"/v1/operator/systems/{system['id']}/review",
                {
                    "action": "approved",
                    "effective_context": system["declared_usage"],
                    "notes": "Contexto QA autorizado.",
                },
                approver_token,
            )

        generated = _request_json(
            "POST",
            f"/v1/operator/campaigns/{campaign_id}/drafts/generate",
            token=manager_token,
            timeout=90,
        )
        assert generated["orchestrated_by"] == "n8n"
        assert generated["generation_modes_used"]
        drafts = _request_json("GET", f"/v1/operator/campaigns/{campaign_id}/drafts", token=manager_token)["items"]
        assert len(drafts) == 4
        _request_json(
            "POST",
            f"/v1/operator/campaigns/{campaign_id}/drafts/review",
            {
                "draft_ids": [draft["id"] for draft in drafts],
                "action": "approved",
                "notes": "Lote QA revisado visualmente.",
            },
            approver_token,
        )

        schedule = _request_json(
            "POST",
            f"/v1/operator/campaigns/{campaign_id}/schedule/confirm",
            {"emails_per_participant": 1, "randomization_seed": "qa-local-safe-n8n", "local_quick_demo": True},
            manager_token,
        )
        assert schedule["execution_enabled"] is False
        assert schedule["persisted_delivery_count"] == 1, schedule

        activation = _request_json(
            "POST",
            f"/v1/operator/campaigns/{campaign_id}/activate",
            {"confirmation": "ACTIVAR", "notes": "Activacion QA local_safe con Mailpit."},
            approver_token,
            timeout=60,
        )
        assert activation["orchestrated_by"] == "n8n"
        assert activation["transport"] == "mailpit"
        assert activation["local_delivery"] == "idle", "Future schedule must not send on activation"

        created_mail_ids = _wait_for_new_mail(before_mail_ids, payload["shared_mailboxes"][0]["email"])
        assert len(created_mail_ids) == 1
        message = _mailpit_message(next(iter(created_mail_ids)))
        html = str(message.get("HTML") or "")
        assert "{{OPEN_PIXEL}}" not in html and "{{TRACKING_LINK}}" not in html
        assert "http://127.0.0.1:8010/track/local/" in html
        assert "https://" not in html

        if "--retain-for-visual" in sys.argv:
            manifest = {"organization_id": organization_id, "campaign_id": campaign_id,
                        "membership_ids": membership_ids, "mailpit_ids": sorted(created_mail_ids),
                        "recipient": payload["shared_mailboxes"][0]["email"]}
            Path('/tmp/hooklight-visual-mailpit.json').write_text(json.dumps(manifest), encoding='utf-8')
            retained_for_visual = True
            print("READY_FOR_VISUAL " + json.dumps(manifest), flush=True)
            return

        open_url = _extract_url(html, r'src="([^"]+/open\.gif\?sig=[^"]+)"')
        click_url = _extract_url(html, r'href="([^"]+/click\?sig=[^"]+)"')
        _request_bytes(open_url)
        click_page = _request_bytes(click_url).decode("utf-8")
        assert "Esta vez, fue" in click_page

        monitoring = _request_json(
            "GET",
            f"/v1/operator/campaigns/{campaign_id}/monitoring",
            token=manager_token,
        )
        assert {item["event_type"] for item in monitoring["events"]} >= {"sent", "open", "click"}
        assert monitoring["recipient_metrics"][0]["recipient_type"] == "shared_mailbox"

        closed = _request_json(
            "POST",
            f"/v1/operator/campaigns/{campaign_id}/close-results",
            {
                "confirmation": "CERRAR_RESULTADOS",
                "reason": "Circuito QA local_safe completado y revisado correctamente.",
            },
            approver_token,
        )
        assert closed["status"] == "completed"
        report = _request_bytes(
            f"{API_BASE}/v1/operator/campaigns/{campaign_id}/report.pdf",
            token=manager_token,
        )
        assert report.startswith(b"%PDF") and len(report) > 1_000

        print("LOCAL_SAFE_N8N_CIRCUIT_OK")
        print(f"generation_modes={','.join(generated['generation_modes_used'])}")
        print("intake=1 shared_mailbox=1 drafts=4 deliveries=1 mailpit=1 open=1 click=1 pdf=ok")
    finally:
        if not retained_for_visual:
            created_mail_ids.update(mid for mid in (_mailpit_ids() - before_mail_ids) if _is_qa_message(mid, payload["shared_mailboxes"][0]["email"]))
            for message_id in created_mail_ids:
                _delete_mailpit_message(message_id)
            if organization_id:
                _cleanup_qa_organization(organization_id, membership_ids)
            after_database_counts = _database_counts()
            after_mail_ids = _mailpit_ids()
            assert after_database_counts == before_database_counts, (
                f"QA database cleanup mismatch: before={before_database_counts}, "
                f"after={after_database_counts}"
            )
            assert after_mail_ids == before_mail_ids, "QA Mailpit cleanup mismatch"
            print(
                "cleanup=ok "
                f"organizations={after_database_counts[0]} "
                f"campaigns={after_database_counts[1]} "
                f"mailpit={len(after_mail_ids)}"
            )



def _require_safe_runtime() -> None:
    ready = _request_json("GET", "/health/ready")
    if ready.get("status") != "ready" or ready.get("mode") != "local_safe":
        raise RuntimeError("QA requires a ready local_safe runtime.")


def _intake_payload() -> dict[str, object]:
    today = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    return {
        "organization_name": f"Organizacion QA n8n {uuid4().hex[:8]}",
        "organization_sector": "Servicios de prueba",
        "organization_domain": None,
        "organization_domains": [],
        "email_setup_type": "external_service",
        "recipient_mode": "shared",
        "organization_country": "Argentina",
        "organization_province": "Mendoza",
        "organization_department": "Capital",
        "contact_name": "Responsable QA",
        "contact_role": "Responsable autorizado de pruebas",
        "contact_email": "responsable.qa@example.com",
        "participants": [],
        "shared_mailboxes": [
            {
                "label": "Validaciones operativas",
                "email": f"validaciones.qa.{uuid4().hex[:8]}@example.com",
                "usage_scope": "multiple_areas",
                "area": "Operaciones y seguridad",
                "estimated_users": 3,
                "location": "Mendoza",
            }
        ],
        "allowed_start_date": today.isoformat(),
        "allowed_end_date": (today + timedelta(days=3)).isoformat(),
        "campaign_goal": "Validar el circuito aislado sin compartir identificadores con Groq.",
        "campaign_difficulty": "media",
        "authorization_confirmed": True,
        "detailed_information_opened": True,
        "information_acknowledged": True,
        "accepts_no_real_credentials": True,
        "accepts_educational_use": True,
        "accepts_aggregate_reporting": True,
        "accepts_data_minimization": True,
        "systems": [
            {
                "name": "Sistema declarado para QA",
                "sector": "Servicios de prueba",
                "declared_usage": "Canal interno ficticio para la validacion aislada.",
                "visibility": "custom_internal",
            }
        ],
    }


def _request_json(
    method: str,
    path: str,
    payload: dict[str, object] | None = None,
    token: str | None = None,
    *,
    timeout: int = 30,
) -> dict[str, object]:
    url = path if path.startswith("http") else f"{API_BASE}{path}"
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"{method} {path} failed with {exc.code}: {detail}") from exc


def _request_bytes(url: str, *, token: str | None = None) -> bytes:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        return response.read()


def _database_connection():
    import psycopg

    return psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"])


def _database_counts() -> tuple[int, int]:
    with _database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM organizations")
            organizations = int(cursor.fetchone()[0])
            cursor.execute("SELECT COUNT(*) FROM campaigns")
            campaigns = int(cursor.fetchone()[0])
    return organizations, campaigns


def _load_qa_organization(submission_id: str) -> tuple[str, str]:
    with _database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT organization.id::text, organization.name
                FROM intake_submissions intake
                JOIN organizations organization ON organization.id = intake.organization_id
                WHERE intake.id = %s::uuid
                """,
                (submission_id,),
            )
            row = cursor.fetchone()
    if row is None:
        raise RuntimeError("The orchestrated Intake was not persisted.")
    return row[0], row[1]


def _existing_user_ids() -> tuple[str, str]:
    with _database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("""SELECT DISTINCT ON(m.role) u.id::text,m.role FROM app_users u JOIN organization_memberships m ON m.user_id=u.id WHERE m.role IN ('campaign_manager','approver') AND m.is_active AND u.is_active ORDER BY m.role,u.id""")
            rows = [row[0] for row in cursor.fetchall()]
    if len(rows) < 2:
        raise RuntimeError("QA requires two existing users; it will not create administrators.")
    return rows[1], rows[0]


def _create_qa_memberships(
    organization_id: str,
    *,
    manager_user_id: str,
    approver_user_id: str,
) -> list[str]:
    membership_ids = [str(uuid4()), str(uuid4())]
    with _database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO organization_memberships (id, user_id, organization_id, role, is_active)
                VALUES (%s::uuid, %s::uuid, %s::uuid, 'campaign_manager', TRUE),
                       (%s::uuid, %s::uuid, %s::uuid, 'approver', TRUE)
                """,
                (
                    membership_ids[0], manager_user_id, organization_id,
                    membership_ids[1], approver_user_id, organization_id,
                ),
            )
    return membership_ids


def _user_token(user_id: str, organization_id: str, organization_name: str, role: str) -> str:
    with _database_connection() as connection:
        email = connection.execute("SELECT email FROM app_users WHERE id=%s::uuid", (user_id,)).fetchone()[0]
    from app.auth_repository import switch_active_organization
    membership = switch_active_organization(user_id=user_id, email=email, organization_id=organization_id)
    assert membership is not None
    return issue_access_token(membership, lifetime=300)


def _mailpit_ids() -> set[str]:
    with urlopen(f"{MAILPIT_BASE}/api/v1/messages", timeout=5) as response:
        return {message["ID"] for message in json.load(response).get("messages", [])}


def _wait_for_new_mail(before: set[str], recipient: str) -> set[str]:
    for _ in range(160):
        current = {mid for mid in _mailpit_ids() if mid not in before and _is_qa_message(mid, recipient)}
        if current - before:
            return current - before
        time.sleep(1)
    raise AssertionError("Mailpit did not receive the n8n-orchestrated QA message")


def _mailpit_message(message_id: str) -> dict[str, object]:
    with urlopen(f"{MAILPIT_BASE}/api/v1/message/{message_id}", timeout=5) as response:
        return json.load(response)


def _is_qa_message(message_id: str, recipient: str) -> bool:
    message = _mailpit_message(message_id)
    return any(item.get("Address", "").lower() == recipient.lower() for item in message.get("To", []))


def _delete_mailpit_message(message_id: str) -> None:
    request = Request(
        f"{MAILPIT_BASE}/api/v1/messages",
        data=json.dumps({"IDs": [message_id]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="DELETE",
    )
    with urlopen(request, timeout=5):
        return


def _extract_url(html: str, pattern: str) -> str:
    match = re.search(pattern, html)
    if not match:
        raise AssertionError("The tracked URL was not found in the Mailpit message")
    return match.group(1).replace("&amp;", "&")


def _cleanup_qa_organization(organization_id: str, membership_ids: list[str]) -> None:
    with _database_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT id FROM campaigns WHERE organization_id = %s::uuid", (organization_id,))
            campaign_ids = [row[0] for row in cursor.fetchall()]
            cursor.execute("DELETE FROM organization_memberships WHERE id = ANY(%s::uuid[])", (membership_ids,))
            cursor.execute("DELETE FROM security_audit_logs WHERE organization_id = %s::uuid", (organization_id,))
            cursor.execute("DELETE FROM organization_entitlements WHERE organization_id = %s::uuid", (organization_id,))
            if campaign_ids:
                cursor.execute("DELETE FROM events WHERE campaign_id = ANY(%s)", (campaign_ids,))
                cursor.execute("DELETE FROM campaign_schedule_transitions WHERE campaign_id = ANY(%s)", (campaign_ids,))
                cursor.execute("DELETE FROM campaign_deliveries WHERE campaign_id = ANY(%s)", (campaign_ids,))
                cursor.execute("DELETE FROM ai_campaign_drafts WHERE campaign_id = ANY(%s)", (campaign_ids,))
                cursor.execute("DELETE FROM campaigns WHERE id = ANY(%s)", (campaign_ids,))
            cursor.execute("DELETE FROM approval_actions WHERE company_system_id IN (SELECT id FROM company_systems WHERE organization_id = %s::uuid)", (organization_id,))
            cursor.execute("DELETE FROM approval_tokens WHERE company_system_id IN (SELECT id FROM company_systems WHERE organization_id = %s::uuid)", (organization_id,))
            cursor.execute("DELETE FROM company_systems WHERE organization_id = %s::uuid", (organization_id,))
            cursor.execute("DELETE FROM participants WHERE organization_id = %s::uuid", (organization_id,))
            cursor.execute("DELETE FROM intake_submissions WHERE organization_id = %s::uuid", (organization_id,))
            cursor.execute("DELETE FROM organization_authorizations WHERE organization_id = %s::uuid", (organization_id,))
            cursor.execute("DELETE FROM organizations WHERE id = %s::uuid", (organization_id,))


if __name__ == "__main__":
    main()
