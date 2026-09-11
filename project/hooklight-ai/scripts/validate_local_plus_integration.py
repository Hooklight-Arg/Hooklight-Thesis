"""Valida Plus en una base efimera; no cobra ni modifica hooklight_app."""

import os
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


API_DIR = Path(__file__).resolve().parents[1] / "api"
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(API_DIR))
os.environ["HOOKLIGHT_VERIFY_HASH_SECRET"] = "plus-integration-private-hash-secret"

from app.auth import AuthPrincipal
from app.models import VerifyPlanChangeRequest
from app.verify_repository import change_verify_plan


ORG = "11111111-1111-4111-8111-111111111111"
USER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
VISITOR = UUID("66666666-6666-4666-8666-666666666666")


def main() -> None:
    source_url = os.environ["HOOKLIGHT_DATABASE_URL"]
    settings = conninfo_to_dict(source_url)
    test_database = f"hooklight_plus_test_{os.getpid()}"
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
                cursor.execute("INSERT INTO organizations (id,name,industry) VALUES (%s::uuid,'Hooklight','Ciberseguridad')", (ORG,))
                cursor.execute("INSERT INTO app_users (id,oidc_issuer,oidc_subject,email) VALUES (%s::uuid,'test','admin','admin@example.com')", (USER,))
                cursor.execute("INSERT INTO organization_memberships (id,user_id,organization_id,role) VALUES ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',%s::uuid,%s::uuid,'platform_admin')", (USER, ORG))

        principal = AuthPrincipal(USER, "admin@example.com", ORG, "Hooklight", "platform_admin", False)
        first = change_verify_plan(test_url, principal, VerifyPlanChangeRequest(
            visitor_id=VISITOR, action="activate_plus", confirmation="ACTIVAR_PLUS", commercial_reference="PAGO-LOCAL-001",
        ))
        second = change_verify_plan(test_url, principal, VerifyPlanChangeRequest(
            visitor_id=VISITOR, action="activate_plus", confirmation="ACTIVAR_PLUS", commercial_reference="RENOVACION-LOCAL-002",
        ))
        assert first.quota.plan == "plus" and first.quota.remaining is None
        assert second.quota.plus_expires_at > first.quota.plus_expires_at
        revoked = change_verify_plan(test_url, principal, VerifyPlanChangeRequest(
            visitor_id=VISITOR, action="revoke_plus", confirmation="REVOCAR_PLUS", commercial_reference="REVOCACION-LOCAL-003",
        ))
        assert revoked.quota.plan == "free" and revoked.quota.plus_expires_at is None
        with psycopg.connect(test_url) as connection:
            row = connection.execute("SELECT COUNT(*), BOOL_AND(visitor_hash <> %s) FROM verify_plan_changes", (str(VISITOR),)).fetchone()
            assert row == (3, True)
        print("plus monthly activations: 2")
        print("renewal extends current paid period: yes")
        print("revocation returns to weekly free plan: yes")
        print("audit entries: 3")
        print("raw visitor identifier persisted: no")
        print("payments or external services contacted: 0")
    finally:
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(test_database)))


if __name__ == "__main__":
    main()
