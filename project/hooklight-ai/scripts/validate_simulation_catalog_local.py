"""Rollback-only LOCAL check of catalog import and organization isolation."""

import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from app.auth import AuthPrincipal
from app.brand_matching import normalize_brand_name
from app import brand_catalog_repository as repository
from app.runtime_config import is_local_environment


def main() -> None:
    if not is_local_environment():
        raise SystemExit("Solo se valida en LOCAL.")
    connection = psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"], row_factory=dict_row)
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT id::text AS id, name FROM organizations ORDER BY id LIMIT 2")
        organizations = cursor.fetchall()
        if len(organizations) < 2 or organizations[0]["name"] == organizations[1]["name"]:
            raise SystemExit("Se requieren dos organizaciones distintas para validar el aislamiento.")
        first, second = organizations
        cursor.execute(
            """
            SELECT id::text AS id, canonical_name, normalized_name, sector, origin,
                   scope, organization_type, official_website, official_source,
                   visual_source, official_email, local_context
            FROM brand_catalog ORDER BY canonical_name LIMIT 1
            """
        )
        brand = cursor.fetchone()
        if brand is None:
            raise SystemExit("El catálogo debe estar cargado antes de validar.")
        cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
        cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (first["id"],))

        @contextmanager
        def current_cursor(_principal):
            yield cursor

        repository._organization_cursor = current_cursor
        principal = AuthPrincipal(None, "catalog-qa@invalid", first["id"], first["name"], "platform_admin", False)
        system_name = "Catalog QA temporary system"
        systems = [
            {"company_name": first["name"], "name": system_name,
             "normalized_name": normalize_brand_name(system_name), "sector": "QA",
             "visibility": "commercial_internal_use", "declared_usage": "Validacion local",
             "local_context": None, "effective_context": None},
            {"company_name": second["name"], "name": system_name,
             "normalized_name": normalize_brand_name(system_name), "sector": "QA",
             "visibility": "commercial_internal_use", "declared_usage": "Validacion local",
             "local_context": None, "effective_context": None},
        ]
        result = repository.import_brand_catalog(principal, [brand], systems)
        assert result["systems_for_organization"] == 1
        assert result["systems_needing_review"] == 1
        cursor.execute("SELECT approval_status FROM company_systems WHERE normalized_submitted_name = %s", (systems[0]["normalized_name"],))
        assert cursor.fetchone()["approval_status"] == "pending_review"
        cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (second["id"],))
        cursor.execute("SELECT COUNT(*) AS count FROM company_systems WHERE normalized_submitted_name = %s", (systems[0]["normalized_name"],))
        assert cursor.fetchone()["count"] == 0
        print("catalog_import=ok pending_review=ok cross_organization_isolation=ok rollback=ok")
    finally:
        connection.rollback()
        connection.close()


if __name__ == "__main__":
    main()
