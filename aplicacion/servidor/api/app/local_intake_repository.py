from .admin_audit import system_connect as audited_connect
import json
import os
from uuid import uuid4

from .brand_matching import normalize_brand_name
from .models import IntakeSubmissionRequest


class LocalIntakePersistenceError(RuntimeError):
    pass


def match_catalog_id(cursor, normalized_name):
    cursor.execute('''SELECT CASE WHEN COUNT(*) = 1 THEN MIN(id::text)::uuid END
        FROM (SELECT id FROM brand_catalog WHERE normalized_name = %s
              UNION SELECT brand_id AS id FROM brand_aliases WHERE normalized_alias = %s) candidates''',
        (normalized_name, normalized_name))
    return cursor.fetchone()[0]


def persist_local_intake(payload: IntakeSubmissionRequest) -> str:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise LocalIntakePersistenceError("La base de datos LOCAL no esta configurada.")

    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - included in the runtime image
        raise LocalIntakePersistenceError("El controlador de PostgreSQL no esta disponible.") from exc

    submission_id = str(uuid4())
    organization_id = str(uuid4())
    campaign_id = f"intake-{submission_id}"
    body = payload.model_dump(mode="json")
    authority_first_name, authority_last_name = _split_contact_name(payload.contact_name)
    authorized_systems = ", ".join(system.name for system in payload.systems)

    try:
        with audited_connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (organization_id,))
                cursor.execute(
                    """
                    INSERT INTO organizations (
                      id, name, industry, country, province, corporate_domain
                    ) VALUES (%s::uuid, %s, %s, %s, %s, %s)
                    """,
                    (
                        organization_id,
                        payload.organization_name,
                        payload.organization_sector,
                        payload.organization_country,
                        payload.organization_province,
                        payload.organization_domain,
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO organization_authorizations (
                      id, organization_id, authority_first_name, authority_last_name,
                      authority_role, authority_email, authorization_confirmed,
                      authorized_scope, allowed_start_date, allowed_end_date,
                      authorized_brand_names, notes, accepts_no_real_credentials,
                      accepts_educational_use, accepts_aggregate_reporting,
                      accepts_data_minimization, anonymized_reporting,
                      individual_detail_allowed, individual_detail_requires_reason
                    ) VALUES (
                      %s::uuid, %s::uuid, %s, %s, %s, %s, TRUE,
                      'simulacion_controlada_de_phishing',
                      hooklight_campaign_window_start(%s::date),
                      hooklight_campaign_window_end(%s::date),
                      %s, %s, %s, %s, %s, %s, TRUE, FALSE, TRUE
                    )
                    """,
                    (
                        submission_id,
                        organization_id,
                        authority_first_name,
                        authority_last_name,
                        payload.contact_role,
                        str(payload.contact_email).lower(),
                        payload.allowed_start_date,
                        payload.allowed_end_date,
                        authorized_systems,
                        payload.campaign_goal,
                        payload.accepts_no_real_credentials,
                        payload.accepts_educational_use,
                        payload.accepts_aggregate_reporting,
                        payload.accepts_data_minimization,
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO intake_submissions (
                      id, organization_id, contact_name, contact_role, contact_email,
                      payload, processing_status, processed_at, operator_review_status
                    ) VALUES (
                      %s::uuid, %s::uuid, %s, %s, %s, %s::jsonb,
                      'completed', NOW(), 'pending'
                    )
                    """,
                    (
                        submission_id,
                        organization_id,
                        payload.contact_name,
                        payload.contact_role,
                        str(payload.contact_email).lower(),
                        json.dumps(body, ensure_ascii=False),
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO campaigns (
                      id, name, description, is_active, start_date, end_date,
                      organization_id, authorization_id, campaign_goal, difficulty,
                      status, schedule_timezone, activation_status, tracking_status
                    ) VALUES (
                      %s, %s, %s, FALSE,
                      hooklight_campaign_window_start(%s::date),
                      hooklight_campaign_window_end(%s::date),
                      %s::uuid, %s::uuid, %s, %s, 'draft',
                      'America/Argentina/Buenos_Aires', 'pending', 'pending'
                    )
                    """,
                    (
                        campaign_id,
                        f"Piloto Hooklight - {payload.organization_name}",
                        "Campana originada por autorizacion institucional LOCAL",
                        payload.allowed_start_date,
                        payload.allowed_end_date,
                        organization_id,
                        submission_id,
                        payload.campaign_goal,
                        payload.campaign_difficulty,
                    ),
                )
                for system in payload.systems:
                    normalized_name = normalize_brand_name(system.name)
                    brand_id = match_catalog_id(cursor, normalized_name)
                    cursor.execute(
                        """
                        INSERT INTO company_systems (
                          id, organization_id, brand_id, submitted_name, normalized_submitted_name,
                          sector, system_visibility, declared_usage, local_context,
                          effective_context, approval_status
                        ) VALUES (
                          %s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s,
                          'pending_review'
                        )
                        """,
                        (
                            str(uuid4()),
                            organization_id,
                            brand_id,
                            system.name,
                            normalized_name,
                            system.sector,
                            system.visibility,
                            system.declared_usage,
                            system.declared_usage,
                            system.declared_usage,
                        ),
                    )
    except Exception as exc:
        raise LocalIntakePersistenceError("No se pudo registrar la solicitud en el entorno LOCAL.") from exc

    # PostgreSQL remains authoritative if Excel is open; the worker retries the sync.
    from .simulation_workbook_sync import try_sync_simulation_workbook
    try_sync_simulation_workbook()
    return submission_id


def _split_contact_name(value: str) -> tuple[str, str]:
    parts = value.strip().split(maxsplit=1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def _normalized_name(value: str) -> str:
    return normalize_brand_name(value)
