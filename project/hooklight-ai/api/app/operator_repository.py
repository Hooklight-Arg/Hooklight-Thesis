import json
import os
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator
from uuid import NAMESPACE_URL, uuid4, uuid5

from .auth import AuthPrincipal
from .models import (
    GeneratedCampaignVariantSetResponse,
    OperatorDraftBatchReviewRequest,
    OperatorDraftUpdateRequest,
    OperatorIntakeReviewRequest,
    OperatorSystemReviewRequest,
)


class OperatorRepositoryError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


@contextmanager
def _organization_cursor(principal: AuthPrincipal) -> Iterator:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise OperatorRepositoryError("La base de datos del panel no esta configurada.", status_code=503)
    try:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(database_url, row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                yield cursor
    except OperatorRepositoryError:
        raise
    except Exception as exc:
        raise OperatorRepositoryError("No se pudo consultar el panel operativo.", status_code=503) from exc


def _audit(cursor, principal: AuthPrincipal, action: str, resource_type: str, resource_id: str | None, details=None):
    cursor.execute(
        """
        INSERT INTO security_audit_logs (
          id, organization_id, actor_user_id, actor_email, actor_role,
          action, resource_type, resource_id, details
        )
        VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s::jsonb)
        """,
        (
            str(uuid4()), principal.organization_id, principal.user_id, principal.email,
            principal.role, action, resource_type, resource_id,
            json.dumps(details or {}, ensure_ascii=False),
        ),
    )


def load_operator_overview(principal: AuthPrincipal) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM intake_submissions) AS intake_count,
              (SELECT COUNT(*) FROM intake_submissions WHERE operator_review_status = 'pending') AS pending_intakes,
              (SELECT COUNT(*) FROM participants WHERE recipient_type = 'individual') AS individual_count,
              (SELECT COUNT(*) FROM participants WHERE recipient_type = 'shared_mailbox') AS shared_count,
              (SELECT COUNT(*) FROM company_systems WHERE approval_status NOT IN ('approved', 'rejected')) AS pending_systems,
              (SELECT COUNT(*) FROM ai_campaign_drafts WHERE approval_status IN ('draft', 'correction_requested')) AS pending_drafts,
              (SELECT COUNT(*) FROM campaigns WHERE status IN ('draft', 'approved', 'scheduled', 'running')) AS open_campaigns,
              COALESCE((SELECT email_analysis_enabled FROM organization_entitlements LIMIT 1), FALSE) AS guard_permission_enabled,
              EXISTS (SELECT 1 FROM campaigns WHERE is_active = TRUE OR status = 'running') AS guard_campaign_active
            """
        )
        counts = cursor.fetchone()
    return {
        "organization": {
            "id": principal.organization_id,
            "name": principal.organization_name,
        },
        "operator": {"email": principal.email, "role": principal.role},
        "counts": counts,
        "guard": {
            "status": "blocked_campaign" if counts["guard_campaign_active"] else ("available" if counts["guard_permission_enabled"] else "disabled"),
            "analysis_enabled": bool(counts["guard_permission_enabled"]),
            "campaign_active": bool(counts["guard_campaign_active"]),
            "controls_available": principal.role in {"platform_admin", "campaign_manager"},
        },
    }


def list_intake_submissions(principal: AuthPrincipal) -> list[dict[str, object]]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              intake.id::text,
              intake.operator_review_status,
              intake.processing_status,
              intake.created_at,
              authz.allowed_start_date,
              authz.allowed_end_date,
              campaign.id AS campaign_id,
              campaign.status AS campaign_status,
              campaign.activation_status,
              COUNT(recipient.id) FILTER (WHERE recipient.recipient_type = 'individual') AS individual_count,
              COUNT(recipient.id) FILTER (WHERE recipient.recipient_type = 'shared_mailbox') AS shared_mailbox_count
            FROM intake_submissions intake
            LEFT JOIN organization_authorizations authz ON authz.id = intake.id
            LEFT JOIN campaigns campaign ON campaign.authorization_id = authz.id
            LEFT JOIN participants recipient ON recipient.intake_submission_id = intake.id
            GROUP BY intake.id, authz.id, campaign.id
            ORDER BY intake.created_at DESC, intake.id
            """
        )
        return list(cursor.fetchall())


def load_intake_submission(principal: AuthPrincipal, submission_id: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              intake.id::text,
              intake.contact_name,
              intake.contact_role,
              intake.contact_email,
              intake.operator_review_status,
              intake.operator_review_notes,
              intake.created_at,
              authz.id::text AS authorization_id,
              authz.authorization_confirmed,
              authz.authorized_scope,
              authz.allowed_start_date,
              authz.allowed_end_date,
              authz.anonymized_reporting,
              authz.individual_detail_allowed,
              authz.individual_detail_requires_reason,
              campaign.id AS campaign_id,
              campaign.status AS campaign_status,
              campaign.activation_status
            FROM intake_submissions intake
            LEFT JOIN organization_authorizations authz ON authz.id = intake.id
            LEFT JOIN campaigns campaign ON campaign.authorization_id = authz.id
            WHERE intake.id = %s::uuid
            """,
            (submission_id,),
        )
        intake = cursor.fetchone()
        if intake is None:
            raise OperatorRepositoryError("La solicitud no existe en la organizacion seleccionada.", status_code=404)
        cursor.execute(
            """
            SELECT id::text, submitted_name, sector, system_visibility, declared_usage,
                   effective_context, approval_status, updated_at
            FROM company_systems
            ORDER BY submitted_name, id
            """
        )
        systems = list(cursor.fetchall())
        cursor.execute(
            """
            SELECT recipient_type, COUNT(*) AS count
            FROM participants WHERE intake_submission_id = %s::uuid
            GROUP BY recipient_type ORDER BY recipient_type
            """,
            (submission_id,),
        )
        recipient_counts = list(cursor.fetchall())
    return {"intake": intake, "systems": systems, "recipient_counts": recipient_counts}


def list_recipients(
    principal: AuthPrincipal,
    submission_id: str,
    *,
    include_individual_detail: bool,
    reason: str | None,
) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT authz.id::text, authz.individual_detail_allowed,
                   authz.individual_detail_requires_reason
            FROM intake_submissions intake
            JOIN organization_authorizations authz ON authz.id = intake.id
            WHERE intake.id = %s::uuid
            """,
            (submission_id,),
        )
        authorization = cursor.fetchone()
        if authorization is None:
            raise OperatorRepositoryError("La solicitud no existe en la organizacion seleccionada.", status_code=404)
        if include_individual_detail:
            if not authorization["individual_detail_allowed"]:
                raise OperatorRepositoryError("La autorizacion no permite mostrar detalle individual.", status_code=403)
            if authorization["individual_detail_requires_reason"] and (not reason or len(reason.strip()) < 10):
                raise OperatorRepositoryError("Debe indicar un motivo concreto para ver el detalle individual.", status_code=422)
            cursor.execute(
                """
                INSERT INTO individual_detail_access_logs (
                  id, organization_id, authorization_id, requested_by, requester_role,
                  access_reason, accessed_scope
                ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s, %s, 'operator_intake_recipients')
                """,
                (
                    str(uuid4()), principal.organization_id, authorization["id"],
                    principal.email, principal.role, reason.strip(),
                ),
            )
            _audit(cursor, principal, "individual_detail_viewed", "intake_submission", submission_id, {"reason": reason.strip()})

        cursor.execute(
            """
            SELECT id::text, recipient_type, name, email, area, role, age_range,
                   shared_mailbox_label, shared_mailbox_usage_scope,
                   shared_mailbox_estimated_users, province, department
            FROM participants
            WHERE intake_submission_id = %s::uuid
            ORDER BY recipient_type, COALESCE(shared_mailbox_label, area, ''), id
            """,
            (submission_id,),
        )
        rows = list(cursor.fetchall())

    recipients = []
    individual_index = 0
    for row in rows:
        item = dict(row)
        if item["recipient_type"] == "individual" and not include_individual_detail:
            individual_index += 1
            item["name"] = f"Persona autorizada {individual_index}"
            item["email"] = None
            item["age_range"] = None
        recipients.append(item)
    return {"individual_detail_visible": include_individual_detail, "recipients": recipients}


def review_intake(
    principal: AuthPrincipal,
    submission_id: str,
    payload: OperatorIntakeReviewRequest,
) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            UPDATE intake_submissions
            SET operator_review_status = %s,
                operator_reviewed_by = %s::uuid,
                operator_reviewed_at = NOW(),
                operator_review_notes = %s
            WHERE id = %s::uuid
            RETURNING id::text, operator_review_status, operator_reviewed_at
            """,
            (payload.action, principal.user_id, payload.notes, submission_id),
        )
        result = cursor.fetchone()
        if result is None:
            raise OperatorRepositoryError("La solicitud no existe en la organizacion seleccionada.", status_code=404)
        _audit(cursor, principal, f"intake_{payload.action}", "intake_submission", submission_id, {"notes": payload.notes})
        return result


def review_company_system(
    principal: AuthPrincipal,
    system_id: str,
    payload: OperatorSystemReviewRequest,
) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            UPDATE company_systems
            SET approval_status = %s,
                effective_context = COALESCE(%s, effective_context),
                approved_by = CASE WHEN %s = 'approved' THEN %s ELSE NULL END,
                approved_at = CASE WHEN %s = 'approved' THEN NOW() ELSE NULL END,
                updated_at = NOW()
            WHERE id = %s::uuid
            RETURNING id::text, submitted_name, approval_status, effective_context, updated_at
            """,
            (
                payload.action, payload.effective_context, payload.action, principal.email,
                payload.action, system_id,
            ),
        )
        result = cursor.fetchone()
        if result is None:
            raise OperatorRepositoryError("El sistema no existe en la organizacion seleccionada.", status_code=404)
        cursor.execute(
            """
            INSERT INTO approval_actions (id, company_system_id, action, actor_email, notes)
            VALUES (%s::uuid, %s::uuid, %s, %s, %s)
            """,
            (str(uuid4()), system_id, payload.action, principal.email, payload.notes),
        )
        _audit(cursor, principal, f"system_{payload.action}", "company_system", system_id, {"notes": payload.notes})
        return result


def load_generation_rows(principal: AuthPrincipal, campaign_id: str) -> list[dict[str, object]]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT
              organization.name AS organization_name,
              organization.industry AS organization_industry,
              organization.corporate_domain AS organization_domain,
              authz.authority_first_name,
              authz.authority_last_name,
              authz.authority_role,
              authz.authority_email,
              authz.authorization_confirmed,
              authz.allowed_start_date::text,
              authz.allowed_end_date::text,
              authz.authorized_brand_names,
              authz.notes,
              campaign.id AS campaign_id,
              campaign.campaign_goal,
              campaign.difficulty,
              recipient.id::text AS participant_id,
              CASE WHEN recipient.recipient_type = 'shared_mailbox' THEN recipient.shared_mailbox_label ELSE recipient.first_name END AS first_name,
              CASE WHEN recipient.recipient_type = 'shared_mailbox' THEN NULL ELSE recipient.last_name END AS last_name,
              recipient.email,
              recipient.area,
              recipient.role,
              CASE WHEN recipient.recipient_type = 'shared_mailbox' THEN NULL ELSE recipient.age_range END AS age_range,
              recipient.province,
              recipient.department,
              recipient.recipient_type,
              recipient.shared_mailbox_label,
              recipient.shared_mailbox_usage_scope,
              recipient.shared_mailbox_estimated_users
            FROM campaigns campaign
            JOIN organizations organization ON organization.id = campaign.organization_id
            JOIN organization_authorizations authz ON authz.id = campaign.authorization_id
            JOIN intake_submissions intake ON intake.id = authz.id
            JOIN participants recipient
              ON recipient.organization_id = campaign.organization_id
             AND recipient.intake_submission_id = intake.id
             AND recipient.consent = TRUE
            WHERE campaign.id = %s
              AND campaign.status = 'draft'
              AND authz.authorization_confirmed = TRUE
              AND intake.operator_review_status = 'approved'
              AND NOT EXISTS (
                SELECT 1 FROM company_systems system
                WHERE system.organization_id = campaign.organization_id
                  AND system.approval_status <> 'approved'
              )
            ORDER BY recipient.recipient_type, recipient.email
            """,
            (campaign_id,),
        )
        rows = list(cursor.fetchall())
        if not rows:
            cursor.execute("SELECT 1 FROM campaigns WHERE id = %s", (campaign_id,))
            if cursor.fetchone() is None:
                raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
            raise OperatorRepositoryError(
                "La solicitud y todos los sistemas deben estar aprobados antes de generar borradores."
            )
        return rows


def persist_generated_variants(
    principal: AuthPrincipal,
    campaign_id: str,
    generated: list[tuple[str, GeneratedCampaignVariantSetResponse]],
) -> dict[str, int]:
    persisted = 0
    preserved = 0
    with _organization_cursor(principal) as cursor:
        for participant_id, variant_set in generated:
            for draft in variant_set.variants:
                campaign = draft.campaign
                draft_id = str(uuid5(NAMESPACE_URL, f"hooklight:{campaign_id}:{participant_id}:{draft.variant_number}"))
                cursor.execute(
                    """
                    INSERT INTO ai_campaign_drafts (
                      id, organization_id, campaign_id, participant_id, participant_area,
                      participant_role, variant_number, scenario, subject, sender_name,
                      sender_email, html_body, landing_html, risk_signals, ethical_notes,
                      generation_mode, validation_warnings, approval_status, updated_at
                    ) VALUES (
                      %s::uuid, %s::uuid, %s, %s::uuid, %s,
                      %s, %s, %s, %s, %s,
                      %s, %s, %s, %s::jsonb, %s::jsonb,
                      %s, %s::jsonb, 'draft', NOW()
                    )
                    ON CONFLICT (campaign_id, participant_id, variant_number)
                    WHERE campaign_id IS NOT NULL AND participant_id IS NOT NULL
                    DO UPDATE SET
                      participant_area = EXCLUDED.participant_area,
                      participant_role = EXCLUDED.participant_role,
                      scenario = EXCLUDED.scenario,
                      subject = EXCLUDED.subject,
                      sender_name = EXCLUDED.sender_name,
                      sender_email = EXCLUDED.sender_email,
                      html_body = EXCLUDED.html_body,
                      landing_html = EXCLUDED.landing_html,
                      risk_signals = EXCLUDED.risk_signals,
                      ethical_notes = EXCLUDED.ethical_notes,
                      generation_mode = EXCLUDED.generation_mode,
                      validation_warnings = EXCLUDED.validation_warnings,
                      updated_at = NOW()
                    WHERE ai_campaign_drafts.approval_status IN ('draft', 'correction_requested')
                    RETURNING id
                    """,
                    (
                        draft_id, principal.organization_id, campaign_id, participant_id,
                        draft.area, draft.role, draft.variant_number, campaign.scenario,
                        campaign.subject, campaign.sender_name, campaign.sender_email,
                        campaign.html_body, campaign.landing_html,
                        json.dumps(campaign.risk_signals, ensure_ascii=False),
                        json.dumps(campaign.ethical_notes, ensure_ascii=False),
                        campaign.generation_mode,
                        json.dumps(campaign.validation_warnings, ensure_ascii=False),
                    ),
                )
                if cursor.fetchone() is None:
                    preserved += 1
                else:
                    persisted += 1
        _audit(
            cursor, principal, "campaign_drafts_generated", "campaign", campaign_id,
            {"persisted": persisted, "preserved": preserved},
        )
    return {"persisted": persisted, "preserved": preserved}


def list_campaign_drafts(principal: AuthPrincipal, campaign_id: str) -> list[dict[str, object]]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT draft.id::text, draft.campaign_id, draft.participant_id::text,
                   recipient.recipient_type,
                   CASE WHEN recipient.recipient_type = 'shared_mailbox'
                        THEN recipient.shared_mailbox_label ELSE recipient.area END AS recipient_label,
                   draft.variant_number, draft.scenario, draft.subject, draft.sender_name,
                   draft.sender_email, draft.html_body, draft.landing_html,
                   draft.validation_warnings, draft.approval_status, draft.review_notes,
                   draft.updated_at
            FROM ai_campaign_drafts draft
            JOIN participants recipient ON recipient.id = draft.participant_id
            WHERE draft.campaign_id = %s
            ORDER BY recipient.recipient_type, recipient.email, draft.variant_number
            """,
            (campaign_id,),
        )
        return list(cursor.fetchall())


def update_campaign_draft(
    principal: AuthPrincipal,
    draft_id: str,
    payload: OperatorDraftUpdateRequest,
) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            UPDATE ai_campaign_drafts
            SET subject = COALESCE(%s, subject),
                sender_name = COALESCE(%s, sender_name),
                sender_email = COALESCE(%s, sender_email),
                html_body = COALESCE(%s, html_body),
                landing_html = COALESCE(%s, landing_html),
                review_notes = %s,
                approval_status = 'draft',
                reviewed_by = NULL,
                reviewed_at = NULL,
                updated_at = NOW()
            WHERE id = %s::uuid AND approval_status IN ('draft', 'correction_requested', 'rejected')
            RETURNING id::text, campaign_id, approval_status, updated_at
            """,
            (
                payload.subject, payload.sender_name,
                str(payload.sender_email) if payload.sender_email else None,
                payload.html_body, payload.landing_html, payload.notes, draft_id,
            ),
        )
        result = cursor.fetchone()
        if result is None:
            raise OperatorRepositoryError("El borrador no existe o ya fue aprobado/enviado.", status_code=409)
        _audit(cursor, principal, "campaign_draft_corrected", "campaign_draft", draft_id, {"notes": payload.notes})
        return result


def review_campaign_drafts(
    principal: AuthPrincipal,
    campaign_id: str,
    payload: OperatorDraftBatchReviewRequest,
) -> dict[str, object]:
    draft_ids = [str(value) for value in payload.draft_ids]
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            UPDATE ai_campaign_drafts
            SET approval_status = %s,
                reviewed_by = %s::uuid,
                reviewed_at = NOW(),
                review_notes = %s,
                approved_by = CASE WHEN %s = 'approved' THEN %s ELSE NULL END,
                approved_at = CASE WHEN %s = 'approved' THEN NOW() ELSE NULL END,
                updated_at = NOW()
            WHERE campaign_id = %s
              AND id = ANY(%s::uuid[])
              AND approval_status <> 'sent'
            RETURNING id::text
            """,
            (
                payload.action, principal.user_id, payload.notes,
                payload.action, principal.email, payload.action,
                campaign_id, draft_ids,
            ),
        )
        changed = [row["id"] for row in cursor.fetchall()]
        if len(changed) != len(draft_ids):
            raise OperatorRepositoryError("Uno o mas borradores no pertenecen al lote o ya fueron enviados.")

        campaign_ready = False
        if payload.action == "approved":
            cursor.execute(
                """
                WITH campaign_scope AS (
                  SELECT campaign.id, campaign.emails_per_participant, campaign.authorization_id
                  FROM campaigns campaign WHERE campaign.id = %s
                ), recipients AS (
                  SELECT participant.id
                  FROM participants participant, campaign_scope
                  WHERE participant.intake_submission_id = campaign_scope.authorization_id
                    AND participant.consent = TRUE
                ), approved AS (
                  SELECT draft.participant_id, COUNT(*) AS approved_count
                  FROM ai_campaign_drafts draft
                  WHERE draft.campaign_id = %s AND draft.approval_status = 'approved'
                  GROUP BY draft.participant_id
                )
                SELECT EXISTS (SELECT 1 FROM recipients)
                  AND NOT EXISTS (
                    SELECT 1 FROM recipients
                    LEFT JOIN approved ON approved.participant_id = recipients.id
                    CROSS JOIN campaign_scope
                    WHERE COALESCE(approved.approved_count, 0) < campaign_scope.emails_per_participant
                  )
                FROM campaign_scope
                """,
                (campaign_id, campaign_id),
            )
            readiness = cursor.fetchone()
            campaign_ready = bool(readiness and next(iter(readiness.values())))
            if campaign_ready:
                cursor.execute(
                    "UPDATE campaigns SET status = 'approved', is_active = FALSE WHERE id = %s AND status = 'draft'",
                    (campaign_id,),
                )
        _audit(
            cursor, principal, f"campaign_drafts_{payload.action}", "campaign", campaign_id,
            {"draft_ids": changed, "notes": payload.notes, "campaign_ready": campaign_ready},
        )
    return {"changed": len(changed), "action": payload.action, "campaign_ready": campaign_ready}


def load_operator_schedule_scope(principal: AuthPrincipal, campaign_id: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT campaign.id,
                   (authz.allowed_start_date AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS allowed_start_date,
                   (authz.allowed_end_date AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS allowed_end_date,
                   campaign.status
            FROM campaigns campaign
            JOIN organization_authorizations authz ON authz.id = campaign.authorization_id
            WHERE campaign.id = %s
            """,
            (campaign_id,),
        )
        campaign = cursor.fetchone()
        if campaign is None:
            raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
        cursor.execute(
            """
            SELECT participant.id::text AS participant_id, participant.email,
                   participant.recipient_type,
                   CASE WHEN participant.recipient_type = 'shared_mailbox'
                        THEN participant.shared_mailbox_label ELSE NULL END AS recipient_label
            FROM participants participant
            JOIN campaigns campaign ON campaign.authorization_id = participant.intake_submission_id
            WHERE campaign.id = %s AND participant.consent = TRUE
            ORDER BY participant.recipient_type, participant.email
            """,
            (campaign_id,),
        )
        participants = list(cursor.fetchall())
    if not participants:
        raise OperatorRepositoryError("La campana no tiene destinatarios autorizados.")
    return {"campaign": campaign, "participants": participants}


def activate_campaign(principal: AuthPrincipal, campaign_id: str, notes: str | None) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT id, status, results_close_at,
                   (SELECT COUNT(*) FROM campaign_deliveries WHERE campaign_id = campaigns.id) AS deliveries
            FROM campaigns
            WHERE id = %s
            FOR UPDATE
            """,
            (campaign_id,),
        )
        campaign = cursor.fetchone()
        if campaign is None:
            raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
        if campaign["status"] != "scheduled" or not campaign["deliveries"]:
            raise OperatorRepositoryError("La campana necesita una agenda confirmada antes de activarse.")
        if campaign["results_close_at"] and datetime.now(campaign["results_close_at"].tzinfo) >= campaign["results_close_at"]:
            raise OperatorRepositoryError("La ventana de la campana ya finalizo.")
        cursor.execute(
            """
            UPDATE campaigns
            SET activation_status = 'authorized', activation_approved_by = %s::uuid,
                activation_approved_at = NOW(), deactivated_at = NULL,
                deactivation_reason = NULL, is_active = FALSE
            WHERE id = %s
            """,
            (principal.user_id, campaign_id),
        )
        cursor.execute("SELECT * FROM hooklight_advance_campaign_schedule(NOW()) WHERE campaign_id = %s", (campaign_id,))
        cursor.fetchone()
        cursor.execute(
            "SELECT id, status, is_active, activation_status, activation_approved_at FROM campaigns WHERE id = %s",
            (campaign_id,),
        )
        result = cursor.fetchone()
        _audit(cursor, principal, "campaign_activation_authorized", "campaign", campaign_id, {"notes": notes})
        return result


def deactivate_campaign(principal: AuthPrincipal, campaign_id: str, reason: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            UPDATE campaigns
            SET activation_status = 'revoked', is_active = FALSE, status = 'cancelled',
                deactivated_at = NOW(), deactivation_reason = %s
            WHERE id = %s AND status IN ('scheduled', 'running')
            RETURNING id, status, is_active, activation_status, deactivated_at
            """,
            (reason, campaign_id),
        )
        result = cursor.fetchone()
        if result is None:
            raise OperatorRepositoryError("La campana no existe o no puede desactivarse.")
        _audit(cursor, principal, "campaign_deactivated", "campaign", campaign_id, {"reason": reason})
        return result


def load_campaign_monitoring(principal: AuthPrincipal, campaign_id: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT id, name, status, is_active, activation_status, tracking_status,
                   first_scheduled_email_at, last_scheduled_email_at, results_close_at,
                   results_closed_at
            FROM campaigns WHERE id = %s
            """,
            (campaign_id,),
        )
        campaign = cursor.fetchone()
        if campaign is None:
            raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
        cursor.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM campaign_deliveries WHERE campaign_id = %s
            GROUP BY status ORDER BY status
            """,
            (campaign_id,),
        )
        deliveries = list(cursor.fetchall())
        cursor.execute(
            """
            SELECT event_type, COUNT(*) AS events, COUNT(DISTINCT user_id) AS recipients
            FROM events WHERE campaign_id = %s
            GROUP BY event_type ORDER BY event_type
            """,
            (campaign_id,),
        )
        events = list(cursor.fetchall())
        cursor.execute(
            """
            SELECT recipient_type, reporting_group, shared_mailbox_usage_scope,
                   sent_recipients, open_recipients, click_recipients, bounced_recipients,
                   open_rate_percent, click_rate_percent
            FROM recipient_metrics
            WHERE campaign_id = %s AND organization_id = %s::uuid
            ORDER BY recipient_type, reporting_group
            """,
            (campaign_id, principal.organization_id),
        )
        recipient_metrics = list(cursor.fetchall())
    return {"campaign": campaign, "deliveries": deliveries, "events": events, "recipient_metrics": recipient_metrics}


def list_security_audit(principal: AuthPrincipal, campaign_id: str | None = None) -> list[dict[str, object]]:
    with _organization_cursor(principal) as cursor:
        if campaign_id:
            cursor.execute(
                """
                SELECT id::text, actor_email, actor_role, action, resource_type,
                       resource_id, details, occurred_at
                FROM security_audit_logs
                WHERE resource_id = %s OR details->>'campaign_id' = %s
                ORDER BY occurred_at DESC LIMIT 200
                """,
                (campaign_id, campaign_id),
            )
        else:
            cursor.execute(
                """
                SELECT id::text, actor_email, actor_role, action, resource_type,
                       resource_id, details, occurred_at
                FROM security_audit_logs ORDER BY occurred_at DESC LIMIT 200
                """
            )
        return list(cursor.fetchall())
