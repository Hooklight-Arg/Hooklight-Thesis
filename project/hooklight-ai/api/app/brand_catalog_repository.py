"""LOCAL import and generation context for the academic brand catalog."""

import hashlib

from .auth import AuthPrincipal
from .brand_matching import normalize_brand_name
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor
from .runtime_config import is_local_environment
from uuid import NAMESPACE_URL, uuid5


def import_brand_catalog(
    principal: AuthPrincipal,
    brands: list[dict[str, str | None]],
    systems: list[dict[str, str | None]] | None = None,
) -> dict[str, int]:
    if not is_local_environment() or principal.role != "platform_admin":
        raise OperatorRepositoryError("La carga del catálogo requiere un administrador en LOCAL.", status_code=403)
    with _organization_cursor(principal) as cursor:
        save_brand_rows(cursor, brands)
        cursor.execute("SELECT name FROM organizations WHERE id = %s::uuid", (principal.organization_id,))
        organization = cursor.fetchone()
        if organization is None:
            raise OperatorRepositoryError("La organización seleccionada no existe.", status_code=404)
        current_name = normalize_brand_name(organization["name"])
        selected = [system for system in (systems or []) if normalize_brand_name(system["company_name"]) == current_name]
        changed = 0
        for system in selected:
            cursor.execute("SELECT id::text FROM brand_catalog WHERE normalized_name = %s", (system["normalized_name"],))
            brand = cursor.fetchone()
            cursor.execute(
                """
                INSERT INTO company_systems (
                  id, organization_id, brand_id, submitted_name, normalized_submitted_name,
                  sector, system_visibility, declared_usage, local_context,
                  effective_context, approval_status
                ) VALUES (
                  %s::uuid, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, 'pending_review'
                )
                ON CONFLICT (organization_id, normalized_submitted_name) DO UPDATE SET
                  brand_id = EXCLUDED.brand_id,
                  submitted_name = EXCLUDED.submitted_name,
                  sector = EXCLUDED.sector,
                  system_visibility = EXCLUDED.system_visibility,
                  declared_usage = EXCLUDED.declared_usage,
                  local_context = EXCLUDED.local_context,
                  effective_context = EXCLUDED.effective_context,
                  approval_status = 'pending_review',
                  approved_by = NULL,
                  approved_at = NULL,
                  updated_at = NOW()
                WHERE (
                  company_systems.brand_id, company_systems.submitted_name,
                  company_systems.sector, company_systems.system_visibility,
                  company_systems.declared_usage, company_systems.local_context,
                  company_systems.effective_context
                ) IS DISTINCT FROM (
                  EXCLUDED.brand_id, EXCLUDED.submitted_name,
                  EXCLUDED.sector, EXCLUDED.system_visibility,
                  EXCLUDED.declared_usage, EXCLUDED.local_context,
                  EXCLUDED.effective_context
                )
                """,
                (
                    str(uuid5(NAMESPACE_URL, f"hooklight-system:{principal.organization_id}:{system['normalized_name']}")),
                    principal.organization_id,
                    brand["id"] if brand else None,
                    system["name"], system["normalized_name"], system["sector"],
                    system["visibility"], system["declared_usage"],
                    system["local_context"], system["effective_context"],
                ),
            )
            changed += cursor.rowcount
        _audit(cursor, principal, "brand_catalog_import", "brand_catalog", None, {
            "brands": len(brands), "systems_for_organization": len(selected), "systems_needing_review": changed,
        })
    from .simulation_workbook_sync import try_sync_simulation_workbook
    try_sync_simulation_workbook()
    return {"imported_brands": len(brands), "systems_for_organization": len(selected), "systems_needing_review": changed}


def save_brand_rows(cursor, brands: list[dict[str, str | None]]) -> None:
    for brand in brands:
        cursor.execute(
                """
                INSERT INTO brand_catalog (
                  id, canonical_name, normalized_name, sector, origin, scope,
                  organization_type, official_website, official_source,
                  visual_source, official_email, local_context
                ) VALUES (
                  %(id)s::uuid, %(canonical_name)s, %(normalized_name)s,
                  %(sector)s, %(origin)s, %(scope)s, %(organization_type)s,
                  %(official_website)s, %(official_source)s, %(visual_source)s,
                  %(official_email)s, %(local_context)s
                )
                ON CONFLICT (normalized_name) DO UPDATE SET
                  canonical_name = EXCLUDED.canonical_name,
                  sector = EXCLUDED.sector,
                  origin = EXCLUDED.origin,
                  scope = EXCLUDED.scope,
                  organization_type = EXCLUDED.organization_type,
                  official_website = EXCLUDED.official_website,
                  official_source = EXCLUDED.official_source,
                  visual_source = EXCLUDED.visual_source,
                  official_email = EXCLUDED.official_email,
                  local_context = EXCLUDED.local_context,
                  updated_at = NOW()
                WHERE (
                  brand_catalog.canonical_name, brand_catalog.sector, brand_catalog.origin,
                  brand_catalog.scope, brand_catalog.organization_type, brand_catalog.official_website,
                  brand_catalog.official_source, brand_catalog.visual_source, brand_catalog.official_email,
                  brand_catalog.local_context
                ) IS DISTINCT FROM (
                  EXCLUDED.canonical_name, EXCLUDED.sector, EXCLUDED.origin,
                  EXCLUDED.scope, EXCLUDED.organization_type, EXCLUDED.official_website,
                  EXCLUDED.official_source, EXCLUDED.visual_source, EXCLUDED.official_email,
                  EXCLUDED.local_context
                )
                """,
            brand,
        )


def load_brand_context(principal: AuthPrincipal) -> tuple[list[dict[str, str | None]], list[str]]:
    if not is_local_environment():
        return [], []
    with _organization_cursor(principal) as cursor:
        cursor.execute(
            """
            SELECT canonical_name AS name, sector, local_context AS context
            FROM brand_catalog
            ORDER BY canonical_name
            """
        )
        brands = list(cursor.fetchall())
        cursor.execute(
            """
            SELECT COALESCE(brand.canonical_name, system.submitted_name) AS name
            FROM company_systems system
            LEFT JOIN brand_catalog brand ON brand.id = system.brand_id
            WHERE system.approval_status = 'approved'
            ORDER BY name
            """
        )
        systems = [row["name"] for row in cursor.fetchall()]
    return brands, systems


def select_live_catalog_brand(campaign_id: str, brands: list[dict[str, str | None]]) -> str | None:
    """Select one public catalog entry reproducibly for a fictitious Live test."""
    if not brands:
        return None
    ordered = sorted(brands, key=lambda brand: brand["name"].casefold())
    index = int.from_bytes(hashlib.sha256(campaign_id.encode("utf-8")).digest()[:8], "big") % len(ordered)
    return ordered[index]["name"]
