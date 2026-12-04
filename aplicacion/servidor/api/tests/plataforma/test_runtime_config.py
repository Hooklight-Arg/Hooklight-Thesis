import subprocess
import sys
from pathlib import Path

import pytest

from app.runtime_config import (
    RuntimeConfigurationError,
    auth_signing_secret,
    runtime_readiness,
    validate_startup_configuration,
)


def configure_ready_environment(monkeypatch, tmp_path):
    signing_secret = tmp_path / "signing"
    oidc_secret = tmp_path / "oidc"
    signing_secret.write_text("s" * 64, encoding="utf-8")
    oidc_secret.write_text("o" * 32, encoding="utf-8")
    values = {
        "HOOKLIGHT_ENVIRONMENT": "production",
        "HOOKLIGHT_PUBLIC_BASE_URL": "https://api.hooklight.org",
        "HOOKLIGHT_DATABASE_URL": "postgresql://user:password@postgres:5432/hooklight_app",
        "HOOKLIGHT_OIDC_ISSUER": "https://accounts.example.com",
        "HOOKLIGHT_OIDC_AUTHORIZATION_ENDPOINT": "https://accounts.example.com/authorize",
        "HOOKLIGHT_OIDC_TOKEN_ENDPOINT": "https://accounts.example.com/token",
        "HOOKLIGHT_OIDC_USERINFO_ENDPOINT": "https://accounts.example.com/userinfo",
        "HOOKLIGHT_OIDC_CLIENT_ID": "hooklight-client",
        "HOOKLIGHT_OPERATOR_REDIRECT_URI": "https://api.hooklight.org/operator/",
        "HOOKLIGHT_OIDC_CLIENT_SECRET_FILE": str(oidc_secret),
        "HOOKLIGHT_AUTH_SIGNING_SECRET_FILE": str(signing_secret),
        "HOOKLIGHT_EXTENSION_IDS": "a" * 32,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("HOOKLIGHT_OIDC_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("HOOKLIGHT_AUTH_SIGNING_SECRET", raising=False)
    return signing_secret


def test_runtime_readiness_accepts_https_oidc_and_secret_files(monkeypatch, tmp_path):
    signing_secret = configure_ready_environment(monkeypatch, tmp_path)
    monkeypatch.setattr("app.runtime_config._database_is_reachable", lambda: True)

    report = runtime_readiness(check_database=True)

    assert report["status"] == "ready"
    assert set(report["checks"].values()) == {"ok"}
    assert auth_signing_secret() == "s" * 64
    assert str(signing_secret) not in str(report)


def test_strict_startup_fails_closed_without_public_https(monkeypatch, tmp_path):
    configure_ready_environment(monkeypatch, tmp_path)
    monkeypatch.setenv("HOOKLIGHT_STRICT_STARTUP", "true")
    monkeypatch.setenv("HOOKLIGHT_PUBLIC_BASE_URL", "http://localhost:8010")
    monkeypatch.setattr("app.runtime_config._database_is_reachable", lambda: True)

    with pytest.raises(RuntimeConfigurationError, match="public_https_url"):
        validate_startup_configuration()


def test_local_readiness_requires_database_secret_login_and_loopback(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_safe")
    monkeypatch.setenv("HOOKLIGHT_DATABASE_URL", "postgresql://user:password@postgres:5432/hooklight_app")
    monkeypatch.setenv("HOOKLIGHT_AUTH_SIGNING_SECRET", "s" * 64)
    monkeypatch.setenv("HOOKLIGHT_LOCAL_LOGIN_ENABLED", "true")
    monkeypatch.setenv("HOOKLIGHT_OPERATOR_REDIRECT_URI", "http://127.0.0.1:8010/operator/")
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "g" * 32)
    monkeypatch.setenv("HOOKLIGHT_SEARCH_PROVIDER", "none")
    monkeypatch.setenv("HOOKLIGHT_EMAIL_TRANSPORT", "mailpit")
    monkeypatch.setenv("HOOKLIGHT_INTAKE_WEBHOOK_URL", "")
    monkeypatch.setenv("HOOKLIGHT_APPROVAL_WEBHOOK_URL", "")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8010")
    monkeypatch.setenv("HOOKLIGHT_N8N_WEBHOOK_BASE_URL", "http://n8n:5678/webhook")
    monkeypatch.setenv("HOOKLIGHT_PUBLIC_BASE_URL", "")
    monkeypatch.setattr("app.runtime_config._database_is_reachable", lambda: True)

    report = runtime_readiness(check_database=True)

    assert report["status"] == "ready"
    assert report["environment"] == "local"
    assert set(report["checks"].values()) == {"ok"}


def test_secret_generator_does_not_print_secret_values(tmp_path):
    script = Path(__file__).resolve().parents[3] / "scripts" / "generate_runtime_secrets.py"
    target = tmp_path / "secrets"

    result = subprocess.run(
        [sys.executable, str(script), str(target)],
        check=True,
        capture_output=True,
        text=True,
    )

    generated = sorted(target.iterdir())
    assert len(generated) == 2
    assert all(len(path.read_text(encoding="utf-8").strip()) >= 32 for path in generated)
    assert all(path.read_text(encoding="utf-8").strip() not in result.stdout for path in generated)
    assert "Values were not printed" in result.stdout
