import argparse
import os

from .auth import issue_access_token
from .auth_repository import AuthRepositoryError, find_local_membership_by_email
from .runtime_config import technical_token_enabled


def main() -> None:
    parser = argparse.ArgumentParser(description="Emite un JWT técnico breve, disponible únicamente en LOCAL.")
    parser.add_argument("--email", required=True, help="Administrador LOCAL ya registrado.")
    parser.add_argument("--seconds", type=int, default=300, help="Duración entre 60 y 900 segundos.")
    args = parser.parse_args()
    if not technical_token_enabled():
        raise SystemExit("Los tokens técnicos sólo están habilitados en LOCAL.")
    lifetime = min(900, max(60, args.seconds))
    try:
        membership = find_local_membership_by_email(args.email.strip().lower())
    except AuthRepositoryError as exc:
        raise SystemExit(str(exc)) from exc
    if membership is None or membership.role not in {
        "platform_admin", "campaign_manager", "approver", "analyst",
        "partner_admin", "partner_manager", "partner_analyst",
    }:
        raise SystemExit("No existe un operador LOCAL activo con ese correo.")
    print(issue_access_token(membership, lifetime=lifetime, token_kind="technical"))
    print(f"Token técnico LOCAL válido por {lifetime} segundos. No lo guardes en archivos.")


if __name__ == "__main__":
    main()
