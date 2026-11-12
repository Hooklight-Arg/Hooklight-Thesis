from pathlib import Path
import os
import sys
import pytest


API_DIR = Path(__file__).resolve().parents[1]
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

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
def _reset_rate_limit_buckets():
    # The in-memory rate limiter keeps process-global counters. Clear them around
    # every test so limits stay deterministic and independent of test ordering.
    from app.rate_limit import _REQUESTS

    _REQUESTS.clear()
    yield
    _REQUESTS.clear()
