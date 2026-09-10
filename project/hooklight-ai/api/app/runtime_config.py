import os
from pathlib import Path
from urllib.parse import urlparse


class RuntimeConfigurationError(RuntimeError):
    pass


def read_secret(environment_name: str, file_environment_name: str) -> str:
    file_path = os.getenv(file_environment_name, "").strip()
    if file_path:
        try:
            return Path(file_path).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise RuntimeConfigurationError(f"Could not read secret file configured by {file_environment_name}") from exc
    return os.getenv(environment_name, "").strip()


def auth_signing_secret() -> str:
    return read_secret("HOOKLIGHT_AUTH_SIGNING_SECRET", "HOOKLIGHT_AUTH_SIGNING_SECRET_FILE")


def oidc_client_secret() -> str:
    return read_secret("HOOKLIGHT_OIDC_CLIENT_SECRET", "HOOKLIGHT_OIDC_CLIENT_SECRET_FILE")


def is_local_environment() -> bool:
    return (os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip().lower() or "local") == "local"


def local_login_enabled() -> bool:
    return is_local_environment() and _enabled("HOOKLIGHT_LOCAL_LOGIN_ENABLED")


def technical_token_enabled() -> bool:
    return is_local_environment() and _enabled("HOOKLIGHT_TECHNICAL_TOKEN_ENABLED")


def oidc_is_configured() -> bool:
    return all(
        (
            _is_https_url(os.getenv("HOOKLIGHT_OIDC_ISSUER", "")),
            _is_https_url(os.getenv("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT", "")),
            _is_https_url(os.getenv("HOOKLIGHT_OIDC_TOKEN_ENDPOINT", "")),
            _is_https_url(os.getenv("HOOKLIGHT_OIDC_USERINFO_ENDPOINT", "")),
            bool(os.getenv("HOOKLIGHT_OIDC_CLIENT_ID", "").strip()),
        )
    )


def runtime_readiness(*, check_database: bool = True) -> dict[str, object]:
    common_checks = {
        "database_configuration": _is_postgresql_url(os.getenv("HOOKLIGHT_DATABASE_URL", "")),
        "auth_signing_secret": _secret_has_minimum_length(auth_signing_secret(), 32),
    }
    if is_local_environment():
        checks = {
            **common_checks,
            "local_login": local_login_enabled(),
            "loopback_operator_redirect": _is_loopback_http_url(os.getenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "")),
        }
    else:
        checks = {
            **common_checks,
            "public_https_url": _is_https_url(os.getenv("HOOKLIGHT_PUBLIC_BASE_URL", "")),
            "oidc_issuer": _is_https_url(os.getenv("HOOKLIGHT_OIDC_ISSUER", "")),
            "oidc_authorization_endpoint": _is_https_url(os.getenv("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT", "")),
            "oidc_token_endpoint": _is_https_url(os.getenv("HOOKLIGHT_OIDC_TOKEN_ENDPOINT", "")),
            "oidc_userinfo_endpoint": _is_https_url(os.getenv("HOOKLIGHT_OIDC_USERINFO_ENDPOINT", "")),
            "oidc_client_id": bool(os.getenv("HOOKLIGHT_OIDC_CLIENT_ID", "").strip()),
            "operator_redirect_uri": _is_https_url(os.getenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "")),
            "oidc_client_secret": _secret_has_minimum_length(oidc_client_secret(), 16),
            "extension_allowlist": bool(_extension_ids()),
        }
    if check_database:
        checks["database_connectivity"] = checks["database_configuration"] and _database_is_reachable()
    ready = all(checks.values())
    return {
        "status": "ready" if ready else "not_ready",
        "service": "hooklight-ia",
        "environment": os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip() or "local",
        "checks": {name: "ok" if passed else "missing_or_invalid" for name, passed in checks.items()},
    }


def validate_startup_configuration() -> None:
    strict = os.getenv("HOOKLIGHT_STRICT_STARTUP", "false").strip().lower() in {"1", "true", "yes"}
    if not strict:
        return
    report = runtime_readiness(check_database=True)
    if report["status"] != "ready":
        failed = [name for name, value in report["checks"].items() if value != "ok"]
        raise RuntimeConfigurationError("Production configuration is incomplete: " + ", ".join(failed))


def _database_is_reachable() -> bool:
    try:
        import psycopg

        with psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"], connect_timeout=3) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() == (1,)
    except Exception:
        return False


def _extension_ids() -> set[str]:
    import re

    return {
        value.strip().lower()
        for value in os.getenv("HOOKLIGHT_EXTENSION_IDS", "").split(",")
        if re.fullmatch(r"[a-p]{32}", value.strip().lower())
    }


def _is_https_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def _is_postgresql_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return parsed.scheme in {"postgresql", "postgres"} and bool(parsed.hostname) and bool(parsed.path.strip("/"))


def _secret_has_minimum_length(value: str, minimum: int) -> bool:
    return len(value.encode("utf-8")) >= minimum and not value.startswith("CHANGE_ME")


def _enabled(name: str) -> bool:
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes"}


def _is_loopback_http_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
