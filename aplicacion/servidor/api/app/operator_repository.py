from .admin_audit import system_connect as audited_connect
import json
import os
from contextlib import contextmanager
from datetime import datetime
from typing import Iterator
from uuid import NAMESPACE_URL, uuid4, uuid5

from .auth import AuthPrincipal
from .models import (
    GeneratedCampaignVariantSetResponse,
    LiveTestAuthorizationRequest,
    OperatorDraftBatchReviewRequest,
    OperatorDraftUpdateRequest,
    OperatorIntakeReviewRequest,
    OperatorSystemReviewRequest,
)
from .runtime_config import hooklight_mode, is_local_live_test_mode, live_test_allowlist


class OperatorRepositoryError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


@contextmanager
def _organization_cursor(principal: AuthPrincipal, *, read_only=False) -> Iterator:
    if principal.organization_id is None:
        raise OperatorRepositoryError('Esta operación requiere contexto de organización.',status_code=403)
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise OperatorRepositoryError("La base de datos del panel no esta configurada.", status_code=503)
    try:
        import psycopg
        from psycopg.rows import dict_row

        with audited_connect(database_url, row_factory=dict_row) as connection:
            if read_only:
                connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
                connection.read_only = True
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                from .organization_detail import enabled as organization_detail_enabled
                if organization_detail_enabled():
                    cursor.execute("SELECT set_config('hooklight.organization_detail_enabled','true',true)")
                yield cursor
    except OperatorRepositoryError:
        raise
    except Exception as exc:
        code=getattr(exc,"sqlstate",None)
        if code in {"23514","23505","40001"}:
            raise OperatorRepositoryError("La operación perdió vigencia o incumple las reglas de la campaña; actualizá el detalle.",status_code=409) from exc
        if code=="42501":
            raise OperatorRepositoryError("La operación no está autorizada en este contexto.",status_code=403) from exc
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


def audit_simulation_delivery(cursor, organization_id, campaign_id, delivery_id, *, transport, outcome):
    cursor.execute(
        """
        INSERT INTO security_audit_logs (
            id, organization_id, actor_email, actor_role, action, resource_type, resource_id, details
        ) VALUES (%s, %s, '', 'system', 'campaign_simulation_delivery', 'campaign_delivery', %s, %s::jsonb)
        """,
        (uuid4(), organization_id, str(delivery_id), json.dumps({
            'campaign_id': campaign_id, 'simulation': True, 'transport': transport, 'outcome': outcome,
        })),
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
            LEFT JOIN LATERAL (
              SELECT c.* FROM campaigns c WHERE c.authorization_id = authz.id
              ORDER BY c.created_at NULLS FIRST, c.id LIMIT 1
            ) campaign ON TRUE
            LEFT JOIN participants recipient ON recipient.intake_submission_id = intake.id
            GROUP BY intake.id, authz.id, campaign.id, campaign.status, campaign.activation_status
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
            LEFT JOIN LATERAL (
              SELECT c.* FROM campaigns c WHERE c.authorization_id = authz.id
              ORDER BY c.created_at NULLS FIRST, c.id LIMIT 1
            ) campaign ON TRUE
            WHERE intake.id = %s::uuid
            """,
            (submission_id,),
        )
        intake = cursor.fetchone()
        if intake is None:
            raise OperatorRepositoryError("La solicitud no existe en la organizacion seleccionada.", status_code=404)
        cursor.execute(
            """
            SELECT id::text, brand_id::text, submitted_name, sector, system_visibility, declared_usage,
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
        from .organization_detail import enabled as organization_detail_enabled
        if organization_detail_enabled() and payload.action == 'approved':
            cursor.execute("SELECT 1 FROM organization_reviews WHERE organization_id=%s AND state='approved'",(principal.organization_id,))
            if not cursor.fetchone():
                raise OperatorRepositoryError('Confirmá los datos de la empresa antes de aprobar la solicitud.',status_code=409)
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
        if payload.action == 'approved':
            from .campaign_automation import ensure_draft
            result['automatic_campaign_id'] = ensure_draft(cursor, principal, submission_id)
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
    from .simulation_workbook_sync import try_sync_simulation_workbook
    try_sync_simulation_workbook()
    return result


def load_generation_rows(principal: AuthPrincipal, campaign_id: str) -> list[dict[str, object]]:
    with _organization_cursor(principal) as cursor:
        from .campaign_emails import require_legacy_generation
        require_legacy_generation(cursor, campaign_id)
        return _generation_rows(cursor, campaign_id)


def _generation_rows(cursor, campaign_id):
    """Existing authorized campaign roster; B05 does not add recipient selection."""
    cursor.execute("SELECT to_regprocedure('public.hooklight_recipient_in_authorization(uuid,uuid,uuid)') AS available,to_regprocedure('public.hooklight_detail_editable(text)') AS detail_available")
    lookup=cursor.fetchone()
    admitted=bool(lookup.get('available')) if isinstance(lookup,dict) else bool(lookup and lookup[0])
    query="""
        SELECT
          organization.name AS organization_name,
          organization.industry AS organization_industry,
          organization.corporate_domain AS organization_domain,
          authz.authority_first_name,
          authz.authority_last_name,
          authz.authority_role,
          authz.authority_email,
          authz.authorization_confirmed,
          authz.id::text AS authorization_id,
          authz.allowed_start_date::text,
          authz.allowed_end_date::text,
          authz.authorized_brand_names,
          ARRAY(SELECT s.submitted_name FROM company_systems s WHERE s.organization_id=organization.id AND s.approval_status='approved' ORDER BY s.id) AS system_names,
          COALESCE((SELECT jsonb_agg(jsonb_build_object('id',s.id::text,'brand_id',s.brand_id::text,'catalog_name',b.canonical_name,'name',s.submitted_name,'usage',s.effective_context,'sector',s.sector,'catalog_context',b.approved_context,
            'official_website',b.official_website,'official_source',b.official_source,'visual_source',b.visual_source,
            'catalog_review_status',b.enrichment_status,'catalog_confidence',b.confidence_level) ORDER BY s.id)
            FROM company_systems s LEFT JOIN brand_catalog b ON b.id=s.brand_id
            WHERE s.organization_id=organization.id AND s.approval_status='approved'),'[]'::jsonb) AS declared_system_contexts,
          COALESCE((SELECT jsonb_agg(jsonb_build_object('name',s.submitted_name,'sector',s.sector,'context',COALESCE(b.approved_context,s.effective_context),'exposure',CASE WHEN b.id IS NULL THEN 'local_only' ELSE 'public' END) ORDER BY s.id)
            FROM company_systems s LEFT JOIN brand_catalog b ON b.id=s.brand_id
            WHERE s.organization_id=organization.id AND s.approval_status='approved'),'[]'::jsonb) AS brand_contexts,
          ARRAY(SELECT canonical_name FROM brand_catalog ORDER BY canonical_name) AS known_brand_names,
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
          site.id::text AS site_id,site.name AS site_name,site.country AS site_country,
          site.province AS site_province,site.department AS site_department,site.locality AS site_locality,
          recipient.recipient_type,
          recipient.shared_mailbox_label,
          recipient.shared_mailbox_usage_scope,
          recipient.shared_mailbox_estimated_users
        FROM campaigns campaign
        JOIN organizations organization ON organization.id = campaign.organization_id
        JOIN organization_authorizations authz
          ON (authz.id, authz.organization_id) = (campaign.authorization_id, campaign.organization_id)
        JOIN intake_submissions intake ON intake.id = authz.id
        JOIN participants recipient
          ON recipient.organization_id = campaign.organization_id
         AND recipient.intake_submission_id = intake.id
         AND recipient.consent = TRUE
        JOIN organization_sites site ON (site.organization_id,site.id)=(recipient.organization_id,recipient.site_id)
        WHERE campaign.id = %s
          AND (campaign.status = 'draft' OR hooklight_detail_editable(campaign.id))
            AND (recipient.campaign_scope_id IS NULL OR recipient.campaign_scope_id=campaign.id)
            AND hooklight_detail_recipient_enabled(campaign.id,recipient.id,false)
          AND authz.authorization_confirmed = TRUE
          AND intake.operator_review_status = 'approved'
          AND NOT EXISTS (
            SELECT 1 FROM company_systems system
            WHERE system.organization_id = campaign.organization_id
              AND system.approval_status <> 'approved'
          )
        ORDER BY recipient.recipient_type, recipient.email
        FOR SHARE OF campaign,authz,intake,recipient
        """
    import os
    detail_available=bool(lookup.get('detail_available')) if isinstance(lookup,dict) else bool(lookup and len(lookup)>1 and lookup[1])
    if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() not in {'true','1','yes'}:
        query=query.replace("AND (campaign.status = 'draft' OR hooklight_detail_editable(campaign.id))\n            AND (recipient.campaign_scope_id IS NULL OR recipient.campaign_scope_id=campaign.id)\n            AND hooklight_detail_recipient_enabled(campaign.id,recipient.id,false)","AND campaign.status = 'draft'"+(" AND recipient.campaign_scope_id IS NULL" if detail_available else ""))
    if admitted:
        query=query.replace('recipient.intake_submission_id = intake.id','hooklight_recipient_in_authorization(campaign.organization_id,recipient.id,intake.id)')
    cursor.execute(query,(campaign_id,))
    rows = list(cursor.fetchall())
    if not rows:
        cursor.execute("SELECT 1 FROM campaigns WHERE id = %s", (campaign_id,))
        if cursor.fetchone() is None:
            raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
        raise OperatorRepositoryError(
            "La solicitud y todos los sistemas deben estar aprobados antes de generar borradores."
        )
    from .organization_detail import filter_generation_rows
    return filter_generation_rows(cursor, campaign_id, rows)


def persist_generated_variants(
    principal: AuthPrincipal,
    campaign_id: str,
    generated: list[tuple[str, GeneratedCampaignVariantSetResponse]],
) -> dict[str, int]:
    persisted = 0
    preserved = 0
    with _organization_cursor(principal) as cursor:
        from .campaign_emails import require_legacy_generation
        require_legacy_generation(cursor, campaign_id)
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
                    WHERE model_kind='legacy' AND campaign_id IS NOT NULL AND participant_id IS NOT NULL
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
                    WHERE ai_campaign_drafts.model_kind='legacy'
                      AND ai_campaign_drafts.approval_status IN ('draft', 'correction_requested')
                      AND NOT EXISTS(SELECT 1 FROM campaign_deliveries delivery WHERE delivery.draft_id=ai_campaign_drafts.id)
                      AND NOT EXISTS(SELECT 1 FROM campaign_legacy_draft_links l JOIN campaign_email_revisions r
                        ON r.email_id=l.email_id WHERE l.legacy_draft_id=ai_campaign_drafts.id AND r.origin<>'legacy_snapshot')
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
                    cursor.execute('UPDATE ai_campaign_drafts SET generation_provider=%s,generation_model=%s WHERE id=%s',
                        ('groq' if campaign.generation_mode == 'ai_provider' else None,
                         os.getenv('HOOKLIGHT_AI_MODEL', 'openai/gpt-oss-120b') if campaign.generation_mode == 'ai_provider' else None, draft_id))
        # B04: the compatible writer keeps one identity per original draft ID.
        # Regeneration updates content in that same legacy slot; B05 owns revisions.
        from .campaign_emails import bridge_legacy_drafts
        bridge_legacy_drafts(cursor, campaign_id)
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
                   draft.model_kind,artifact.email_id::text,artifact.revision_id::text,
                   revision.number AS revision_number,revision.content_hash AS revision_hash,email.name AS email_name,
                   recipient.recipient_type,
                   CASE WHEN recipient.recipient_type = 'shared_mailbox'
                        THEN recipient.shared_mailbox_label ELSE recipient.area END AS recipient_label,
                   draft.variant_number, draft.scenario, draft.subject, draft.sender_name,
                   draft.sender_email, draft.html_body, draft.landing_html,
                   draft.generation_mode, draft.validation_warnings, draft.approval_status, draft.review_notes,
                   draft.updated_at
            FROM ai_campaign_drafts draft
            JOIN participants recipient ON recipient.id = draft.participant_id
            LEFT JOIN campaign_email_artifacts artifact ON artifact.id=draft.artifact_id
            LEFT JOIN campaign_email_revisions revision ON revision.id=artifact.revision_id
            LEFT JOIN campaign_emails email ON email.id=artifact.email_id
            WHERE draft.campaign_id = %s
            ORDER BY recipient.recipient_type, recipient.email, draft.variant_number
            """,
            (campaign_id,),
        )
        items=list(cursor.fetchall())
        from .campaign_batch_reviews import classification
        for item in items:
            item['review_classification']=classification({'artifacts':{'draft':{
                'generation_mode':item['generation_mode'],'validation_warnings':item['validation_warnings']}}})
        return items


def update_campaign_draft(
    principal: AuthPrincipal,
    draft_id: str,
    payload: OperatorDraftUpdateRequest,
) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute('SELECT model_kind FROM ai_campaign_drafts WHERE id=%s::uuid', (draft_id,))
        source = cursor.fetchone()
        if source and source['model_kind']=='domain_v1':
            raise OperatorRepositoryError('Este contenido es una revisión inmutable; la edición debe crear una nueva revisión.', status_code=409)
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
            WHERE id = %s::uuid AND model_kind='legacy'
              AND approval_status IN ('draft', 'correction_requested', 'rejected')
              AND NOT EXISTS(SELECT 1 FROM campaign_deliveries delivery WHERE delivery.draft_id=ai_campaign_drafts.id)
              AND NOT EXISTS(SELECT 1 FROM campaign_legacy_draft_links l JOIN campaign_email_revisions r
                ON r.email_id=l.email_id WHERE l.legacy_draft_id=ai_campaign_drafts.id AND r.origin<>'legacy_snapshot')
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
        if payload.action=='approved' and len(draft_ids)>1:
            cursor.execute('''SELECT generation_mode,validation_warnings FROM ai_campaign_drafts
                WHERE campaign_id=%s AND id=ANY(%s::uuid[]) FOR UPDATE''',(campaign_id,draft_ids))
            from .campaign_batch_reviews import classification
            if any(classification({'artifacts':{'draft':dict(row)}})=='needs_review' for row in cursor.fetchall()):
                raise OperatorRepositoryError('Las excepciones se aprueban individualmente; excluilas del lote.',status_code=409)
        cursor.execute("SELECT 1 FROM ai_campaign_drafts WHERE campaign_id=%s AND id=ANY(%s::uuid[]) AND model_kind='domain_v1'",
                       (campaign_id, draft_ids))
        if cursor.fetchone():
            raise OperatorRepositoryError('La aprobación de revisiones requiere B07; este lote no admite aprobación legacy.', status_code=409)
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
              AND model_kind='legacy'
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
            cursor.execute("SELECT 1 FROM ai_campaign_drafts WHERE campaign_id=%s AND approval_status<>'approved' LIMIT 1",(campaign_id,))
            campaign_ready = campaign_ready and cursor.fetchone() is None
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
        from .campaign_manifest_schedule import require_legacy_schedule
        require_legacy_schedule(cursor,campaign_id)
        cursor.execute(
            """
            SELECT id, status, start_date, end_date, results_close_at, execution_mode,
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
        if campaign["execution_mode"] != hooklight_mode():
            raise OperatorRepositoryError("La campana no corresponde al modo LOCAL actualmente seleccionado.")
        if campaign["execution_mode"] == "local_live_test":
            raise OperatorRepositoryError("UsÃ¡ la revisiÃ³n final y ENVIAR 1 CORREO REAL en Live test. Activar campaÃ±a no permite envÃ­os live.")
        now = datetime.now(campaign["start_date"].tzinfo)
        if now < campaign["start_date"] or now > campaign["end_date"]:
            raise OperatorRepositoryError("La activacion debe realizarse dentro del periodo institucional autorizado.")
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


def authorize_live_test(
    principal: AuthPrincipal,
    campaign_id: str,
    payload: LiveTestAuthorizationRequest,
) -> dict[str, object]:
    raise OperatorRepositoryError("La autorizaciÃ³n antigua estÃ¡ cerrada. CreÃ¡ una prueba nueva en Live test; el histÃ³rico no se reutiliza.")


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


def close_campaign_results(principal: AuthPrincipal, campaign_id: str, reason: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT id, status, activation_status, tracking_status, results_closed_at,
                   (SELECT COUNT(*) FROM events
                    WHERE campaign_id = campaigns.id AND event_type = 'sent') AS sent_events,
                   end_date, COALESCE(results_close_at, end_date + results_grace_hours * interval '1 hour') AS collection_deadline,
                   NOW() AS checked_at
            FROM campaigns
            WHERE id = %s
            FOR UPDATE
            """,
            (campaign_id,),
        )
        campaign = cursor.fetchone()
        if campaign is None:
            raise OperatorRepositoryError("La campana no existe en la organizacion seleccionada.", status_code=404)
        from .results_window import production_results_pending
        if production_results_pending(campaign.get('end_date'), campaign.get('collection_deadline'), campaign.get('checked_at')):
            raise OperatorRepositoryError('El período de resultados sigue abierto. El informe final se habilita después de completar ese período.')
        if campaign["results_closed_at"] is not None or campaign["tracking_status"] == "closed":
            raise OperatorRepositoryError("Los resultados de la campana ya estan cerrados.")
        if campaign["activation_status"] != "authorized" or campaign["status"] not in {"scheduled", "running"}:
            raise OperatorRepositoryError("Solo una demostracion activada puede cerrarse como exitosa.")
        if not campaign["sent_events"]:
            raise OperatorRepositoryError("Debe existir al menos una entrega LOCAL confirmada antes del cierre.")

        cursor.execute("SELECT 1 FROM campaign_deliveries WHERE campaign_id=%s AND status='claimed' LIMIT 1", (campaign_id,))
        if cursor.fetchone():
            raise OperatorRepositoryError("Hay una entrega en curso o sin confirmar. Debe conciliarse antes del cierre; no se reintentara automaticamente.")

        cursor.execute(
            """
            UPDATE campaign_deliveries
            SET status = 'cancelled',
                failure_reason = 'No realizada luego del cierre exitoso de resultados',
                updated_at = NOW()
            WHERE campaign_id = %s AND status = 'planned'
            """,
            (campaign_id,),
        )
        stopped_deliveries = cursor.rowcount
        cursor.execute(
            """
            UPDATE campaigns
            SET status = 'completed', is_active = FALSE, tracking_status = 'closed',
                completed_at = COALESCE(completed_at, NOW()), results_closed_at = NOW(),
                results_closed_by = %s::uuid, results_close_reason = %s,
                results_close_mode = 'manual_success'
            WHERE id = %s
            RETURNING id, status, is_active, tracking_status, results_closed_at,
                      results_close_mode, results_close_reason
            """,
            (principal.user_id, reason, campaign_id),
        )
        result = cursor.fetchone()
        _audit(
            cursor,
            principal,
            "campaign_results_closed_successfully",
            "campaign",
            campaign_id,
            {"reason": reason, "stopped_deliveries": stopped_deliveries},
        )
        return {**result, "stopped_deliveries": stopped_deliveries}


def load_campaign_monitoring(principal: AuthPrincipal, campaign_id: str, *, email_id=None, revision_id=None) -> dict[str, object]:
    from .campaign_metrics import load_metrics
    with _organization_cursor(principal, read_only=True) as cursor:
        cursor.execute(
            """
            SELECT id, name, status, is_active, activation_status, tracking_status,
                   first_scheduled_email_at, last_scheduled_email_at, results_close_at,
                   results_closed_at, results_close_mode, results_close_reason, execution_mode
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
        cursor.execute("""SELECT transport,COUNT(*) AS count FROM campaign_deliveries
            WHERE campaign_id=%s GROUP BY transport ORDER BY transport""", (campaign_id,))
        transports = list(cursor.fetchall())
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
        cursor.execute("""SELECT event_type,MIN(received_at) AS first_at,MAX(received_at) AS last_at,COUNT(*) AS count
            FROM mailgun_webhook_receipts WHERE campaign_id=%s GROUP BY event_type ORDER BY event_type""", (campaign_id,))
        provider_events = list(cursor.fetchall())
        cursor.execute("""SELECT event_type,MIN(event_time) AT TIME ZONE 'UTC' AS first_at,
            MAX(event_time) AT TIME ZONE 'UTC' AS last_at
            FROM events WHERE campaign_id=%s GROUP BY event_type ORDER BY event_type""", (campaign_id,))
        event_times = list(cursor.fetchall())
        metrics = load_metrics(cursor, principal, campaign_id, email_id=email_id, revision_id=revision_id)
    return {"campaign": campaign, "deliveries": deliveries, "events": events, "recipient_metrics": recipient_metrics,
            "provider_events": provider_events, "event_times": event_times, "metrics": metrics,
            "transports": transports}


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
