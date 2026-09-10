import os
from dataclasses import dataclass

from .passwords import verify_password


class AuthRepositoryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Membership:
    user_id: str
    email: str
    organization_id: str
    organization_name: str
    role: str
    analysis_enabled: bool


def find_local_membership(*, email: str, password: str) -> Membership | None:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AuthRepositoryError("HOOKLIGHT_DATABASE_URL is not configured")

    try:
        import psycopg

        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT u.id::text, u.email, u.local_password_hash
                    FROM app_users u
                    WHERE u.is_active = TRUE
                      AND u.oidc_issuer = 'hooklight-local'
                      AND LOWER(u.email) = LOWER(%s)
                    FOR UPDATE OF u
                    """,
                    (email,),
                )
                user = cursor.fetchone()
                if user is None or not user[2] or not verify_password(password, user[2]):
                    return None
                cursor.execute(
                    """
                    SELECT m.organization_id::text, m.role
                    FROM organization_memberships m
                    WHERE m.user_id = %s::uuid AND m.is_active = TRUE
                    ORDER BY (m.role = 'platform_admin') DESC, m.created_at
                    """,
                    (user[0],),
                )
                memberships = cursor.fetchall()
                if not memberships:
                    return None
                if len(memberships) > 1 and memberships[0][1] != "platform_admin":
                    raise AuthRepositoryError("The user belongs to more than one organization")
                organization_id, role = memberships[0]
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (organization_id,))
                cursor.execute("SELECT name FROM organizations WHERE id = %s::uuid", (organization_id,))
                organization = cursor.fetchone()
                if organization is None:
                    return None
                cursor.execute("UPDATE app_users SET last_login_at = NOW() WHERE id = %s::uuid", (user[0],))
                cursor.execute(
                    "SELECT COALESCE(email_analysis_enabled, FALSE) FROM organization_entitlements WHERE organization_id = %s::uuid",
                    (organization_id,),
                )
                entitlement = cursor.fetchone()
                return Membership(
                    user_id=user[0],
                    email=user[1],
                    organization_id=organization_id,
                    organization_name=organization[0],
                    role=role,
                    analysis_enabled=bool(entitlement[0]) if entitlement else False,
                )
    except AuthRepositoryError:
        raise
    except Exception as exc:
        raise AuthRepositoryError("Could not resolve the local Hooklight membership") from exc


def find_local_membership_by_email(email: str) -> Membership | None:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AuthRepositoryError("HOOKLIGHT_DATABASE_URL is not configured")
    try:
        import psycopg

        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT u.id::text, u.email, m.organization_id::text, m.role
                    FROM app_users u
                    JOIN organization_memberships m ON m.user_id = u.id AND m.is_active = TRUE
                    WHERE u.is_active = TRUE AND u.oidc_issuer = 'hooklight-local'
                      AND LOWER(u.email) = LOWER(%s)
                    ORDER BY (m.role = 'platform_admin') DESC, m.created_at
                    LIMIT 1
                    """,
                    (email,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (row[2],))
                cursor.execute("SELECT name FROM organizations WHERE id = %s::uuid", (row[2],))
                organization = cursor.fetchone()
                if organization is None:
                    return None
                cursor.execute(
                    "SELECT COALESCE(email_analysis_enabled, FALSE) FROM organization_entitlements WHERE organization_id = %s::uuid",
                    (row[2],),
                )
                entitlement = cursor.fetchone()
                return Membership(row[0], row[1], row[2], organization[0], row[3], bool(entitlement[0]) if entitlement else False)
    except Exception as exc:
        raise AuthRepositoryError("Could not resolve the local Hooklight membership") from exc


def find_active_membership(
    *,
    issuer: str,
    subject: str,
    email: str,
    organization_id: str | None = None,
) -> Membership | None:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AuthRepositoryError("HOOKLIGHT_DATABASE_URL is not configured")

    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - covered by the production image
        raise AuthRepositoryError("PostgreSQL driver is not installed") from exc

    query = """
        SELECT
          u.id::text,
          u.email,
          m.organization_id::text,
          m.role,
          COALESCE(e.email_analysis_enabled, FALSE),
          u.oidc_subject
        FROM app_users u
        JOIN organization_memberships m ON m.user_id = u.id AND m.is_active = TRUE
        LEFT JOIN organization_entitlements e ON e.organization_id = m.organization_id
        WHERE u.is_active = TRUE
          AND u.oidc_issuer = %s
          AND (u.oidc_subject = %s OR (u.oidc_subject IS NULL AND LOWER(u.email) = LOWER(%s)))
          AND (%s::uuid IS NULL OR m.organization_id = %s::uuid)
        ORDER BY m.created_at
        FOR UPDATE OF u
    """

    try:
        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(query, (issuer, subject, email, organization_id, organization_id))
                rows = cursor.fetchall()
                if not rows:
                    return None
                if len(rows) > 1 and organization_id is None:
                    raise AuthRepositoryError("The user belongs to more than one organization")

                row = rows[0]
                if row[5] is None:
                    cursor.execute(
                        "UPDATE app_users SET oidc_subject = %s, last_login_at = NOW() WHERE id = %s::uuid",
                        (subject, row[0]),
                    )
                else:
                    cursor.execute(
                        "UPDATE app_users SET last_login_at = NOW() WHERE id = %s::uuid",
                        (row[0],),
                    )

                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (row[2],))
                cursor.execute("SELECT name FROM organizations WHERE id = %s::uuid", (row[2],))
                organization = cursor.fetchone()
                if organization is None:
                    raise AuthRepositoryError("Hooklight organization is not available")

                return Membership(
                    user_id=row[0],
                    email=row[1],
                    organization_id=row[2],
                    organization_name=organization[0],
                    role=row[3],
                    analysis_enabled=bool(row[4]),
                )
    except AuthRepositoryError:
        raise
    except Exception as exc:
        raise AuthRepositoryError("Could not resolve the Hooklight membership") from exc


def list_accessible_organizations(user_id: str) -> list[dict[str, str]]:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AuthRepositoryError("HOOKLIGHT_DATABASE_URL is not configured")
    try:
        import psycopg

        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT organization_id::text, organization_name "
                    "FROM hooklight_operator_organizations(%s::uuid)",
                    (user_id,),
                )
                return [
                    {"organization_id": row[0], "organization_name": row[1]}
                    for row in cursor.fetchall()
                ]
    except Exception as exc:
        raise AuthRepositoryError("Could not list Hooklight organizations") from exc


def switch_active_organization(
    *,
    user_id: str,
    email: str,
    organization_id: str,
) -> Membership | None:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise AuthRepositoryError("HOOKLIGHT_DATABASE_URL is not configured")
    try:
        import psycopg

        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT EXISTS (
                      SELECT 1 FROM organization_memberships
                      WHERE user_id = %s::uuid AND is_active = TRUE AND role = 'platform_admin'
                    )
                    """,
                    (user_id,),
                )
                is_platform_admin = bool(cursor.fetchone()[0])
                if is_platform_admin:
                    cursor.execute(
                        """
                        SELECT organization_id::text, organization_name
                        FROM hooklight_operator_organizations(%s::uuid)
                        WHERE organization_id = %s::uuid
                        """,
                        (user_id, organization_id),
                    )
                    organization = cursor.fetchone()
                    role = "platform_admin"
                else:
                    cursor.execute(
                        """
                        SELECT membership.organization_id::text, membership.role
                        FROM organization_memberships membership
                        WHERE membership.user_id = %s::uuid
                          AND membership.organization_id = %s::uuid
                          AND membership.is_active = TRUE
                        """,
                        (user_id, organization_id),
                    )
                    membership = cursor.fetchone()
                    if membership is None:
                        return None
                    role = membership[1]
                    cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (organization_id,))
                    cursor.execute(
                        "SELECT id::text, name FROM organizations WHERE id = %s::uuid",
                        (organization_id,),
                    )
                    organization = cursor.fetchone()
                if organization is None:
                    return None
                if is_platform_admin:
                    cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (organization_id,))
                cursor.execute(
                    "SELECT COALESCE(email_analysis_enabled, FALSE) "
                    "FROM organization_entitlements WHERE organization_id = %s::uuid",
                    (organization_id,),
                )
                entitlement = cursor.fetchone()
                return Membership(
                    user_id=user_id,
                    email=email,
                    organization_id=organization[0],
                    organization_name=organization[1],
                    role=role,
                    analysis_enabled=bool(entitlement[0]) if entitlement else False,
                )
    except Exception as exc:
        raise AuthRepositoryError("Could not switch the Hooklight organization") from exc
