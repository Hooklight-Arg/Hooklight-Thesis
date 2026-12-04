"""B02 directory and explicit metadata review; no organization/evidence rewrites."""
from .admin_audit import system_connect as audited_connect
import os

from .operator_repository import OperatorRepositoryError, _organization_cursor


def load_organization_directory(principal, *, include_tests=False, include_archived=False,
                                classification=None, search="", limit=50, offset=0):
    import psycopg

    try:
        with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"]) as connection:
            row = connection.execute("""
                WITH visible AS MATERIALIZED (
                  SELECT * FROM hooklight_organization_directory(%s::uuid)
                ), filtered AS (
                  SELECT * FROM visible
                  WHERE (%s OR classification IN ('operational','unclassified'))
                    AND (%s OR NOT archived)
                    AND (%s::text IS NULL OR classification=%s)
                    AND strpos(lower(organization_name),lower(%s))>0
                ), page AS (
                  SELECT * FROM filtered ORDER BY organization_name,organization_id LIMIT %s OFFSET %s
                )
                SELECT jsonb_build_object(
                  'organizations',COALESCE((SELECT jsonb_agg(to_jsonb(p)-'alerts' ORDER BY organization_name,organization_id) FROM page p),'[]'),
                  'total',(SELECT count(*) FROM filtered),
                  'selected_organization',(SELECT to_jsonb(v)-'alerts' FROM visible v WHERE organization_id=%s::uuid),
                  'alerts',COALESCE((SELECT jsonb_agg(jsonb_build_object(
                    'organization_id',v.organization_id,'organization_name',v.organization_name,
                    'campaign_id',a->>'campaign_id','state',a->>'state','campaign_status',a->>'campaign_status')
                    ORDER BY v.organization_name,a->>'campaign_id')
                    FROM visible v CROSS JOIN LATERAL jsonb_array_elements(v.alerts) a),'[]')
                )
            """, (principal.user_id, include_tests, include_archived, classification, classification,
                  search, limit, offset, principal.organization_id)).fetchone()
    except Exception as exc:
        raise OperatorRepositoryError("No se pudo consultar el directorio de organizaciones.", status_code=503) from exc
    result = row[0]
    result.update(selected_organization_id=principal.organization_id, limit=limit, offset=offset,
                  filters={"include_tests": include_tests, "include_archived": include_archived,
                           "classification": classification, "search": search})
    return result


def update_organization_classification(principal, organization_id, payload):
    if principal.role != "platform_admin" or str(organization_id) != principal.organization_id:
        raise OperatorRepositoryError("Seleccioná una organización autorizada como administrador.", status_code=403)
    try:
        with _organization_cursor(principal) as cursor:
            cursor.execute("SELECT set_config('hooklight.actor_user_id', %s, TRUE)", (principal.user_id,))
            try:
                cursor.execute("SELECT hooklight_update_organization_classification(%s::uuid,%s::uuid,%s,%s,%s,%s) AS metadata",
                               (principal.user_id, str(organization_id), payload.expected_version,
                                payload.classification, payload.archived, payload.reason))
            except Exception as exc:
                status = {"42501": 403, "40001": 409, "P0002": 404, "22023": 422}.get(getattr(exc, "sqlstate", None))
                if status:
                    raise OperatorRepositoryError("Clasificación no actualizada; verificá permiso, versión y motivo.", status_code=status) from exc
                raise
            return cursor.fetchone()["metadata"]
    except OperatorRepositoryError:
        raise
