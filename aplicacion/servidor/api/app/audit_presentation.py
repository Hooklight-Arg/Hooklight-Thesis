"""Human projection for the platform audit. Source evidence remains immutable."""

import json
import re
from datetime import date

AREAS = {
    "users": "Usuarios y roles", "partners": "Partners", "references": "Referencias",
    "plans": "Planes y productos", "configuration": "Configuración", "operations": "Operaciones",
}
ROLES = {
    "platform_admin": "Administrador", "campaign_manager": "Gerente de campañas",
    "approver": "Aprobador", "analyst": "Analista", "member": "Miembro",
    "partner_admin": "Administrador partner", "partner_manager": "Gestor partner",
    "partner_analyst": "Analista partner", "system": "Sistema",
    "historical": "Identidad histórica", "installation": "Instalación",
}
ACTIONS = {
    "brand_source_rechecked": "Volvió a comprobar una fuente del catálogo",
    "brand_submission_reviewed": "Revisó una referencia del catálogo",
    "activate_manifest_execution": "Activó la ejecución programada",
    "approve_revision": "Aprobó una revisión de correo",
    "brand_catalog_import": "Importó el catálogo de sistemas",
    "campaign_activation_authorized": "Autorizó la activación de la campaña",
    "campaign_automatic_draft_reused": "Vinculó una campaña existente a la aprobación",
    "campaign_automatically_prepared": "Preparó una campaña para revisión",
    "campaign_created": "Creó una campaña",
    "campaign_deactivated": "Desactivó la campaña",
    "campaign_deleted": "Eliminó la campaña",
    "campaign_draft_corrected": "Corrigió un borrador de correo",
    "campaign_drafts_approved": "Aprobó los borradores de la campaña",
    "campaign_drafts_correction_requested": "Pidió correcciones en los borradores de la campaña",
    "campaign_drafts_generated": "Generó borradores para la campaña",
    "campaign_drafts_rejected": "Rechazó los borradores de la campaña",
    "campaign_preferences_updated": "Cambió las preferencias de la campaña",
    "campaign_programming_edited": "Editó la programación de la campaña",
    "campaign_results_closed_successfully": "Cerró los resultados de la campaña",
    "individual_report.generated": "Generó informes individuales",
    "campaign_settings_updated": "Actualizó la configuración de la campaña",
    "campaign_started": "Inició la campaña",
    "confirm_schedule": "Confirmó la programación",
    "create_email": "Creó un correo de campaña",
    "deselect_execution": "Retiró la selección de contenido para el envío",
    "edit_revision": "Editó una revisión de correo",
    "generate_revision": "Generó una revisión de correo",
    "guard_disabled": "Deshabilitó Guard para analizar correos",
    "guard_enabled": "Habilitó Guard para analizar correos",
    "individual_detail_viewed": "Consultó datos de la solicitud",
    "institutional_request_linked": "Vinculó una solicitud institucional",
    "intake_approved": "Aprobó la solicitud de ingreso",
    "intake_correction_requested": "Pidió correcciones en la solicitud de ingreso",
    "intake_rejected": "Rechazó la solicitud de ingreso",
    "live_test_client_session_opened": "Abrió una sesión de prueba autorizada",
    "live_test_content_approved_no_send": "Aprobó el contenido de la prueba sin enviar",
    "live_test_created_without_sending": "Creó una prueba autorizada sin enviar",
    "live_test_send_explicitly_confirmed": "Confirmó explícitamente el envío de prueba",
    "live_test_single_recipient_authorized": "Autorizó al destinatario de la prueba",
    "local_admin_bootstrap": "Preparó el acceso de administración LOCAL",
    "local_real_execution_requested": "Solicitó el envío de una prueba",
    "organization_archive": "Archivó la organización",
    "organization_archive_migrated": "Archivó la organización que estaba en Papelera",
    "organization_archive_migration_reverted": "Revirtió el traslado de la organización desde Papelera",
    "organization_created": "Creó una organización",
    "organization_profile_edited": "Editó el perfil de la organización",
    "organization_purge": "Ocultó la organización con la baja anterior del panel",
    "organization_restore": "Restauró la organización",
    "organization_trash": "Movió la organización a la antigua Papelera",
    "phishing_researched": "Completó la investigación para un correo de campaña",
    "reject_revision": "Rechazó una revisión de correo",
    "rename_campaign": "Cambió el nombre de la campaña",
    "rename_email": "Cambió el nombre del correo",
    "rename_organization": "Cambió el nombre de la organización",
    "replace_recipients": "Reemplazó la lista de destinatarios",
    "request_correction": "Pidió correcciones en una revisión",
    "select_execution": "Seleccionó las revisiones para ejecutar",
    "simulation_request_edited": "Editó la solicitud de simulación",
    "system_approved": "Aprobó automáticamente la campaña",
    "system_correction_requested": "Pidió correcciones en un sistema",
    "system_rejected": "Rechazó un sistema",
    "workbook_conflict_resolved": "Eligió la versión de la planilla para sincronizar",
    "operator_entered_client": "Ingresó al espacio de un cliente",
    "operator_entered_internal_workspace": "Ingresó a Equipo Hooklight",
    "operator_access_changed": "Actualizó el acceso de un operador",
    "subscriber_evaluation_changed": "Cambió el acceso de evaluación",
    "operator_role_update": "Cambió el rol de un operador",
    "operator_revoked": "Revocó el acceso de un operador",
    "operator_created": "Incorporó una persona al Equipo Hooklight",
    "organization_permanently_deleted": "Eliminó definitivamente la organización",
    "analysis_academy_migration_applied": "Aplicó la migración de análisis y Academy",
    "password_recovery_requested": "Solicitó recuperar la contraseña",
    "password_recovery_changed": "Cambió la contraseña mediante recupero",
    "partner_enrollment_invited": "Invitó a un partner a inscribirse",
    "partner_enrollment_resent": "Reenvió la invitación de inscripción de un partner",
    "partner_enrollment_revoked": "Revocó la invitación de inscripción de un partner",
    "partner_enrollment_approved": "Aprobó la inscripción de un partner",
    "partner_enrollment_rejected": "Rechazó la inscripción de un partner",
    "partner_enrollment_activation_resent": "Reenvió la activación de la cuenta de un partner",
    "defense-seed-20261106-v1": "Preparó los datos de demostración",
    "defense_seed_applied": "Completó la preparación de los datos de demostración",
    "defense_seed_archive_completed": "Aplicó el archivado de organizaciones para la demostración",
    "defense_seed_archive_reverted": "Revirtió el archivado de organizaciones para la demostración",
    "demo_seed_v3_apply": "Actualizó los datos de demostración",
    "demo_seed_v3_rollback": "Restauró los datos de demostración anteriores",
    "config_selftest": "Ejecutó una verificación temporal de Configuración",
    "installation:configuration_selftest_create": "Preparó la verificación temporal de Configuración",
    "installation:configuration_selftest_cleanup": "Retiró el acceso temporal de la verificación de Configuración",
    "INSTALL:/personal-administrators": "Preparó los accesos personales de administración",
    "POST:/v1/platform/configuration/password": "Cambió la contraseña de su cuenta",
    "PUT:/v1/platform/configuration": "Actualizó la configuración",
    "system_config_update": "Actualizó la configuración",
    "subscription_migration_auto_assigned": "Asignó planes por migración",
    "plan_auto_assign": "Asignó planes por migración",
    "Registro histórico": "Conservó un registro histórico",
    "partner.client.created": "Creó un cliente del partner",
    "partner_commercial_updated": "Actualizó el tipo comercial del partner",
    "partner.organization.linked": "Vinculó una organización al partner",
    "INSERT": "Creó un registro",
    "UPDATE": "Actualizó un registro",
    "DELETE": "Eliminó un registro",
    "live_test_attention": "Marcó una prueba para revisión",
    "local_real_execution_failed": "Detectó un fallo de ejecución",
    "campaign_automation_failed": "Detectó un fallo de automatización",
    "campaign_activation_blocked": "Bloqueó la activación de la campaña",
    "workbook_sync_conflict": "Detectó un conflicto al sincronizar la planilla",
}
EDITED_RESOURCES = {
    "campaign_deleted": "campaign_name",
    "campaign_preferences_updated": "campaign_name",
    "campaign_programming_edited": "campaign_name",
    "organization_profile_edited": "organization_name",
    "simulation_request_edited": "request_name",
}
CONTEXT_SUMMARIES = {
    "campaign_deleted": "Eliminó una campaña",
    "campaign_preferences_updated": "Cambió las preferencias de una campaña",
    "campaign_programming_edited": "Editó la programación de una campaña",
    "simulation_request_edited": "Editó una solicitud de simulación",
}
RESOURCE_NAME_KEYS = {
    "campaign": "campaign_name", "campaigns": "campaign_name",
    "organization": "organization_name", "organizations": "organization_name",
}
CAMPAIGN_HOURS = {"preferred_start": "Inicio de la franja de envío", "preferred_end": "Fin de la franja de envío"}
EDITED_FIELDS = {
    "campaign_preferences_updated": CAMPAIGN_HOURS,
    "campaign_programming_edited": {
        **CAMPAIGN_HOURS, "allowed_start_date": "Fecha de inicio", "allowed_end_date": "Fecha de fin",
    },
    "organization_profile_edited": {
        "industry": "Rubro", "country": "País", "province": "Provincia", "department": "Departamento",
        "domain": "Dominio corporativo", "employees": "Cantidad estimada de empleados",
    },
    "simulation_request_edited": {"start": "Fecha de inicio", "end": "Fecha de fin", "brands": "Marcas autorizadas"},
}
FIELDS = {
    "email_transport": "Modo de envío", "analysis_ai": "IA de refuerzo",
    "ai_provider": "Proveedor de IA", "search_provider": "Proveedor de búsqueda",
    "admin_notifications": "Notificaciones administrativas", "allowed_start": "Inicio del horario permitido",
    "allowed_end": "Fin del horario permitido", "work_start": "Inicio de la jornada",
    "work_end": "Fin de la jornada", "daily_max": "Máximo diario", "weekly_min": "Mínimo semanal",
    "weekly_max": "Máximo semanal", "results_hours": "Horas para resultados", "timezone": "Zona horaria",
    "holidays_mode": "Calendario de feriados", "holiday_extras": "Excepciones de feriados",
    "role": "Rol", "platform_role": "Rol de plataforma", "is_active": "Acceso activo",
    "platform_operator_active": "Acceso de operador activo", "operator_scope_restricted": "Alcance restringido",
    "scope_restricted": "Alcance restringido", "scopes": "Clientes permitidos", "email": "Correo", "display_name": "Nombre",
    "unlimited_product_usage": "Uso ilimitado", "evaluation": "Cuenta de evaluación",
    "name": "Nombre", "canonical_name": "Nombre del catálogo", "organization_name": "Organización",
    "plan": "Plan", "plan_code": "Plan", "plan_key": "Plan", "assigned_plan": "Plan",
    "product": "Producto", "product_code": "Producto", "enabled": "Habilitado",
    "status": "Estado", "state": "Estado", "decision": "Decisión", "reason": "Motivo",
    "classification": "Clasificación", "archived": "Archivada", "subscription_id": "Suscripción",
    "email_analysis_enabled": "Análisis de correo", "verification": "Verificación",
    "commercial_reference": "Referencia comercial", "valid_from": "Vigente desde",
    "valid_until": "Vigente hasta", "daily_limit": "Límite diario", "monthly_limit": "Límite mensual",
    "quota": "Cupo", "schedule_timezone": "Zona horaria de la agenda",
    "individual_detail_allowed": "Detalle individual permitido", "removed_at": "Fecha de revocación",
}
VALUES = {
    **ROLES, "mailpit": "Mailpit", "mailgun": "Mailgun", "groq": "Groq", "brave": "Brave",
    "none": "Ninguno", "brand": "Según la marca", "all": "Todos", "approved": "Aprobada",
    "rejected": "Rechazada", "pending_review": "Pendiente de revisión", "active": "Activo",
    "inactive": "Inactivo", "simulation": "Simulator", "simulator": "Simulator", "guard": "Guard",
    "archived": "Archivada", "trash": "En Papelera",
    "verify": "Verify", "academy": "Academy", "pro": "Pro", "enterprise": "Enterprise",
    "free": "Gratis", "individual": "Individual", "clients": "Clientes", "clientes": "Clientes",
}
RESOURCES = {
    "campaign": "Campaña", "campaigns": "Campañas", "organization": "Organización",
    "organizations": "Organizaciones", "app_users": "Cuenta de usuario",
    "organization_memberships": "Acceso a una organización", "platform_configuration": "Configuración",
    "platform_operator": "Acceso de operador", "platform_operator_removals": "Revocación de acceso", "operator_scopes": "Alcance de operador",
    "organization_entitlements": "Acceso a productos de una organización",
    "entitlement_subscribers": "Suscripción", "organization_classifications": "Clasificación de la organización",
    "simulation_workbook_sync": "Sincronización de la planilla", "schema_migration": "Migración de base de datos",
    "hooklight_schema_migrations": "Migración de base de datos", "defense_seed": "Datos de demostración",
    "campaign_email_revision": "Revisión de correo", "campaign_email": "Correo de campaña",
    "campaign_revision_reviews": "Revisión de campaña", "brand_catalog": "Catálogo de marcas",
    "brand_reference_reviews": "Revisión de referencia",
    "intake_submission": "Solicitud de simulación",
}
SELFTESTS = ("config_selftest", "installation:configuration_selftest_create", "installation:configuration_selftest_cleanup")


def value_label(value):
    if value is None:
        return "Sin valor"
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, list):
        return ", ".join(value_label(item) for item in value) or "Ninguno"
    if isinstance(value, dict):
        return " · ".join(f"{key} — {value_label(item)}" for key, item in value.items()) or "Ninguna"
    value = str(value)
    return VALUES.get(value, value.replace("_", " ").capitalize() if re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+", value) else value)


def display_change(key, value):
    if key == "scopes" and isinstance(value, list):
        return ", ".join(str(scope.get("name") or scope.get("organization_name") or scope.get("organization_id"))
                         for scope in value if isinstance(scope, dict)) or "Sin clientes seleccionados"
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value).strftime("%d/%m/%Y")
        except ValueError:
            pass
    return value_label(value)


def change_values(details):
    before, after = details.get("before"), details.get("after")
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    before = {**(before.get("document") or {}), **before} if isinstance(before.get("document"), dict) else before
    after = {**(after.get("document") or {}), **after} if isinstance(after.get("document"), dict) else after
    return before, after


def resource_name(row, details, before, after):
    action, resource = row["action"], row["resource_type"]
    key = EDITED_RESOURCES.get(action) or RESOURCE_NAME_KEYS.get(resource)
    if not key:
        return None
    names = (
        details.get(key), details.get("resource_name"), details.get("target_name"),
        after.get(key), after.get("name"), before.get(key), before.get("name"),
        details.get("name"), row.get("current_campaign_name"),
        row.get("company") if key == "organization_name" else None,
    )
    return next((value.strip() for value in names if isinstance(value, str) and value.strip()), None)


def describe(row):
    details = row.get("details") or {}
    before, after = change_values(details)
    action = row["action"]
    resource = row["resource_type"]
    fields = FIELDS | EDITED_FIELDS.get(action, {})
    keys = [key for key in fields if (key in before or key in after) and before.get(key) != after.get(key)]
    changes = [{"field": fields[key], "before": display_change(key, before.get(key)), "after": display_change(key, after.get(key))}
               for key in keys]
    if action=='brand_submission_reviewed':
        changes += [{"field":"Verificación manual","before":"Sin decisión","after":"Sí" if details.get('manual_verification') else "No"},
                    {"field":"Motivo de la revisión","before":"Sin decisión","after":details.get('manual_reason') or details.get('notes') or 'Sin motivo'}]
    summary = ACTIONS.get(action)
    if action=='brand_submission_reviewed':
        summary=('Aprobó un caso real' if details.get('decision')=='approved' else 'Rechazó una referencia')+(' · verificación manual' if details.get('manual_verification') else '')
    if action in {"PUT:/v1/platform/configuration", "system_config_update"}:
        if "email_transport" in keys:
            summary = f"Cambió el modo de envío: {value_label(before.get('email_transport'))} → {value_label(after.get('email_transport'))}"
        elif "analysis_ai" in keys:
            summary = f"{'Activó' if after['analysis_ai'] else 'Desactivó'} la IA de refuerzo en el análisis"
        elif len(keys) == 1:
            summary = f"Cambió {FIELDS[keys[0]].lower()}: {changes[0]['before']} → {changes[0]['after']}"
    elif action in {"operator_role_update", "operator_access_changed"} or action.startswith("PATCH:/v1/platform/users/"):
        role = next((key for key in ("platform_role", "role") if key in keys), None)
        target = (after.get("display_name") or before.get("display_name") or details.get("target_name")
                  or after.get("email") or before.get("email") or details.get("target_email") or row.get("target_name"))
        if role:
            subject = f"el rol de {target}" if target else "el rol de un operador"
            summary = f"Cambió {subject}: {value_label(before.get(role))} → {value_label(after.get(role))}"
        elif "unlimited_product_usage" in keys:
            summary = f"{'Habilitó' if after['unlimited_product_usage'] else 'Deshabilitó'} el uso ilimitado"
            if target:
                summary += f" para {target}"
        elif after.get("is_active") is False or after.get("platform_operator_active") is False:
            summary = "Suspendió el acceso de un operador"
        elif after.get("is_active") is True or after.get("platform_operator_active") is True:
            summary = "Reactivó el acceso de un operador"
        else:
            summary = "Actualizó el acceso de un operador"
    elif action == "operator_entered_internal_workspace":
        summary = f"Ingresó a «{row.get('company') or 'Equipo Hooklight'}»"
    elif action == "operator_entered_team_support":
        summary = f"Entró en modo soporte para «{row.get('company') or 'Organización'}»"
    elif action == "operator_used_product" and details.get("product") in {"Guard", "Verify", "Academy"}:
        scope = row.get("company") or 'Equipo Hooklight'
        mode = "en modo soporte para" if details.get("scope") == "client_support" else "en"
        summary = f"Usó {details['product']} {mode} «{scope}»"
    elif action.startswith("DELETE:") and action.endswith("/permanent-deletion"):
        summary = "Eliminó datos operativos" if details.get("operation") == "DELETE" else "Desvinculó una referencia histórica"
    elif action in {"INSERT", "UPDATE", "DELETE", "Registro histórico"} and resource in RESOURCES:
        summary = f"{summary}: {RESOURCES[resource].lower()}"
    elif not summary and resource == "platform_operator_removals":
        summary = "Revocó el acceso de un operador"
    elif not summary and after.get("decision") in {"approved", "rejected"} and row["category"] == "references":
        summary = "Aprobó una referencia" if after["decision"] == "approved" else "Rechazó una referencia"
    if summary and action not in {"operator_entered_internal_workspace","operator_entered_team_support","operator_used_product"} and (action in EDITED_RESOURCES or resource in RESOURCE_NAME_KEYS):
        name = resource_name(row, details, before, after)
        if name:
            summary = f"{summary} «{name}»"
        elif row.get("company") and action in CONTEXT_SUMMARIES:
            summary = f"{CONTEXT_SUMMARIES[action]} de «{row['company']}»"
    return {
        "summary": summary or f"Registró una operación de {AREAS[row['category']].lower()}",
        "changes": changes,
        "resource": RESOURCES.get(resource, "Registro de " + AREAS[row["category"]].lower()),
        "role": ROLES.get(row["actor_role"], "Rol no identificado"),
    }

# Query only the rows required for the page; grouping and totals use the same snapshot.
# The legacy API continues to return individual records by default.
GROUPED_HISTORY = """
, source AS (
    SELECT history.*, coalesce(
        nullif(details->>'batch_id',''),nullif(details->>'correlation_id',''),
        nullif(details->>'request_id',''),nullif(details->>'migration_key',''),operation_request_id
    ) AS batch FROM history
), display AS (
    SELECT source.*,coalesce(organization_name_snapshot,o.name) AS company,c.name AS current_campaign_name,
           source.organization_id IS NOT NULL AND o.id IS NULL AS organization_deleted,
           coalesce(actor_kind,'') IN ('system','technical')
             OR coalesce(actor_role,'')='system'
             OR lower(coalesce(actor_email,'')) IN ('sistema','system')
             OR action=ANY(%s) OR lower(coalesce(actor_name,''))='verificación temporal de configuración' AS automatic
    FROM source LEFT JOIN organizations o ON o.id=source.organization_id
    LEFT JOIN campaigns c ON source.resource_type IN ('campaign','campaigns')
         AND c.id=source.resource_id AND c.organization_id=source.organization_id
)
"""

ATTENTION = """(
    details->>'requires_review'='true' OR details->>'requires_attention'='true' OR details->>'needs_review'='true'
    OR details->'after'->>'requires_review'='true' OR details->'after'->>'requires_attention'='true'
    OR details->'after'->>'needs_review'='true'
    OR ARRAY[details->>'state',details->>'status',details->'after'->>'state',details->'after'->>'status']
       && ARRAY['pending_review','review_required','requires_review','requires_attention','attention_required',
                'failed','failed_or_uncertain','accepted_unconfirmed']
    OR action IN ('live_test_attention','local_real_execution_failed','campaign_automation_failed',
                  'campaign_activation_blocked','workbook_sync_conflict')
)"""

GROUPING = """
, keyed AS (
    SELECT filtered.*, jsonb_build_array(action,category,resource_type,actor_user_id,
          CASE WHEN actor_user_id IS NULL THEN actor_email END,actor_kind,actor_role,automatic) AS signature
    FROM filtered
), sequenced AS (
    SELECT keyed.*, lag(jsonb_build_array(signature, date_trunc('minute',occurred_at),resource_id,
            organization_id,details,batch)) OVER timeline IS NOT DISTINCT FROM
            jsonb_build_array(signature,date_trunc('minute',occurred_at),resource_id,organization_id,details,NULL)
            AND batch IS NULL AS repeated
    FROM keyed WINDOW timeline AS (ORDER BY occurred_at,id)
), runs AS (
    SELECT sequenced.*, count(*) FILTER (WHERE NOT repeated) OVER (ORDER BY occurred_at,id) AS run
    FROM sequenced
), grouped AS (
    SELECT runs.*, CASE WHEN batch IS NOT NULL THEN jsonb_build_array(signature,batch)
                        ELSE jsonb_build_array(run) END AS group_key
    FROM runs
), summaries AS (
    SELECT group_key, max(occurred_at) AS latest,min(occurred_at) AS earliest,
           count(*) AS event_count,count(DISTINCT organization_id) AS organization_count,
           count(DISTINCT details)>1 AS mixed_details, count(DISTINCT resource_id) AS resource_count
    FROM grouped GROUP BY group_key
), page AS (
    SELECT summaries.*,count(*) OVER () AS total
    FROM summaries ORDER BY {ordering} LIMIT %s OFFSET %s
)
SELECT entry.*, coalesce(target.display_name,target.email) AS target_name, page.event_count,page.organization_count,page.mixed_details,page.resource_count,page.earliest,page.latest,page.total,
    CASE WHEN page.event_count>1 THEN (
        SELECT jsonb_agg(to_jsonb(affected) ORDER BY company,organization_id)
        FROM (
            SELECT organization_id, max(company) AS company,bool_or(organization_deleted) AS deleted,
                   count(*) AS events,
                   array_remove(array_agg(DISTINCT coalesce(details->'after'->>'plan',details->'after'->>'plan_code',
                       details->'after'->>'plan_key',details->'after'->>'assigned_plan')),NULL) AS plans
            FROM grouped
            WHERE group_key=page.group_key AND organization_id IS NOT NULL
            GROUP BY organization_id
        ) affected
    ) END AS affected
FROM page CROSS JOIN LATERAL (
    SELECT * FROM grouped WHERE group_key=page.group_key ORDER BY occurred_at DESC,id DESC LIMIT 1
) entry LEFT JOIN app_users target ON target.id=CASE
    WHEN entry.resource_type IN ('platform_operator','app_users')
    THEN CASE WHEN entry.resource_id ~* '^[0-9a-f]{{8}}(-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}$'
              THEN entry.resource_id::uuid END
    WHEN entry.action LIKE 'PATCH:/v1/platform/users/%%'
    THEN CASE WHEN split_part(entry.action,'/',5) ~* '^[0-9a-f]{{8}}(-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}$'
              THEN split_part(entry.action,'/',5)::uuid END
END
ORDER BY {page_ordering}
"""


def grouped_audit(cursor, history, *, category, user_id, limit, offset, include_automatic,
                  actor_kind, date_from, date_to, q, role, order, redact):
    base = history + GROUPED_HISTORY
    args = [list(SELFTESTS)]
    conditions = ["true"]
    for column, value in (("category", category), ("actor_kind", actor_kind),
                          ("actor_user_id", user_id), ("actor_role", role)):
        if value and value != "all":
            conditions.append(f"{column}=%s")
            args.append(value)
    if not include_automatic:
        conditions.append(f"(NOT automatic OR coalesce({ATTENTION},false))")
    if date_from:
        conditions.append("occurred_at >= (%s::date::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires')")
        args.append(date_from)
    if date_to:
        conditions.append("occurred_at < ((%s::date+1)::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires')")
        args.append(date_to)
    if q.strip():
        conditions.append("""translate(lower(concat_ws(' ', action, labels.actions->>action,
            labels.areas->>category, labels.resources->>resource_type, resource_type, resource_id,
            company,current_campaign_name,details->>'campaign_name',details->>'organization_name',
            details->>'request_name',details->>'resource_name',details->>'target_name',details->>'name',
            organization_id::text,actor_name,actor_email,
            CASE WHEN action LIKE 'PATCH:/v1/platform/users/%%' THEN 'Cambió el rol Actualizó el acceso Suspendió Reactivó' END,
            CASE WHEN action IN ('operator_role_update','operator_access_changed') THEN 'Cambió el rol' END,
            CASE WHEN (details->'before'->'document' ? 'email_transport' OR details->'before' ? 'email_transport')
              AND coalesce(details->'before'->'document'->'email_transport',details->'before'->'email_transport')
                IS DISTINCT FROM coalesce(details->'after'->'document'->'email_transport',details->'after'->'email_transport')
              THEN 'Cambió el modo de envío' END,
            CASE WHEN coalesce(details->'before'->'document'->'analysis_ai',details->'before'->'analysis_ai')
                IS DISTINCT FROM coalesce(details->'after'->'document'->'analysis_ai',details->'after'->'analysis_ai')
              THEN 'Activó Desactivó la IA de refuerzo en el análisis' END,
            (SELECT string_agg(concat_ws(' ',labels.fields->>key,labels.values->>old,labels.values->>new,old,new),' ')
              FROM (SELECT key,coalesce(details->'before'->'document'->>key,details->'before'->>key) AS old,
                               coalesce(details->'after'->'document'->>key,details->'after'->>key) AS new
                    FROM jsonb_object_keys(labels.fields) AS key) changed
              WHERE old IS DISTINCT FROM new)
            )), 'áéíóúü','aeiouu') LIKE %s""")
        joins = " CROSS JOIN (SELECT %s::jsonb actions,%s::jsonb areas,%s::jsonb resources,%s::jsonb fields,%s::jsonb values) labels"
        args[1:1] = [json.dumps(mapping) for mapping in (ACTIONS, AREAS, RESOURCES, FIELDS, VALUES)]
        needle = q.strip().lower().translate(str.maketrans("áéíóúü", "aeiouu"))
        args.append("%" + needle.replace("\\","\\\\").replace("%","\\%").replace("_","\\_") + "%")
    else:
        joins = ""
    filtered = base + ", filtered AS (SELECT display.* FROM display" + joins + " WHERE " + " AND ".join(conditions) + ")"
    direction = "ASC" if order == "oldest" else "DESC"
    timestamp = "earliest" if order == "oldest" else "latest"
    # The same order is used inside page and when returning it.
    ordering = f"{timestamp} {direction}, group_key {direction}"
    statement = GROUPING.format(ordering=ordering, page_ordering=f"page.{timestamp} {direction}, page.group_key {direction}")
    rows = cursor.execute(filtered + statement, (*args, limit, offset)).fetchall()
    total = rows[0]["total"] if rows else 0
    if not rows and offset:
        count_statement = GROUPING.split(", page AS (", 1)[0] + " SELECT count(*) AS total FROM summaries"
        total = cursor.execute(filtered + count_statement, args).fetchone()["total"]
    people = cursor.execute(history + """
        SELECT actor_user_id::text AS id,max(actor_name) AS name,max(actor_email) AS email,
               array_remove(array_agg(DISTINCT actor_role),NULL) AS roles
        FROM history WHERE actor_user_id IS NOT NULL AND actor_kind='user'
        GROUP BY actor_user_id ORDER BY lower(max(actor_name)),actor_user_id
    """).fetchall()
    items = []
    for row in rows:
        row["details"] = redact(row["details"])
        human = describe(row)
        if row["mixed_details"]:
            human["changes"] = []
        if row["mixed_details"] or row["resource_count"] > 1 or row["organization_count"] > 1:
            if row["action"] not in {"subscription_migration_auto_assigned","plan_auto_assign"}:
                human["summary"] = ACTIONS.get(row["action"], f"Registró una operación de {AREAS[row['category']].lower()}")
        affected = row["affected"] or []
        for organization in affected:
            organization["plans"] = [value_label(plan) for plan in organization["plans"]]
        items.append({**{key: row[key] for key in (
            "id","occurred_at","actor_user_id","actor_name","actor_email","actor_role","actor_kind",
            "category","organization_id","company","organization_deleted","resource_id","automatic",
            "event_count","organization_count","earliest","latest","mixed_details","resource_count"
        )}, **human, "affected": affected, "area": AREAS[row["category"]]})
    roles = {role: ROLES[role] for role in ("platform_admin", "campaign_manager", "approver", "analyst")}
    roles.update({role: ROLES.get(role,"Rol no identificado") for person in people for role in person["roles"]})
    return dict(items=items,total=total,limit=limit,offset=offset,has_more=offset+len(rows)<total,users=people,roles=roles)
