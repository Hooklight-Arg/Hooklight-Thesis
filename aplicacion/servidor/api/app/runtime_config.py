from .platform_settings import runtime_value
from .admin_audit import system_connect as audited_connect
import os
import re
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


def privacy_hash_secret() -> bytes:
    value = read_secret("HOOKLIGHT_VERIFY_HASH_SECRET", "HOOKLIGHT_VERIFY_HASH_SECRET_FILE") or auth_signing_secret()
    if len(value.encode()) < 32:
        raise RuntimeConfigurationError("La clave de privacidad debe contener al menos 32 bytes.")
    return value.encode()


def oidc_client_secret() -> str:
    return read_secret("HOOKLIGHT_OIDC_CLIENT_SECRET", "HOOKLIGHT_OIDC_CLIENT_SECRET_FILE")


def is_local_environment() -> bool:
    return (os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip().lower() or "local") == "local"


def production_campaigns_enabled() -> bool:
    return os.getenv('HOOKLIGHT_ENVIRONMENT', '').strip().lower() == 'production' and _enabled('HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED')


def campaign_runtime_enabled() -> bool:
    return is_local_environment() or production_campaigns_enabled()


def live_campaign_mode() -> bool:
    return (is_local_live_test_mode() or production_campaigns_enabled()) and runtime_value('HOOKLIGHT_EMAIL_TRANSPORT') == 'mailgun'


def production_tracking_origin_ready() -> bool:
    value = os.getenv('HOOKLIGHT_PUBLIC_BASE_URL', '').strip().rstrip('/')
    redirect = os.getenv('HOOKLIGHT_OPERATOR_REDIRECT_URI', '').strip()
    try:
        origin, callback = urlparse(value), urlparse(redirect)
        return bool(_is_tracking_origin(value) and origin.scheme == 'https'
                    and origin.hostname not in {'localhost', '127.0.0.1', '::1'}
                    and not origin.hostname.endswith('.trycloudflare.com')
                    and (origin.scheme, origin.netloc) == (callback.scheme, callback.netloc)
                    and not callback.username and not callback.password)
    except ValueError:
        return False


def hooklight_mode() -> str:
    value = runtime_value('HOOKLIGHT_MODE', "local_safe").strip().lower() or "local_safe"
    if value not in {"local_safe", "local_live_test"}:
        raise RuntimeConfigurationError("HOOKLIGHT_MODE must be local_safe or local_live_test")
    return value


def is_local_safe_mode() -> bool:
    return is_local_environment() and hooklight_mode() == "local_safe"


def is_local_live_test_mode() -> bool:
    return is_local_environment() and hooklight_mode() == "local_live_test"


def n8n_webhook_base_url() -> str:
    value = os.getenv("HOOKLIGHT_N8N_WEBHOOK_BASE_URL", "http://n8n:5678/webhook").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme != "http" or parsed.hostname not in {"n8n", "127.0.0.1", "localhost"}:
        raise RuntimeConfigurationError("HOOKLIGHT_N8N_WEBHOOK_BASE_URL must target the local n8n service")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeConfigurationError("HOOKLIGHT_N8N_WEBHOOK_BASE_URL is invalid")
    return value


def tracking_base_url() -> str:
    if production_campaigns_enabled():
        if not production_tracking_origin_ready():
            raise RuntimeConfigurationError('Production tracking requires the HTTPS operator origin')
        return os.environ['HOOKLIGHT_PUBLIC_BASE_URL'].strip().rstrip('/')
    if is_local_live_test_mode():
        value = os.getenv("HOOKLIGHT_PUBLIC_BASE_URL", "").strip().rstrip("/")
        if not _is_tracking_origin(value) or not _is_temporary_https_url(value):
            raise RuntimeConfigurationError("local_live_test requires a temporary HTTPS tracking URL")
        return value
    value = os.getenv("HOOKLIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8010").strip().rstrip("/")
    if not _is_tracking_origin(value) or not _is_loopback_http_url(value):
        raise RuntimeConfigurationError("local_safe tracking must use a loopback URL")
    return value


def brand_asset_base_url(fallback: str) -> str:
    """Optional stable HTTPS origin for the same public cached brand assets."""
    value=os.getenv('HOOKLIGHT_BRAND_ASSET_BASE_URL','').strip().rstrip('/')
    if not value:return fallback
    if not _is_tracking_origin(value) or urlparse(value).scheme!='https':
        raise RuntimeConfigurationError('Brand assets require a configured HTTPS origin without a path')
    return value


def _is_tracking_origin(value: str) -> bool:
    if re.search(r'[\s\x00-\x1f\x7f\\<>"\'&?#@]', value):
        return False
    try:
        parsed = urlparse(value)
        port = parsed.port
    except ValueError:
        return False
    return bool(parsed.hostname) and not parsed.path and not parsed.params and port != 0


def live_test_allowlist() -> set[str]:
    # The environment is no longer recipient authority. An unavailable registry
    # must close admission, never fall back to old configured addresses.
    if not campaign_runtime_enabled():
        return set()
    try:
        import psycopg
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],connect_timeout=3) as conn:
            conn.read_only=True
            return {row[0] for row in conn.execute('SELECT email FROM local_test_email_authorizations WHERE active').fetchall()}
    except Exception:
        return set()


def live_recipient_registry_available() -> bool:
    """An empty registry is operational; each actual delivery still needs permission."""
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], connect_timeout=3) as conn:
            conn.read_only = True
            return conn.execute("SELECT to_regclass('public.local_test_email_authorizations') IS NOT NULL").fetchone()[0]
    except Exception:
        return False


def mailgun_webhook_signing_key() -> str:
    return read_secret("MAILGUN_WEBHOOK_SIGNING_KEY", "MAILGUN_WEBHOOK_SIGNING_KEY_FILE")


def local_login_enabled() -> bool:
    return is_local_environment() and _enabled("HOOKLIGHT_LOCAL_LOGIN_ENABLED")


def operator_password_login_enabled() -> bool:
    """Production password access is independent of LOCAL tools and bootstrap."""
    if is_local_environment():
        return local_login_enabled()
    return (os.getenv("HOOKLIGHT_ENVIRONMENT", "").strip().lower() == "production"
            and _enabled("HOOKLIGHT_OPERATOR_PASSWORD_LOGIN_ENABLED"))


def technical_token_enabled() -> bool:
    return is_local_environment() and _enabled("HOOKLIGHT_TECHNICAL_TOKEN_ENABLED")


def oidc_is_configured() -> bool:
    if is_local_environment():
        return False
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
        mode = hooklight_mode()
        checks = {
            **common_checks,
            "known_local_mode": mode in {"local_safe", "local_live_test"},
            "local_login": local_login_enabled(),
            "loopback_operator_redirect": _is_loopback_http_url(os.getenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "")),
            "ai_provider_valid": runtime_value('HOOKLIGHT_AI_PROVIDER', "none").strip().lower() in {"groq","none"},
            "external_search_blocked": runtime_value('HOOKLIGHT_SEARCH_PROVIDER', "none").strip().lower() == "none",
            "n8n_orchestration": _is_local_n8n_url(os.getenv("HOOKLIGHT_N8N_WEBHOOK_BASE_URL", "")),
        }
        if mode == "local_safe":
            checks.update(
                {
                    "mailpit_only": runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() == "mailpit",
                    "loopback_tracking": _is_loopback_http_url(
                        os.getenv("HOOKLIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8010")
                    ),
                    "safe_tracking_selected": is_local_safe_mode(),
                }
            )
        else:
            checks.update(
                {
                    "mailgun_only": runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() == "mailgun",
                    "temporary_public_https": _is_temporary_https_url(os.getenv("HOOKLIGHT_PUBLIC_BASE_URL", "")),
                    "authorized_local_recipients": bool(live_test_allowlist()),
                    "n8n_mailgun_credential": bool(
                        os.getenv("HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID", "").strip()
                    ),
                    "mailgun_webhook_signing_key": _secret_has_minimum_length(mailgun_webhook_signing_key(), 16),
                }
            )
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
        if production_campaigns_enabled():
            checks.update({
                'campaign_tracking_origin': production_tracking_origin_ready(),
                'campaign_mailgun_only': runtime_value('HOOKLIGHT_EMAIL_TRANSPORT') == 'mailgun',
                'campaign_n8n_internal': _is_local_n8n_url(os.getenv('HOOKLIGHT_N8N_WEBHOOK_BASE_URL', '')),
                'campaign_mailgun_credential': bool(os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID', '').strip()),
                'campaign_webhook_signing_key': _secret_has_minimum_length(mailgun_webhook_signing_key(), 16),
                'campaign_webhooks_prepared': os.getenv('HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY') == 'true',
                'campaign_recipient_registry': not check_database or live_recipient_registry_available(),
            })
    if check_database:
        checks["database_connectivity"] = checks["database_configuration"] and _database_is_reachable()
    ready = all(checks.values())
    return {
        "status": "ready" if ready else "not_ready",
        "scope": "core_configuration_and_database; external_provider_not_probed",
        "service": "hooklight-ia",
        "environment": os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip() or "local",
        "mode": hooklight_mode() if is_local_environment() else "production",
        "email_transport": runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower()
            if runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() in {"mailpit", "mailgun", "disabled"} else "unknown",
        "checks": {name: "ok" if passed else "missing_or_invalid" for name, passed in checks.items()},
    }


def local_isolation_status() -> dict[str, object]:
    if not is_local_environment():
        return {"enabled": False}
    mode = hooklight_mode()
    checks = {
        "ai_without_direct_identifiers": runtime_value('HOOKLIGHT_AI_PROVIDER', "none").strip().lower() in {"groq","none"},
        "external_search_blocked": runtime_value('HOOKLIGHT_SEARCH_PROVIDER', "none").strip().lower() == "none",
        "n8n_required": _is_local_n8n_url(os.getenv("HOOKLIGHT_N8N_WEBHOOK_BASE_URL", "")),
    }
    if mode == "local_safe":
        checks.update(
            {
                "mailpit_only": runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() == "mailpit",
                "loopback_tracking": _is_loopback_http_url(
                    os.getenv("HOOKLIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8010")
                ),
                "safe_tracking_selected": is_local_safe_mode(),
            }
        )
    else:
        checks.update(
            {
                "mailgun_only": runtime_value('HOOKLIGHT_EMAIL_TRANSPORT', "disabled").strip().lower() == "mailgun",
                "temporary_https_tracking": _is_temporary_https_url(os.getenv("HOOKLIGHT_PUBLIC_BASE_URL", "")),
                "authorized_local_recipients": bool(live_test_allowlist()),
            }
        )
    return {"enabled": all(checks.values()), "mode": mode, "checks": checks, "workflows_required": True}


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

        with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"], connect_timeout=3) as connection:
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


def _is_temporary_https_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.hostname.endswith(".trycloudflare.com")
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )


def _is_local_n8n_url(value: str) -> bool:
    parsed = urlparse(value.strip())
    return parsed.scheme == "http" and parsed.hostname in {"n8n", "127.0.0.1", "localhost"}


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
