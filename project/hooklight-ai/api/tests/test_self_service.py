import json
import time
from datetime import datetime, timezone
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import account_oidc, auth
from app.auth_repository import Membership
from app.entitlements import anonymous_trial_quota, require_available
from app.main import app
from app.self_service import return_target


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def profile(monkeypatch, signing_key):
    now = int(time.time())
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key()))
    jwk.update(kid="test-key", issuer=account_oidc.PROVIDERS["microsoft"].issuer)
    monkeypatch.setattr(account_oidc, "_get_json", lambda *_args, **_kwargs: {"keys": [jwk]})
    return {
        "iss": "https://accounts.google.com", "aud": "web-client", "sub": "provider-user",
        "iat": now, "exp": now + 120, "nonce": "browser-nonce", "email": "persona@gmail.com",
        "email_verified": True,
    }


def signed(profile, key):
    return jwt.encode(profile, key, algorithm="RS256", headers={"kid": "test-key"})


@pytest.mark.parametrize(("change", "error"), [
    ({"iss": "https://wrong.example.com"}, jwt.InvalidIssuerError),
    ({"aud": "another-client"}, jwt.InvalidAudienceError),
    ({"nonce": "another-session"}, ValueError),
    ({"exp": 0}, jwt.ExpiredSignatureError),
])
def test_rejects_wrong_oidc_claims(profile, signing_key, change, error):
    with pytest.raises(error):
        account_oidc.validate_identity("google", signed({**profile, **change}, signing_key),
                                       "web-client", "browser-nonce")


def test_rejects_token_signed_with_another_key(profile):
    bad_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(jwt.InvalidSignatureError):
        account_oidc.validate_identity("google", signed(profile, bad_key), "web-client", "browser-nonce")


def test_google_proves_gmail_but_not_a_third_party_mailbox(profile, signing_key):
    for email, trusted in (("persona@gmail.com", True), ("persona@example.com", False)):
        identity = account_oidc.validate_identity(
            "google", signed({**profile, "email": email}, signing_key), "web-client", "browser-nonce",
        )
        assert identity.trusted_email is trusted
        assert identity.email == email


def test_microsoft_subject_includes_tenant_and_requires_mailbox_proof(profile, signing_key):
    tenant = "9188040d-6c67-4c5b-b112-36a304b66dad"
    profile.update(tid=tenant, iss=f"https://login.microsoftonline.com/{tenant}/v2.0")
    result = account_oidc.validate_identity("microsoft", signed(profile, signing_key), "web-client", "browser-nonce")
    assert result.subject == f"{tenant}:provider-user"
    assert result.trusted_email is False
    with pytest.raises(jwt.InvalidIssuerError):
        token = signed({**profile, "tid": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"}, signing_key)
        account_oidc.validate_identity("microsoft", token, "web-client", "browser-nonce")


def test_apple_requests_email_with_a_form_callback(profile, signing_key):
    config = ("web-client", "secret", "https://api.example.com/v1/auth/account/oauth/apple/callback")
    url = account_oidc.authorization_url("apple", "request-state", "pkce-unused", "browser-nonce", config)
    params = parse_qs(urlsplit(url).query)
    assert params["scope"] == ["email"]
    assert params["response_mode"] == ["form_post"]
    assert "code_challenge" not in params
    profile.update(iss="https://appleid.apple.com", email="persona@privaterelay.appleid.com", email_verified="true")
    identity = account_oidc.validate_identity("apple", signed(profile, signing_key), "web-client", "browser-nonce")
    assert identity.trusted_email is True


@pytest.mark.parametrize("value", ["//another.example", "/%2f/another.example", "https://another.example", "/\\path", "/?next=evil"])
def test_return_target_rejects_unexpected_urls(value):
    assert return_target(value) == "/"
    assert return_target("/soluciones/guard.html#instalar-guard") == "/soluciones/guard.html#instalar-guard"


def test_private_validation_does_not_echo_password():
    payload = {"email": "persona@example.com", "password": "private" * 30}
    response = TestClient(app).post("/v1/auth/account/login", json=payload)
    assert response.status_code == 422
    assert "private" not in response.text


def test_anonymous_trial_does_not_renew_on_an_old_consultation():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = None
    assert anonymous_trial_quota(connection, "visitor").remaining == 1
    connection.execute.return_value.fetchone.return_value = {"?column?": 1}
    result = anonymous_trial_quota(connection, "visitor")
    assert (result.limit, result.remaining, result.next_available_at) == (1, 0, None)
    with pytest.raises(HTTPException, match="Registrate"):
        require_available(result)


def test_password_recovery_revokes_a_production_personal_session(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    membership = Membership("user", "persona@example.com", None, None, "member", True)
    token = auth.issue_access_token(membership)
    assert auth.verify_access_token(token).user_id == membership.user_id
    monkeypatch.setattr(auth, "_credential_stamp", lambda _: datetime.now(timezone.utc).isoformat())
    with pytest.raises(HTTPException, match="contraseña cambió"):
        auth.verify_access_token(token)
