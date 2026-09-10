import argparse
import getpass
import os
from uuid import NAMESPACE_URL, uuid4, uuid5

from pydantic import EmailStr, TypeAdapter, ValidationError

from .passwords import hash_password, validate_password
from .runtime_config import local_login_enabled


INTERNAL_ORGANIZATION_ID = uuid5(NAMESPACE_URL, "https://hooklight.org/internal-organization")


def local_admin_exists() -> bool:
    if not local_login_enabled():
        raise RuntimeError("La consulta del administrador sólo está disponible con login LOCAL habilitado.")
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no está configurada.")

    import psycopg

    with psycopg.connect(database_url) as connection:
        row = connection.execute(
            """
            SELECT EXISTS (
              SELECT 1
              FROM app_users u
              JOIN organization_memberships m ON m.user_id = u.id
              WHERE u.oidc_issuer = 'hooklight-local'
                AND m.role = 'platform_admin'
                AND m.is_active = TRUE
                AND u.is_active = TRUE
            )
            """
        ).fetchone()
    return bool(row and row[0])


def prompt_for_password() -> str:
    while True:
        password = getpass.getpass("Contraseña LOCAL (mínimo 12 caracteres): ")
        confirmation = getpass.getpass("Repetir contraseña: ")
        if password != confirmation:
            print("Las contraseñas no coinciden. Intentá nuevamente.")
            continue
        try:
            validate_password(password)
        except ValueError as exc:
            print(f"{exc}. Intentá nuevamente.")
            continue
        return password


def bootstrap_local_admin(
    *, email: str, password: str, display_name: str = "Administrador Hooklight", reset_password: bool = False
) -> tuple[str, str]:
    if not local_login_enabled():
        raise RuntimeError("El bootstrap sólo está disponible con login LOCAL habilitado.")
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no está configurada.")

    password_hash = hash_password(password)
    normalized_email = email.strip().lower()
    user_id = uuid5(NAMESPACE_URL, f"https://hooklight.org/local-user/{normalized_email}")
    membership_id = uuid5(NAMESPACE_URL, f"https://hooklight.org/local-membership/{user_id}/{INTERNAL_ORGANIZATION_ID}")

    import psycopg

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.email
                FROM app_users u
                JOIN organization_memberships m ON m.user_id = u.id
                WHERE u.oidc_issuer = 'hooklight-local'
                  AND m.role = 'platform_admin' AND m.is_active = TRUE
                LIMIT 1
                """
            )
            existing_admin = cursor.fetchone()
            if existing_admin and existing_admin[0].lower() != normalized_email:
                raise ValueError(f"Ya existe un administrador LOCAL activo: {existing_admin[0]}")

            cursor.execute(
                "SELECT id FROM app_users WHERE oidc_issuer = 'hooklight-local' AND LOWER(email) = LOWER(%s)",
                (normalized_email,),
            )
            existing_user = cursor.fetchone()
            if existing_user and not reset_password:
                raise ValueError("El administrador ya existe. Usá --reset-password para cambiar su contraseña.")

            cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (str(INTERNAL_ORGANIZATION_ID),))
            cursor.execute(
                """
                INSERT INTO organizations (id, name, industry, country)
                VALUES (%s, 'Hooklight', 'Ciberseguridad', 'Argentina')
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
                """,
                (INTERNAL_ORGANIZATION_ID,),
            )
            cursor.execute(
                """
                INSERT INTO app_users (
                  id, oidc_issuer, oidc_subject, email, display_name, is_active,
                  local_password_hash, local_password_changed_at
                ) VALUES (%s, 'hooklight-local', NULL, %s, %s, TRUE, %s, NOW())
                ON CONFLICT (id) DO UPDATE SET
                  email = EXCLUDED.email,
                  display_name = EXCLUDED.display_name,
                  is_active = TRUE,
                  local_password_hash = EXCLUDED.local_password_hash,
                  local_password_changed_at = NOW()
                """,
                (user_id, normalized_email, display_name.strip() or "Administrador Hooklight", password_hash),
            )
            cursor.execute(
                """
                INSERT INTO organization_memberships (id, user_id, organization_id, role, is_active)
                VALUES (%s, %s, %s, 'platform_admin', TRUE)
                ON CONFLICT (user_id, organization_id) DO UPDATE SET
                  role = 'platform_admin', is_active = TRUE, updated_at = NOW()
                """,
                (membership_id, user_id, INTERNAL_ORGANIZATION_ID),
            )
            cursor.execute(
                """
                INSERT INTO organization_entitlements (organization_id, email_analysis_enabled)
                VALUES (%s, FALSE)
                ON CONFLICT (organization_id) DO NOTHING
                """,
                (INTERNAL_ORGANIZATION_ID,),
            )
            cursor.execute(
                """
                INSERT INTO security_audit_logs (
                  id, organization_id, actor_user_id, actor_email, actor_role,
                  action, resource_type, resource_id, details
                ) VALUES (%s, %s, %s, %s, 'platform_admin', 'local_admin_bootstrap',
                  'app_user', %s, '{"environment":"local"}'::jsonb)
                """,
                (uuid4(), INTERNAL_ORGANIZATION_ID, user_id, normalized_email, str(user_id)),
            )
    return str(INTERNAL_ORGANIZATION_ID), str(user_id)


def main() -> None:
    parser = argparse.ArgumentParser(description="Crea o actualiza el administrador LOCAL de Hooklight.")
    parser.add_argument("--email", help="Correo real del administrador. Si se omite, se solicita de forma interactiva.")
    parser.add_argument("--display-name", default="Administrador Hooklight")
    parser.add_argument("--reset-password", action="store_true", help="Permite cambiar la contraseña de un administrador existente.")
    parser.add_argument("--status", action="store_true", help="Indica si ya existe un administrador LOCAL activo.")
    args = parser.parse_args()

    if args.status:
        try:
            exists = local_admin_exists()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"LOCAL_ADMIN_EXISTS={1 if exists else 0}")
        raise SystemExit(0 if exists else 3)

    raw_email = (args.email or input("Correo real del administrador: ")).strip().lower()
    try:
        email = str(TypeAdapter(EmailStr).validate_python(raw_email)).lower()
    except ValidationError as exc:
        raise SystemExit("El correo indicado no es válido.") from exc

    password = prompt_for_password()
    try:
        bootstrap_local_admin(
            email=email,
            password=password,
            display_name=args.display_name,
            reset_password=args.reset_password,
        )
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    except Exception as exc:
        raise SystemExit("No se pudo completar el bootstrap LOCAL. Verificá que el esquema 021 esté aplicado.") from exc

    print("Organización Hooklight y administrador LOCAL configurados correctamente.")
    print("La contraseña no se imprimió ni se guardó en archivos.")


if __name__ == "__main__":
    main()
