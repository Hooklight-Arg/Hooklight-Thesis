"""Long local human sessions preserve expiration and current DB authority."""
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app import auth
from app.auth_repository import Membership
from app.models import LocalLoginRequest, OperatorOrganizationSwitchRequest


@pytest.mark.parametrize("environment,kind,requested,expected", [
    ("local", "user", None, 1200),
    ("local", "user", "invalid", 1200),
    ("local", "user", "999999", 1200),
    ("local", "user", "900", 900),
    ("local", "user", "0", 60),
    ("local", "technical", None, 300),
    ("production", "user", None, 300),
    ("production", "user", "999999", 300),
])
def test_local_session_setting_does_not_extend_other_tokens(monkeypatch, environment, kind, requested, expected):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", environment)
    monkeypatch.setenv("HOOKLIGHT_ACCESS_TOKEN_SECONDS", "300")
    monkeypatch.delenv("HOOKLIGHT_LOCAL_SESSION_SECONDS", raising=False)
    if requested is not None:
        monkeypatch.setenv("HOOKLIGHT_LOCAL_SESSION_SECONDS", requested)
    assert auth._token_lifetime_seconds(token_kind=kind) == expected
    monkeypatch.setenv("HOOKLIGHT_ACCESS_TOKEN_SECONDS", "999999")
    if environment != "local" or kind == "technical":
        assert auth._token_lifetime_seconds(token_kind=kind) == 900


def test_local_login_survives_fifteen_minutes_expires_at_twenty_and_checks_revocation(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_LOGIN_ENABLED", "true")
    monkeypatch.delenv("HOOKLIGHT_LOCAL_SESSION_SECONDS", raising=False)
    member = Membership("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "qa@example.org",
                        None, None, "platform_admin", False)
    monkeypatch.setattr(auth, "find_local_membership", lambda **_: member)
    with patch.object(auth.time, "time", return_value=1800000000):
        login = auth.authenticate_local_user(LocalLoginRequest(
            email=member.email, password="SyntheticPassword123!", context="auto"))
    assert login.expires_in == 1200
    header = "Bearer " + login.access_token
    with patch.object(auth.time, "time", return_value=1800000000 + 900):
        assert auth.require_authenticated_user(header).user_id == member.user_id
        for current in (None, replace(member, role="analyst")):
            monkeypatch.setattr(auth, "resolve_session_membership", lambda _: current)
            with pytest.raises(HTTPException) as error:
                auth.require_authenticated_user(header)
            assert error.value.status_code == 401
    with patch.object(auth.time, "time", return_value=1800000000 + 1200):
        with pytest.raises(HTTPException) as error:
            auth.verify_access_token(login.access_token)
        assert error.value.status_code == 401


@pytest.mark.parametrize("kind,expected", [("user", 1200), ("technical", 300)])
def test_context_switch_preserves_lifetime_policy(monkeypatch, kind, expected):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_TECHNICAL_TOKEN_ENABLED", "true")
    monkeypatch.setenv("HOOKLIGHT_ACCESS_TOKEN_SECONDS", "300")
    monkeypatch.delenv("HOOKLIGHT_LOCAL_SESSION_SECONDS", raising=False)
    member = Membership("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "qa@example.org",
                        "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "QA", "platform_admin", False)
    principal = auth.AuthPrincipal(member.user_id, member.email, member.organization_id,
                                   member.organization_name, member.role, False, kind)
    monkeypatch.setattr(auth, "switch_active_organization", lambda **_: member)
    entries=[]
    monkeypatch.setattr('app.auth_repository.record_organization_entry', entries.append)
    result = auth.switch_operator_organization(principal, OperatorOrganizationSwitchRequest(
        organization_id=member.organization_id))
    assert result.expires_in == expected
    assert auth.verify_access_token(result.access_token).token_kind == kind
    assert entries == [member]
