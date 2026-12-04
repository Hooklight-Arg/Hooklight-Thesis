from pathlib import Path
import os
import sys
import pytest


API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))
# Las pruebas están agrupadas por tema y algunas reutilizan funciones de otras (por ejemplo test_api).
for _carpeta in sorted(Path(__file__).resolve().parent.iterdir()):
    if _carpeta.is_dir() and _carpeta.name not in {"fixtures", "support", "node", "navegador", "manuales", "__pycache__"}:
        if str(_carpeta) not in sys.path:
            sys.path.append(str(_carpeta))

os.environ.setdefault("HOOKLIGHT_EXTENSION_IDS", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
os.environ.setdefault("HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED", "false")
os.environ.setdefault("HOOKLIGHT_AUTH_SIGNING_SECRET", "test-only-signing-secret-with-32-bytes-minimum")
os.environ.setdefault("HOOKLIGHT_OIDC_ISSUER", "https://identity.example.test")
os.environ.setdefault("HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT", "https://identity.example.test/authorize")
os.environ.setdefault("HOOKLIGHT_OIDC_TOKEN_ENDPOINT", "https://identity.example.test/token")
os.environ.setdefault("HOOKLIGHT_OIDC_USERINFO_ENDPOINT", "https://identity.example.test/userinfo")
os.environ.setdefault("HOOKLIGHT_OIDC_CLIENT_ID", "hooklight-extension-test")
os.environ.setdefault("HOOKLIGHT_OPERATOR_REDIRECT_URI", "https://operator.example.test/operator/")


@pytest.fixture(autouse=True)
def current_membership_repository_double(monkeypatch):
    # Unit API tests have no database. Integration tests exercise real membership
    # resolution; revocation tests override this repository boundary explicitly.
    monkeypatch.setattr("app.auth.resolve_session_membership", lambda principal: principal)


@pytest.fixture(autouse=True)
def login_lockout_double(request, monkeypatch):
    # Los tests de unidad no tienen base: el bloqueo por cuenta se prueba con PostgreSQL real
    # en test_login_lockout_postgres.py (HOOKLIGHT_LOCKOUT_TEST_DSN).
    if request.node.get_closest_marker('real_lockout'):
        return
    monkeypatch.setattr("app.login_lockout.ensure_unlocked", lambda *a, **k: None)
    monkeypatch.setattr("app.login_lockout.register_failure", lambda *a, **k: None)
    monkeypatch.setattr("app.login_lockout.register_success", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _reset_rate_limit_buckets():
    # The in-memory rate limiter keeps process-global counters. Clear them around
    # every test so limits stay deterministic and independent of test ordering.
    from app.rate_limit import _REQUESTS

    _REQUESTS.clear()
    yield
    _REQUESTS.clear()


@pytest.fixture(autouse=True)
def current_credential_stamp_double(request, monkeypatch):
    # Unit API tests sign tokens for synthetic users that are not stored in
    # app_users. Since the credential-stamp check (LOCAL) reads that table, keep
    # the same boundary as the membership double above: tests that exercise the
    # real stamp validation opt out with @pytest.mark.real_credential_stamp.
    if request.node.get_closest_marker("real_credential_stamp"):
        return
    monkeypatch.setattr("app.auth._credential_stamp", lambda _user_id: "")


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "real_credential_stamp: use the real credential-stamp lookup against app_users",
    )
    config.addinivalue_line(
        "markers",
        "real_entitlements: keep the real subscription gate (plan entitlements)",
    )
    config.addinivalue_line(
        "markers",
        "real_platform_settings: read the platform configuration from PostgreSQL",
    )


@pytest.fixture(autouse=True)
def subscription_gate_double(request, monkeypatch):
    # The subscription gate (entitlements by plan) reads the subscriber's plan
    # from PostgreSQL on every product route. Unit API tests run without that
    # database, so the gate is a boundary here, like membership resolution.
    # Tests that exercise plan gating opt out with @pytest.mark.real_entitlements.
    if request.node.get_closest_marker("real_entitlements"):
        return
    monkeypatch.setattr("app.main.gate_request", lambda _request: None)


@pytest.fixture(autouse=True)
def platform_settings_double(request, monkeypatch):
    # The delivery mode now comes from platform_configuration.email_transport in
    # PostgreSQL. Unit tests still express the mode through the process
    # environment, so read it from there when no connection is supplied.
    # Tests that exercise the stored configuration opt out with
    # @pytest.mark.real_platform_settings.
    if request.node.get_closest_marker("real_platform_settings"):
        return
    from app import platform_settings

    original = platform_settings.settings

    def settings_from_environment(connection=None):
        if connection is not None:
            return original(connection)
        document = platform_settings.defaults()
        transport = os.getenv("HOOKLIGHT_EMAIL_TRANSPORT")
        if transport:
            document["email_transport"] = transport
        elif os.getenv("HOOKLIGHT_MODE", "").strip().lower() == "local_live_test":
            document["email_transport"] = "mailgun"
        return document, 1

    monkeypatch.setattr(platform_settings, "settings", settings_from_environment)
