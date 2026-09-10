"""Valida destinatarios individuales y casillas compartidas en una base LOCAL aislada.

No activa workflows, no llama a Mailgun y no envia correos. La base indicada debe
ser descartable y tener aplicadas las migraciones y vistas de Hooklight.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import psycopg

from app.auth import AuthPrincipal
from app.campaign_generator import generate_campaign_variants_from_row
from app.campaign_schedule_repository import persist_campaign_schedule
from app.final_report import load_campaign_final_report
from app.models import CampaignSchedulePreviewRequest, InstitutionalParticipantRow


ARGENTINA = ZoneInfo("America/Argentina/Buenos_Aires")
DATABASE_URL = os.environ["HOOKLIGHT_DATABASE_URL"]


def stable_uuid(label: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"hooklight-shared-mailbox-local:{label}"))


def main() -> None:
    os.environ["HOOKLIGHT_AI_PROVIDER"] = "none"
    organization_id = stable_uuid("organization")
    authorization_id = stable_uuid("authorization")
    submission_id = stable_uuid("submission")
    campaign_id = "local-shared-mailbox-integration"
    start_date = date.today() + timedelta(days=1)
    end_date = start_date + timedelta(days=7)
    principal = AuthPrincipal(
        user_id=stable_uuid("manager"),
        email="manager@hooklight.invalid",
        organization_id=organization_id,
        organization_name="Hooklight Shared LOCAL",
        role="campaign_manager",
        analysis_enabled=False,
    )
    intake_payload = {
        "organization_province": "Mendoza",
        "participants": [{
            "first_name": "Ana", "last_name": "Local", "email": "ana@example.com",
            "area": "Administracion", "role": "Analista", "age": 30, "location": "Capital",
        }],
        "shared_mailboxes": [{
            "label": "Pagos", "email": "pagos@example.com", "usage_scope": "multiple_areas",
            "area": "Administracion y finanzas", "estimated_users": 4, "location": "Capital",
        }],
    }

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO organizations (id, name, industry) VALUES (%s::uuid, %s, %s)",
                (organization_id, "Hooklight Shared LOCAL", "Validacion local"),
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
                ) VALUES (%s, 'Integracion casillas compartidas', %s::uuid, %s::uuid,
                          'approved', FALSE, %s, %s, 4)
                """,
                (
                    campaign_id,
                    organization_id,
                    authorization_id,
                    datetime.combine(start_date, datetime.min.time(), ARGENTINA),
                    datetime.combine(end_date, datetime.max.time(), ARGENTINA),
                ),
            )
            cursor.execute(
                """
                INSERT INTO intake_submissions (
                  id, organization_id, contact_name, contact_role, contact_email, payload
                ) VALUES (%s::uuid, %s::uuid, 'Responsable Local', 'QA',
                          'responsable@hooklight.invalid', %s::jsonb)
                """,
                (submission_id, organization_id, json.dumps(intake_payload)),
            )
            cursor.execute(
                """
                SELECT id::text, email, first_name, last_name, area, role, age_range,
                       province, department, recipient_type, shared_mailbox_label,
                       shared_mailbox_usage_scope, shared_mailbox_estimated_users
                FROM participants
                WHERE intake_submission_id = %s::uuid
                ORDER BY recipient_type, email
                """,
                (submission_id,),
            )
            recipients = cursor.fetchall()
            assert len(recipients) == 2
            assert {row[9] for row in recipients} == {"individual", "shared_mailbox"}
            shared = next(row for row in recipients if row[9] == "shared_mailbox")
            assert shared[10:13] == ("Pagos", "multiple_areas", 4)

            schedule_recipients = []
            for recipient in recipients:
                row = InstitutionalParticipantRow(
                    organization_name="Hooklight Shared LOCAL",
                    organization_industry="Validacion local",
                    campaign_id=campaign_id,
                    first_name=recipient[2],
                    last_name=recipient[3],
                    email=recipient[1],
                    area=recipient[4],
                    role=recipient[5],
                    age_range=recipient[6],
                    province=recipient[7],
                    department=recipient[8],
                    recipient_type=recipient[9],
                    shared_mailbox_label=recipient[10],
                    shared_mailbox_usage_scope=recipient[11],
                    shared_mailbox_estimated_users=recipient[12],
                )
                variants = generate_campaign_variants_from_row(row)
                assert variants.generated_variants == 4
                if recipient[9] == "shared_mailbox":
                    assert all("Hola equipo de Pagos" in item.campaign.html_body for item in variants.variants)
                for item in variants.variants:
                    cursor.execute(
                        """
                        INSERT INTO ai_campaign_drafts (
                          id, organization_id, campaign_id, participant_id, variant_number,
                          scenario, subject, sender_name, sender_email, html_body,
                          landing_html, risk_signals, ethical_notes, generation_mode,
                          validation_warnings, approval_status
                        ) VALUES (%s::uuid, %s::uuid, %s, %s::uuid, %s, %s, %s, %s, %s,
                                  %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, 'approved')
                        """,
                        (
                            stable_uuid(f"draft:{recipient[0]}:{item.variant_number}"),
                            organization_id, campaign_id, recipient[0], item.variant_number,
                            item.campaign.scenario, item.campaign.subject, item.campaign.sender_name,
                            item.campaign.sender_email, item.campaign.html_body, item.campaign.landing_html,
                            json.dumps(item.campaign.risk_signals), json.dumps(item.campaign.ethical_notes),
                            item.campaign.generation_mode, json.dumps(item.campaign.validation_warnings),
                        ),
                    )
                schedule_recipients.append({
                    "participant_id": recipient[0],
                    "email": recipient[1],
                    "recipient_type": recipient[9],
                    "recipient_label": recipient[10],
                })

    payload = CampaignSchedulePreviewRequest(
        campaign_id=campaign_id,
        participants=schedule_recipients,
        allowed_start_date=start_date,
        allowed_end_date=end_date,
        emails_per_participant=4,
        randomization_seed="shared-mailbox-local",
    )
    committed = persist_campaign_schedule(payload, principal)
    assert committed.persisted_delivery_count == 8
    assert committed.execution_enabled is False
    assert sum(item.recipient_type == "shared_mailbox" for item in committed.deliveries) == 4

    with psycopg.connect(DATABASE_URL) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE campaign_deliveries
                SET status = 'sent', sent_at = NOW(), updated_at = NOW()
                WHERE campaign_id = %s AND sequence_number = 1
                RETURNING id::text, participant_id::text
                """,
                (campaign_id,),
            )
            first_deliveries = cursor.fetchall()
            for delivery_id, recipient_id in first_deliveries:
                for event_type in ("sent", "open", "click"):
                    cursor.execute(
                        """
                        INSERT INTO events (delivery_id, user_id, campaign_id, event_type, event_time)
                        VALUES (%s::uuid, %s::uuid, %s, %s, NOW())
                        """,
                        (delivery_id, recipient_id, campaign_id, event_type),
                    )
            cursor.execute(
                "UPDATE campaigns SET results_close_at = NOW() - INTERVAL '1 minute' WHERE id = %s",
                (campaign_id,),
            )
            cursor.execute(
                """
                SELECT recipient_type, reporting_group, sent_recipients, open_recipients, click_recipients
                FROM recipient_metrics WHERE campaign_id = %s ORDER BY recipient_type
                """,
                (campaign_id,),
            )
            metrics = cursor.fetchall()
            assert metrics == [
                ("individual", "Administracion", 1, 1, 1),
                ("shared_mailbox", "Pagos", 1, 1, 1),
            ]

    report = load_campaign_final_report(campaign_id, principal)
    assert report.participant_count == 2
    assert report.individual_recipient_count == 1
    assert report.shared_mailbox_count == 1
    print(
        "LOCAL_SHARED_MAILBOX_OK",
        {"recipients": 2, "shared_mailboxes": 1, "deliveries": 8, "real_emails": 0},
    )


if __name__ == "__main__":
    main()
