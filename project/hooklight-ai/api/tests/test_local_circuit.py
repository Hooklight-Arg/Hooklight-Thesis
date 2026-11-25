import hashlib
import hmac
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.ai_provider import get_ai_provider
from app.campaign_generator import _request_from_row
from app.local_tracking import LocalTrackingError, render_local_delivery_html
from app.main import app
from app.mailgun_webhooks import MailgunWebhookError, process_mailgun_webhook
from app.models import InstitutionalParticipantRow
from app.prompt_builder import build_campaign_prompt
from app.search_provider import SearchProviderError, search_brand


client = TestClient(app)
DELIVERY_ID = UUID("33333333-3333-4333-8333-333333333333")


def configure_local(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_safe")
    monkeypatch.setenv("HOOKLIGHT_AUTH_SIGNING_SECRET", "local-test-signing-secret-with-more-than-32-bytes")
    monkeypatch.setenv("HOOKLIGHT_AUTH_SIGNING_SECRET_FILE", "")
    monkeypatch.setenv("HOOKLIGHT_LOCAL_BASE_URL", "http://127.0.0.1:8010")


def test_local_delivery_replaces_placeholders_with_signed_loopback_urls(monkeypatch):
    configure_local(monkeypatch)
    rendered = render_local_delivery_html(
        '<html><body><img src="{{OPEN_PIXEL}}"><a href="{{TRACKING_LINK}}">Abrir</a></body></html>',
        DELIVERY_ID,
    )

    assert "{{OPEN_PIXEL}}" not in rendered
    assert "{{TRACKING_LINK}}" not in rendered
    assert f"http://127.0.0.1:8010/track/local/{DELIVERY_ID}/open.gif?sig=" in rendered
    assert f"http://127.0.0.1:8010/track/local/{DELIVERY_ID}/click?sig=" in rendered


def test_local_delivery_rejects_external_references(monkeypatch):
    configure_local(monkeypatch)
    with pytest.raises(LocalTrackingError, match="referencias externas"):
        render_local_delivery_html(
            '<html><img src="{{OPEN_PIXEL}}"><a href="{{TRACKING_LINK}}">Abrir</a><img src="https://example.com/x.png"></html>',
            DELIVERY_ID,
        )


def test_tracking_routes_require_signature_and_return_only_local_content(monkeypatch):
    configure_local(monkeypatch)
    calls = []
    monkeypatch.setattr("app.main.record_local_tracking_event", lambda delivery_id, event: calls.append(event) or {
        "recorded": True,
        "campaign_id": "campaign-local",
        "landing_html": "<html><head></head><body><h1>Aprendizaje LOCAL</h1></body></html>",
    })
    rendered = render_local_delivery_html(
        '<html><body><img src="{{OPEN_PIXEL}}"><a href="{{TRACKING_LINK}}">Abrir</a></body></html>',
        DELIVERY_ID,
    )
    click_url = rendered.split('href="', 1)[1].split('"', 1)[0]
    query = parse_qs(urlparse(click_url).query)

    invalid = client.get(f"/track/local/{DELIVERY_ID}/click?sig=invalid")
    valid = client.get(f"/track/local/{DELIVERY_ID}/click?sig={query['sig'][0]}", follow_redirects=False)

    assert invalid.status_code == 200
    assert "No se registro ningun evento" in invalid.text
    assert valid.status_code == 200
    assert "location" not in valid.headers
    assert valid.headers["content-type"].startswith("text/html")
    assert "Content-Security-Policy" in valid.text
    assert "Esta vez, fue" in valid.text
    assert "avisos@avisos-corporativos.invalid" in valid.text
    assert "es ficticio" in valid.text
    assert "Aprendizaje LOCAL" not in valid.text
    assert calls == ["click"]


def test_local_environment_allows_only_groq_and_blocks_external_search(monkeypatch):
    configure_local(monkeypatch)
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "must-not-be-used")
    monkeypatch.setenv("HOOKLIGHT_SEARCH_PROVIDER", "brave")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "must-not-be-used")

    assert get_ai_provider() is not None
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "openai")
    assert get_ai_provider() is None
    with pytest.raises(SearchProviderError, match="bloqueada"):
        search_brand("Marca", "sector", "Argentina")


def test_groq_prompt_excludes_names_emails_domains_and_company(monkeypatch):
    configure_local(monkeypatch)
    request = _request_from_row(
        InstitutionalParticipantRow(
            organization_name="Empresa Secreta SA",
            organization_industry="Servicios",
            organization_domain="empresa-secreta.example",
            authorized_brand_names="Marca Secreta",
            campaign_id="privacy-test",
            campaign_goal="Capacitar a Persona Privada sin escribir persona@example.com",
            first_name="Persona",
            last_name="Privada",
            email="persona@example.com",
            area="Operaciones",
            role="Analista",
            province="Mendoza",
        )
    )

    prompt = build_campaign_prompt(request)

    for forbidden in (
        "Empresa Secreta SA",
        "empresa-secreta.example",
        "Marca Secreta",
        "Persona Privada",
        "persona@example.com",
    ):
        assert forbidden.lower() not in prompt.lower()
    assert "[identificador omitido]" not in prompt
    assert "{{SYSTEM_1_NAME}}" in prompt
    assert "[email omitido]" not in prompt


def test_live_tracking_requires_temporary_https_url(monkeypatch):
    configure_local(monkeypatch)
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_live_test")
    monkeypatch.setenv("HOOKLIGHT_PUBLIC_BASE_URL", "https://temporary-test.trycloudflare.com")

    rendered = render_local_delivery_html(
        '<html><body><img src="{{OPEN_PIXEL}}"><a href="{{TRACKING_LINK}}">Abrir</a></body></html>',
        DELIVERY_ID,
    )

    assert "https://temporary-test.trycloudflare.com/track/local/" in rendered


def test_mailgun_webhook_validates_signature_and_maps_permanent_failure(monkeypatch):
    configure_local(monkeypatch)
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_live_test")
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", "mailgun-signing-key-for-tests")
    timestamp = 1_800_000_000
    token = "mailgun-token"
    signature = hmac.new(
        b"mailgun-signing-key-for-tests",
        f"{timestamp}{token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    calls = []
    monkeypatch.setattr(
        "app.mailgun_webhooks._record_event",
        lambda event_id, signature_hash, delivery_id, event_type, occurred_at: calls.append(event_type)
        or {"recorded": True, "campaign_id": "live-test"},
    )
    payload = {
        "signature": {"timestamp": str(timestamp), "token": token, "signature": signature},
        "event-data": {
            "id": "mailgun-event-1",
            "event": "failed",
            "severity": "permanent",
            "timestamp": timestamp,
            "user-variables": {"delivery_id": str(DELIVERY_ID)},
        },
    }

    result = process_mailgun_webhook(payload, now=timestamp)

    assert result["recorded"] is True
    assert calls == ["bounce"]
    payload["signature"]["signature"] = "invalid"
    with pytest.raises(MailgunWebhookError, match="invalida"):
        process_mailgun_webhook(payload, now=timestamp)


@pytest.mark.parametrize(
    ("provider_event", "expected_event"),
    [("delivered", "delivered"), ("opened", "open"), ("clicked", "click")],
)
def test_mailgun_webhook_maps_delivery_open_and_click(monkeypatch, provider_event, expected_event):
    configure_local(monkeypatch)
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_live_test")
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", "mailgun-signing-key-for-tests")
    timestamp = 1_800_000_000
    token = f"mailgun-{provider_event}-token"
    signature = hmac.new(
        b"mailgun-signing-key-for-tests",
        f"{timestamp}{token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    calls = []
    monkeypatch.setattr(
        "app.mailgun_webhooks._record_event",
        lambda event_id, signature_hash, delivery_id, event_type, occurred_at: calls.append(event_type)
        or {"recorded": True, "campaign_id": "live-test"},
    )

    result = process_mailgun_webhook(
        {
            "signature": {"timestamp": str(timestamp), "token": token, "signature": signature},
            "event-data": {
                "id": f"mailgun-{provider_event}-1",
                "event": provider_event,
                "timestamp": timestamp,
                "user-variables": {"delivery_id": str(DELIVERY_ID)},
            },
        },
        now=timestamp,
    )

    assert result["event_type"] == expected_event
    assert calls == [expected_event]


def test_mailgun_webhook_resolves_native_n8n_message_id(monkeypatch):
    configure_local(monkeypatch)
    monkeypatch.setenv("HOOKLIGHT_MODE", "local_live_test")
    monkeypatch.setenv("MAILGUN_WEBHOOK_SIGNING_KEY", "mailgun-signing-key-for-tests")
    timestamp = 1_800_000_000
    token = "native-n8n-mailgun-token"
    signature = hmac.new(
        b"mailgun-signing-key-for-tests",
        f"{timestamp}{token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    recorded = []
    monkeypatch.setattr("app.mailgun_webhooks._delivery_id_for_provider_message", lambda value: DELIVERY_ID)
    monkeypatch.setattr(
        "app.mailgun_webhooks._record_event",
        lambda event_id, signature_hash, delivery_id, event_type, occurred_at: recorded.append(
            (delivery_id, event_type)
        ) or {"recorded": True, "campaign_id": "live-test"},
    )

    result = process_mailgun_webhook(
        {
            "signature": {"timestamp": str(timestamp), "token": token, "signature": signature},
            "event-data": {
                "id": "mailgun-native-n8n-open",
                "event": "opened",
                "timestamp": timestamp,
                "message": {"headers": {"message-id": "<mailgun-message-id>"}},
            },
        },
        now=timestamp,
    )

    assert result["event_type"] == "open"
    assert recorded == [(DELIVERY_ID, "open")]
