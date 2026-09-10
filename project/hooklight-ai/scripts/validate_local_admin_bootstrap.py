"""Valida bootstrap y login en una base efímera; nunca escribe identidades en hooklight_app."""

import os
import secrets
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


API_DIR = Path(__file__).resolve().parents[1] / "api"
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(API_DIR))

os.environ["HOOKLIGHT_ENVIRONMENT"] = "local"
os.environ["HOOKLIGHT_LOCAL_LOGIN_ENABLED"] = "true"
os.environ["HOOKLIGHT_TECHNICAL_TOKEN_ENABLED"] = "true"
os.environ["HOOKLIGHT_AUTH_SIGNING_SECRET"] = secrets.token_urlsafe(48)

from app.auth import authenticate_local_user, verify_access_token
from app.local_admin_bootstrap import bootstrap_local_admin
from app.models import LocalLoginRequest


def main() -> None:
    source_url = os.environ["HOOKLIGHT_DATABASE_URL"]
    settings = conninfo_to_dict(source_url)
    test_database = f"hooklight_bootstrap_test_{os.getpid()}"
    admin_url = make_conninfo(**{**settings, "dbname": "postgres"})
    test_url = make_conninfo(**{**settings, "dbname": test_database})
    email = "bootstrap-operator@example.com"
    password = secrets.token_urlsafe(24)

    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(test_database)))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_database)))

    try:
        with psycopg.connect(test_url) as connection:
            with connection.cursor() as cursor:
                for migration in sorted((REPO_ROOT / "project" / "sql" / "schema").glob("*.sql")):
                    cursor.execute(migration.read_text(encoding="utf-8"))

        os.environ["HOOKLIGHT_DATABASE_URL"] = test_url
        organization_id, user_id = bootstrap_local_admin(email=email, password=password)

        login = authenticate_local_user(LocalLoginRequest(email=email, password=password))
        assert login.user.model_dump() == {
            "email": email,
            "organization_id": organization_id,
            "organization_name": "Hooklight",
            "role": "platform_admin",
            "analysis_enabled": False,
        }
        assert verify_access_token(login.access_token).role == "platform_admin"

        with psycopg.connect(test_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT o.name, u.id::text, u.local_password_hash, m.role
                    FROM organizations o
                    JOIN organization_memberships m ON m.organization_id = o.id
                    JOIN app_users u ON u.id = m.user_id
                    WHERE o.id = %s::uuid AND u.id = %s::uuid
                    """,
                    (organization_id, user_id),
                )
                row = cursor.fetchone()
                assert row and row[0] == "Hooklight" and row[3] == "platform_admin"
                assert row[2].startswith("scrypt$") and password not in row[2]

        print("bootstrap organization: Hooklight")
        print("bootstrap membership: platform_admin")
        print("local login: ok")
        print("plaintext password persisted: no")
        print("hooklight_app identities written: 0")
    finally:
        os.environ["HOOKLIGHT_DATABASE_URL"] = source_url
        with psycopg.connect(admin_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(test_database)))


if __name__ == "__main__":
    main()
