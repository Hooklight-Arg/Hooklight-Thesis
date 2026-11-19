import importlib
from unittest.mock import Mock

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


@pytest.mark.parametrize(
    ("values", "status"),
    [
        ({"website": "automated"}, 400),
        ({"email": "no-es-correo"}, 422),
        ({"privacy_accepted": False}, 422),
        ({"message": "z" * 2001}, 422),
        ({"message": "z" * 20_001}, 413),
    ],
)
def test_rejects_without_delivery(api, values, status):
    client, sender = api
    response = client.post("/v1/public/contact", json={**PAYLOAD, **values})
    assert response.status_code == status
    assert PAYLOAD["message"] not in response.text
    sender.assert_not_called()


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
