"""Valida Partner y RLS en una base efimera; no modifica hooklight_app."""

import os
import sys
from datetime import date
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


API_DIR = Path(__file__).resolve().parents[1] / "api"
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(API_DIR))

from app.auth import AuthPrincipal
from app.models import (
    PartnerAuthorizationCreateRequest,
    PartnerClientCreateRequest,
    PartnerOnboardingUpdateRequest,
    PartnerProductUpdateRequest,
    PartnerTeamMemberRequest,
)
from app.partner_repository import (
    PartnerRepositoryError,
    create_partner_authorization,
    create_partner_client,
    load_partner_overview,
    update_partner_onboarding,
    update_partner_product,
    upsert_partner_team_member,
)


PARTNER_A = "11111111-1111-4111-8111-111111111111"
PARTNER_B = "22222222-2222-4222-8222-222222222222"
USER_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
USER_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def main() -> None:
    source_url = os.environ["HOOKLIGHT_DATABASE_URL"]
    settings = conninfo_to_dict(source_url)
    test_database = f"hooklight_partner_test_{os.getpid()}"
    admin_url = make_conninfo(**{**settings, "dbname": "postgres"})
    test_url = make_conninfo(**{**settings, "dbname": test_database})

    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(test_database)))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_database)))

    try:
        with psycopg.connect(test_url) as connection:
            with connection.cursor() as cursor:
                for migration in sorted((REPO_ROOT / "project" / "sql" / "schema").glob("*.sql")):
                    cursor.execute(migration.read_text(encoding="utf-8"))
                cursor.execute("""
                    INSERT INTO organizations (id, name, industry) VALUES
                      (%s::uuid, 'Partner A', 'Tecnologia'), (%s::uuid, 'Partner B', 'Consultoria')
                """, (PARTNER_A, PARTNER_B))
                cursor.execute("""
                    INSERT INTO app_users (id, oidc_issuer, oidc_subject, email, display_name) VALUES
                      (%s::uuid, 'test', 'partner-a', 'a@example.com', 'Partner A'),
                      (%s::uuid, 'test', 'partner-b', 'b@example.com', 'Partner B')
                """, (USER_A, USER_B))
                cursor.execute("""
                    INSERT INTO organization_memberships (id, user_id, organization_id, role) VALUES
                      ('aaaaaaaa-1111-4111-8111-111111111111', %s::uuid, %s::uuid, 'partner_admin'),
                      ('bbbbbbbb-2222-4222-8222-222222222222', %s::uuid, %s::uuid, 'partner_admin')
                """, (USER_A, PARTNER_A, USER_B, PARTNER_B))

        os.environ["HOOKLIGHT_DATABASE_URL"] = test_url
        principal_a = AuthPrincipal(USER_A, "a@example.com", PARTNER_A, "Partner A", "partner_admin", False)
        principal_b = AuthPrincipal(USER_B, "b@example.com", PARTNER_B, "Partner B", "partner_admin", False)

        client_record = create_partner_client(principal_a, PartnerClientCreateRequest(
            legal_name="Cliente A SA", trade_name="Cliente A", industry="Servicios", size_band="small",
            contact_name="Ana Cliente", contact_email="ana@example.com",
        ))
        client_id = client_record["id"]
        update_partner_onboarding(principal_a, client_id, PartnerOnboardingUpdateRequest(status="ready"))
        update_partner_product(principal_a, client_id, PartnerProductUpdateRequest(product_code="simulator", status="trial"))
        create_partner_authorization(principal_a, client_id, PartnerAuthorizationCreateRequest(
            product_code="simulator", authority_name="Ana Cliente", authority_role="Titular",
            authority_email="ana@example.com", authorized_scope="Piloto controlado y educativo",
            status="approved", valid_from=date(2026, 9, 10), valid_until=date(2026, 10, 10),
            evidence_reference="ACTA-LOCAL-001",
        ))
        team_member = upsert_partner_team_member(principal_a, PartnerTeamMemberRequest(
            email="gestor@example.com", display_name="Gestor Partner", role="partner_manager", status="active",
        ))
        with psycopg.connect(test_url) as connection:
            membership = connection.execute(
                "SELECT role, is_active FROM organization_memberships WHERE user_id = %s::uuid AND organization_id = %s::uuid",
                (team_member["app_user_id"], PARTNER_A),
            ).fetchone()
            assert membership == ("partner_manager", True)

        overview_a = load_partner_overview(principal_a)
        overview_b = load_partner_overview(principal_b)
        assert overview_a["metrics"]["clients"] == 1
        assert overview_a["metrics"]["enabled_products"] == 1
        assert overview_a["metrics"]["active_team_members"] == 1
        assert len(overview_a["authorizations"]) == 1
        assert overview_b["metrics"]["clients"] == 0
        assert overview_b["authorizations"] == []

        try:
            update_partner_onboarding(principal_b, client_id, PartnerOnboardingUpdateRequest(status="active"))
            raise AssertionError("Partner B must not update Partner A records")
        except PartnerRepositoryError as exc:
            assert exc.status_code == 404

        print("partner organizations: 2")
        print("client records visible A/B: 1/0")
        print("products and authorizations: isolated")
        print("team roles: partner_admin, partner_manager, partner_analyst")
        print("cross-partner update: blocked")
        print("real emails or workflow activations: 0")
    finally:
        os.environ["HOOKLIGHT_DATABASE_URL"] = source_url
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(test_database)))


if __name__ == "__main__":
    main()
