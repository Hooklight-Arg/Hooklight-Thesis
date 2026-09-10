"""Validate Hooklight scheduling against an isolated LOCAL PostgreSQL database.

The script never sends email. It persists disabled schedules, exercises the
atomic claim function, records simulated events, and checks the 72-hour close.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg

from app.auth import AuthPrincipal
from app.campaign_schedule_repository import persist_campaign_schedule
from app.models import CampaignSchedulePreviewRequest


ARGENTINA = ZoneInfo("America/Argentina/Buenos_Aires")
DATABASE_URL = os.environ["HOOKLIGHT_DATABASE_URL"]


def stable_uuid(label: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"hooklight-local-integration:{label}"))


def seed_scenario(participant_count: int) -> tuple[CampaignSchedulePreviewRequest, AuthPrincipal]:
    organization_id = stable_uuid(f"organization:{participant_count}")
    authorization_id = stable_uuid(f"authorization:{participant_count}")
    campaign_id = f"local-integration-{participant_count}"
    start_date = date(2026, 9, 1)
    end_date = date(2026, 9, 8)
    participants = []

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO organizations (id, name, industry)
                VALUES (%s::uuid, %s, 'Validacion local')
                """,
                (organization_id, f"Hooklight Local {participant_count}"),
            )
            cursor.execute(
                """
                INSERT INTO organization_authorizations (
                  id, organization_id, authority_first_name, authority_last_name,
                  authority_role, authority_email, authorized_scope,
                  allowed_start_date, allowed_end_date
                ) VALUES (%s::uuid, %s::uuid, 'Responsable', 'Local', 'QA',
                          'responsable@hooklight.invalid', 'simulacion_local', %s, %s)
                """,
                (
                    authorization_id,
                    organization_id,
                    datetime.combine(start_date, datetime.min.time(), ARGENTINA),
                    datetime.combine(end_date, datetime.max.time(), ARGENTINA),
                ),
            )
            cursor.execute(
                """
                INSERT INTO campaigns (
                  id, name, organization_id, authorization_id, status, is_active,
                  start_date, end_date, emails_per_participant
                ) VALUES (%s, %s, %s::uuid, %s::uuid, 'approved', FALSE, %s, %s, 4)
                """,
                (
                    campaign_id,
                    f"Integracion {participant_count}",
                    organization_id,
                    authorization_id,
                    datetime.combine(start_date, datetime.min.time(), ARGENTINA),
                    datetime.combine(end_date, datetime.max.time(), ARGENTINA),
                ),
            )

            for participant_index in range(participant_count):
                participant_id = stable_uuid(f"participant:{participant_count}:{participant_index}")
                email = f"participant-{participant_count}-{participant_index}@example.com"
                participants.append({"participant_id": participant_id, "email": email})
                cursor.execute(
                    """
                    INSERT INTO participants (id, organization_id, name, email, consent)
                    VALUES (%s::uuid, %s::uuid, %s, %s, TRUE)
                    """,
                    (participant_id, organization_id, f"Participante {participant_index}", email),
                )
                for variant_number in range(1, 5):
                    cursor.execute(
                        """
                        INSERT INTO ai_campaign_drafts (
                          id, organization_id, campaign_id, participant_id, variant_number,
                          scenario, subject, sender_name, sender_email, html_body,
                          landing_html, approval_status
                        ) VALUES (
                          %s::uuid, %s::uuid, %s, %s::uuid, %s, %s, %s,
                          'Hooklight Local', 'simulator@hooklight.invalid',
                          '<p>Contenido seguro {{TRACKING_LINK}}{{OPEN_PIXEL}}</p>',
                          '<p>Capacitacion local</p>', 'approved'
                        )
                        """,
                        (
                            stable_uuid(f"draft:{participant_count}:{participant_index}:{variant_number}"),
                            organization_id,
                            campaign_id,
                            participant_id,
                            variant_number,
                            f"escenario-{variant_number}",
                            f"Asunto local {variant_number}",
                        ),
                    )

    payload = CampaignSchedulePreviewRequest(
        campaign_id=campaign_id,
        participants=participants,
        allowed_start_date=start_date,
        allowed_end_date=end_date,
        emails_per_participant=4,
        randomization_seed=f"local-integration-{participant_count}",
    )
    principal = AuthPrincipal(
        user_id=stable_uuid(f"manager:{participant_count}"),
        email="manager@hooklight.invalid",
        organization_id=organization_id,
        organization_name=f"Hooklight Local {participant_count}",
        role="campaign_manager",
        analysis_enabled=False,
    )
    return payload, principal


def claim_one(reference_time: datetime, owner: str):
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM hooklight_claim_due_campaign_delivery(%s, %s)",
                (reference_time, owner),
            )
            return cursor.fetchone()


def mark_sent(delivery_id: str, reference_time: datetime) -> None:
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE campaign_deliveries
                SET status='sent', sent_at=%s, updated_at=%s
                WHERE id=%s::uuid AND status='claimed'
                RETURNING participant_id, campaign_id
                """,
                (reference_time, reference_time, delivery_id),
            )
            participant_id, campaign_id = cursor.fetchone()
            cursor.execute(
                """
                INSERT INTO events (delivery_id, user_id, campaign_id, event_type, event_time)
                VALUES (%s::uuid, %s::uuid, %s, 'sent', %s)
                """,
                (delivery_id, participant_id, campaign_id, reference_time),
            )


def validate_persisted_scenario(participant_count: int) -> dict[str, object]:
    payload, principal = seed_scenario(participant_count)
    first = persist_campaign_schedule(payload, principal)
    second = persist_campaign_schedule(payload, principal)
    expected = participant_count * 4
    assert first.persisted_delivery_count == expected
    assert second.persisted_delivery_count == expected
    assert first.execution_enabled is False

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*), COUNT(DISTINCT (participant_id, sequence_number)),
                       MIN(scheduled_for), MAX(scheduled_for), BOOL_AND(status='planned')
                FROM campaign_deliveries WHERE campaign_id=%s
                """,
                (payload.campaign_id,),
            )
            total, unique_total, first_at, last_at, all_planned = cursor.fetchone()
            assert (total, unique_total, all_planned) == (expected, expected, True)

    if participant_count == 100:
        return {"participants": 100, "deliveries": total, "simulated_events": 0, "execution_enabled": False}

    with ThreadPoolExecutor(max_workers=min(4, expected)) as executor:
        claims = list(
            executor.map(
                lambda index: claim_one(last_at, f"local-worker-{index}"),
                range(min(4, expected)),
            )
        )
    claimed_ids = [str(claim[0]) for claim in claims if claim]
    assert len(claimed_ids) == len(set(claimed_ids))

    while len(claimed_ids) < expected:
        claim = claim_one(last_at, f"local-worker-{len(claimed_ids)}")
        assert claim is not None
        claimed_ids.append(str(claim[0]))

    for delivery_id in claimed_ids:
        mark_sent(delivery_id, last_at)
    assert claim_one(last_at, "local-worker-extra") is None

    first_delivery = claimed_ids[0]
    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, campaign_id FROM events WHERE delivery_id=%s::uuid AND event_type='sent'",
                (first_delivery,),
            )
            participant_id, campaign_id = cursor.fetchone()
            for event_type in ("open", "click"):
                cursor.execute(
                    """
                    INSERT INTO events (delivery_id, user_id, campaign_id, event_type, event_time)
                    VALUES (%s::uuid, %s::uuid, %s, %s, %s)
                    """,
                    (
                        first_delivery,
                        participant_id,
                        campaign_id,
                        event_type,
                        last_at,
                    ),
                )
            cursor.execute("SELECT results_close_at FROM campaigns WHERE id=%s", (campaign_id,))
            results_close_at = cursor.fetchone()[0]
            cursor.execute(
                "SELECT hooklight_tracking_may_record(%s, %s::uuid, %s)",
                (campaign_id, first_delivery, last_at),
            )
            assert cursor.fetchone()[0] is True
            cursor.execute("SELECT * FROM hooklight_advance_campaign_schedule(%s)", (results_close_at + timedelta(seconds=1),))
            cursor.fetchall()
            cursor.execute(
                "SELECT hooklight_tracking_may_record(%s, %s::uuid, %s)",
                (campaign_id, first_delivery, results_close_at + timedelta(seconds=1)),
            )
            assert cursor.fetchone()[0] is False

    return {
        "participants": participant_count,
        "deliveries": expected,
        "unique_claims": len(set(claimed_ids)),
        "simulated_events": expected + 2,
        "execution_enabled": False,
    }


def main() -> None:
    results = [validate_persisted_scenario(count) for count in (1, 4, 100)]
    for result in results:
        print("LOCAL_SCHEDULE_OK", result)


if __name__ == "__main__":
    main()
