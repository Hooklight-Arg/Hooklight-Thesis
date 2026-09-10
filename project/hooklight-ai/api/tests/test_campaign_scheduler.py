from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.auth import issue_access_token
from app.auth_repository import Membership
from app.campaign_scheduler import build_campaign_schedule_preview
from app.main import app
from app.models import CampaignScheduleCommitResponse


client = TestClient(app)


def schedule_payload(participant_count: int, *, days: int = 8) -> dict[str, object]:
    start = date(2026, 9, 1)
    return {
        "campaign_id": f"scheduler-{participant_count}",
        "participants": [
            {
                "participant_id": f"participant-{index:04d}",
                "email": f"participant-{index:04d}@example.com",
            }
            for index in range(participant_count)
        ],
        "allowed_start_date": start.isoformat(),
        "allowed_end_date": (start + timedelta(days=days - 1)).isoformat(),
    }


def management_headers(role: str = "campaign_manager") -> dict[str, str]:
    membership = Membership(
        user_id="11111111-1111-4111-8111-111111111111",
        email="manager@example.com",
        organization_id="22222222-2222-4222-8222-222222222222",
        organization_name="Empresa Demo",
        role=role,
        analysis_enabled=False,
    )
    return {"Authorization": f"Bearer {issue_access_token(membership, lifetime=300)}"}


@pytest.mark.parametrize("participant_count", [1, 4, 100])
def test_schedule_handles_requested_participant_scales(participant_count):
    payload = schedule_payload(participant_count)
    first = client.post("/v1/campaigns/schedule/preview", headers=management_headers(), json=payload)
    second = client.post("/v1/campaigns/schedule/preview", headers=management_headers(), json=payload)

    assert first.status_code == 200
    assert first.json() == second.json()
    body = first.json()
    assert body["schedulable"] is True
    assert body["execution_enabled"] is False
    assert body["delivery_mode"] == "preview_only"
    assert body["emails_per_participant"] == 4
    assert body["scheduled_email_count"] == participant_count * 4
    assert body["tracking_mode"] == "24x7_until_results_close"

    deliveries = body["deliveries"]
    counts = Counter(delivery["participant_id"] for delivery in deliveries)
    assert set(counts.values()) == {4}
    assert len({delivery["delivery_id"] for delivery in deliveries}) == len(deliveries)

    local_dates_by_participant = defaultdict(set)
    clock_minutes_by_participant = defaultdict(set)
    global_local_minutes = set()
    for delivery in deliveries:
        scheduled_at = delivery["scheduled_at"]
        local_date = delivery["local_date"]
        clock_minute = scheduled_at[11:16]
        local_dates_by_participant[delivery["participant_id"]].add(local_date)
        clock_minutes_by_participant[delivery["participant_id"]].add(clock_minute)
        global_key = (local_date, clock_minute)
        assert global_key not in global_local_minutes
        global_local_minutes.add(global_key)
        assert "07:00" <= scheduled_at[11:16] < "23:00"

    assert all(len(local_dates) == 4 for local_dates in local_dates_by_participant.values())
    assert all(len(clock_minutes) == 4 for clock_minutes in clock_minutes_by_participant.values())
    assert body["results_close_at"] == (
        datetime.fromisoformat(body["last_email_at"]) + timedelta(hours=72)
    ).isoformat()

    if participant_count == 100:
        working_ratio = sum(delivery["is_working_hours"] for delivery in deliveries) / len(deliveries)
        assert 0.75 <= working_ratio < 1.0


def test_schedule_warns_when_authorized_dates_are_too_short():
    payload = schedule_payload(4, days=3)
    response = client.post("/v1/campaigns/schedule/preview", headers=management_headers(), json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["schedulable"] is False
    assert body["execution_enabled"] is False
    assert body["scheduled_email_count"] == 0
    assert body["deliveries"] == []
    assert body["warnings"][0]["code"] == "window_too_short"
    assert body["minimum_end_date"] == "2026-09-04"


def test_schedule_preserves_individual_and_shared_mailbox_identity():
    payload = schedule_payload(1)
    payload["participants"].append({
        "participant_id": "shared-mailbox-0001",
        "email": "administracion@example.com",
        "recipient_type": "shared_mailbox",
        "recipient_label": "Administracion",
    })

    response = client.post("/v1/campaigns/schedule/preview", headers=management_headers(), json=payload)

    assert response.status_code == 200
    deliveries = response.json()["deliveries"]
    individual = [item for item in deliveries if item["recipient_type"] == "individual"]
    shared = [item for item in deliveries if item["recipient_type"] == "shared_mailbox"]
    assert len(individual) == 4
    assert len(shared) == 4
    assert {item["recipient_label"] for item in shared} == {"Administracion"}


def test_schedule_rejects_duplicate_participants_before_planning():
    payload = schedule_payload(1)
    payload["participants"].append(payload["participants"][0].copy())

    response = client.post("/v1/campaigns/schedule/preview", headers=management_headers(), json=payload)

    assert response.status_code == 422
    assert "duplicados" in response.text


def test_schedule_commit_persists_only_through_authorized_disabled_path(monkeypatch):
    captured = {}

    def fake_persist(payload, principal):
        captured["role"] = principal.role
        preview = build_campaign_schedule_preview(payload)
        values = preview.model_dump()
        values.update(
            execution_enabled=False,
            delivery_mode="persisted_disabled",
            persisted_delivery_count=len(preview.deliveries),
            campaign_status="scheduled",
        )
        return CampaignScheduleCommitResponse(**values)

    monkeypatch.setattr("app.main.persist_campaign_schedule", fake_persist)
    response = client.post(
        "/v1/campaigns/schedule/commit",
        headers=management_headers(),
        json=schedule_payload(4),
    )

    assert response.status_code == 200
    assert response.json()["persisted_delivery_count"] == 16
    assert response.json()["execution_enabled"] is False
    assert response.json()["delivery_mode"] == "persisted_disabled"
    assert captured["role"] == "campaign_manager"


def test_schedule_commit_rejects_non_management_roles(monkeypatch):
    monkeypatch.setattr(
        "app.main.persist_campaign_schedule",
        lambda *_args: pytest.fail("persistence must not run for an unauthorized role"),
    )
    response = client.post(
        "/v1/campaigns/schedule/commit",
        headers=management_headers(role="member"),
        json=schedule_payload(1),
    )

    assert response.status_code == 403


def test_cloud_schedule_preview_requires_authentication():
    response = client.post("/v1/campaigns/schedule/preview", json=schedule_payload(1))

    assert response.status_code == 401
