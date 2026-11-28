import importlib
from unittest.mock import Mock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import public_contact


PAYLOAD = {
    "name": "Persona de ejemplo",
    "email": "consulta@example.com",
    "need": "privacy",
    "message": "Esta consulta es de ejemplo para probar el formulario.",
    "privacy_accepted": True,
    "website": "",
}


@pytest.fixture()
def api(monkeypatch):
    module = importlib.reload(public_contact)
    sender = Mock()
    monkeypatch.setattr(module, "deliver", sender)
    monkeypatch.setattr(module, "save_lead", Mock(return_value="lead-test"))
    monkeypatch.setattr(module, "mark_delivery", Mock())
    monkeypatch.setenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", "0")
    app = FastAPI()
    app.include_router(module.router)
    with TestClient(app) as client:
        yield client, sender


def test_accepts_and_sends_once(api):
    client, sender = api
    response = client.post("/v1/public/contact", json=PAYLOAD)
    assert response.status_code == 202
    assert response.json() == {"received": True}
    sender.assert_called_once()
    assert sender.call_args.args[0].message == PAYLOAD["message"]
    public_contact.save_lead.assert_called_once_with(sender.call_args.args[0])
    public_contact.mark_delivery.assert_called_once_with("lead-test", "sent")


@pytest.mark.parametrize(
    ("values", "status"),
    [
        ({"website": "automated"}, 400),
        ({"email": "no-es-correo"}, 422),
        ({"privacy_accepted": False}, 422),
        ({"message": "z" * 2001}, 422),
        ({"message": "z" * 20_001}, 413),
        ({"name": "Nombre\r\nBcc: victim@example.com"}, 422),
        ({"email": "consulta@example.com\r\nBcc: victim@example.com"}, 422),
        ({"name": "<script>alert(1)</script>"}, 422),
        ({"message": "<script>alert(1)</script>"}, 422),
        ({"pro_size": 10}, 422),
        ({"need": "pro", "pro_size": 0}, 422),
        ({"need": "pro", "pro_size": 1_000_001}, 422),
        ({"need": "pro", "pro_size": True}, 422),
        ({"need": "pro", "pro_size": "50"}, 422),
        ({"need": "untrusted"}, 422),
        ({"addon_selection": {"verify_pack_30": True}}, 422),
        ({"addon_selection": {"verify_pack_30": 0}}, 422),
        ({"addon_selection": {"guard_pack_60": 1.5}}, 422),
    ],
)
def test_rejects_without_delivery(api, values, status):
    client, sender = api
    response = client.post("/v1/public/contact", json={**PAYLOAD, **values})
    assert response.status_code == status
    assert PAYLOAD["message"] not in response.text
    sender.assert_not_called()
    public_contact.save_lead.assert_not_called()


def test_limits_five_requests_and_ignores_untrusted_forwarded_ip(api):
    client, sender = api
    for _ in range(5):
        assert client.post("/v1/public/contact", json=PAYLOAD).status_code == 202

    response = client.post(
        "/v1/public/contact", json=PAYLOAD, headers={"X-Forwarded-For": "192.0.2.4"}
    )
    assert response.status_code == 429
    assert 1 <= int(response.headers["Retry-After"]) <= 3600
    assert sender.call_count == 5


def test_transport_failure_is_not_reported_as_success(api):
    client, sender = api
    sender.side_effect = OSError("private diagnostic")
    response = client.post("/v1/public/contact", json=PAYLOAD)
    assert response.status_code == 503
    assert "private diagnostic" not in response.text
    public_contact.save_lead.assert_called_once()
    public_contact.mark_delivery.assert_called_once_with("lead-test", "failed")


@pytest.mark.parametrize("need", ["plus", "pro", "verify", "guard", "academy", "simulator", "partner_referred", "partner_reseller"])
def test_acquisition_choices_are_saved_and_sent(api, need):
    client, sender = api
    payload = {**PAYLOAD, "need": need}
    if need == "pro":
        payload["pro_size"] = 135
    assert client.post("/v1/public/contact", json=payload).status_code == 202
    assert sender.call_args.args[0].need == need
    assert sender.call_args.args[0].pro_size == (135 if need == "pro" else None)


def test_sanitizes_markup_without_changing_multiline_message(api):
    client, sender = api
    response = client.post("/v1/public/contact", json={**PAYLOAD,
        "name": '<img src=x onerror=alert(1)>Persona <b>Prueba</b>',
        "message": '<script>alert(1)</script>Consulta <b>editable</b>\nSegunda línea\x00',
    })
    assert response.status_code == 202
    payload = sender.call_args.args[0]
    assert payload.name == "Persona Prueba"
    assert payload.message == "Consulta editable\nSegunda línea"


def test_database_failure_prevents_email_and_success(api):
    client, sender = api
    public_contact.save_lead.side_effect = public_contact.DatabaseError("private diagnostic")
    response = client.post("/v1/public/contact", json=PAYLOAD)
    assert response.status_code == 503
    assert "private diagnostic" not in response.text
    sender.assert_not_called()


def test_delivery_record_failure_is_not_success(api):
    client, sender = api
    public_contact.mark_delivery.side_effect = public_contact.DatabaseError("private diagnostic")
    assert client.post("/v1/public/contact", json=PAYLOAD).status_code == 503
    sender.assert_called_once()


def test_lead_is_committed_before_transport_and_delivery_record(api):
    client, sender = api
    calls = Mock()
    calls.attach_mock(public_contact.save_lead, "save")
    calls.attach_mock(sender, "send")
    calls.attach_mock(public_contact.mark_delivery, "mark")
    assert client.post("/v1/public/contact", json=PAYLOAD).status_code == 202
    assert [call[0] for call in calls.mock_calls] == ["save", "send", "mark"]


def test_profile_requires_authentication(api):
    client, _ = api
    assert client.get("/v1/public/contact/profile").status_code == 401


def test_profile_returns_only_current_users_contact(monkeypatch):
    from app.auth import AuthPrincipal
    module = public_contact
    db = MagicMock()
    db.__enter__.return_value.execute.return_value.fetchone.return_value = ("Persona <b>Prueba</b>",)
    monkeypatch.setattr(module, "_database", lambda: db)
    app = FastAPI()
    app.include_router(module.router)
    user = AuthPrincipal("11111111-1111-4111-8111-111111111111", "user@example.com", None, None, "member", False)
    app.dependency_overrides[module.require_authenticated_user] = lambda: user
    with TestClient(app) as client:
        response = client.get("/v1/public/contact/profile")
    assert response.json() == {"name": "Persona Prueba", "email": "user@example.com"}
    assert response.headers["cache-control"] == "no-store"
    assert db.__enter__.return_value.execute.call_args.args[1] == (user.user_id,)


def test_production_uses_mailgun_fixed_recipient_and_plain_text(monkeypatch):
    transport = Mock()
    monkeypatch.setattr(public_contact, "is_local_environment", lambda: False)
    monkeypatch.setattr(public_contact, "_mailgun", transport)
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    monkeypatch.setenv("HOOKLIGHT_CONTACT_FROM", "contacto@hooklight.org")
    monkeypatch.setenv("HOOKLIGHT_CONTACT_TO", "ignored@example.com")
    public_contact.deliver(public_contact.ContactRequest(**{**PAYLOAD, "need": "pro", "pro_size": 135}))
    fields = transport.call_args.args[0]
    assert fields["to"] == "hooklightar@gmail.com"
    assert fields["h:Reply-To"] == PAYLOAD["email"]
    assert "135" in fields["text"] and "Pro" in fields["text"]
    assert "html" not in fields


def test_mailgun_posts_server_side_to_configured_region(monkeypatch):
    connection = MagicMock()
    connection.getresponse.return_value.__enter__.return_value.status = 200
    factory = Mock(return_value=connection)
    monkeypatch.setattr(public_contact.http.client, "HTTPSConnection", factory)
    monkeypatch.setattr(public_contact, "read_secret", lambda *args: "test-only-key")
    monkeypatch.setenv("HOOKLIGHT_CONTACT_MAILGUN_DOMAIN", "mg.example.com")
    monkeypatch.setenv("HOOKLIGHT_CONTACT_MAILGUN_REGION", "eu")
    public_contact._mailgun({"to": "hooklightar@gmail.com", "text": "Consulta de prueba"})
    factory.assert_called_once_with("api.eu.mailgun.net", timeout=10)
    args = connection.request.call_args.args
    assert args[:2] == ("POST", "/v3/mg.example.com/messages")
    assert b"hooklightar@gmail.com" in args[2]
    connection.close.assert_called_once()
