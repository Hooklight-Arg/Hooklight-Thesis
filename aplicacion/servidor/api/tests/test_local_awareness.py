import base64
import hashlib
import re
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.local_tracking import LocalTrackingError, local_awareness_html, safe_local_landing_html
from app.main import app


@pytest.fixture(autouse=True)
def local_environment(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")


def test_common_page_discards_provider_html_and_campaign_identifiers():
    groq = safe_local_landing_html('<script>alert("untrusted")</script>', "private-campaign")
    fallback = safe_local_landing_html('<img src="https://external.example/pixel">', "other-campaign")
    assert groq == fallback
    assert "private-campaign" not in groq
    assert "untrusted" not in groq
    assert "external.example" not in groq
    scripts = re.findall(r"<script>(.*?)</script>", groq, re.DOTALL)
    assert len(scripts) == 1
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in groq
    assert "connect-src 'none'" in groq
    assert "__LOCAL_AWARENESS_CSP__" not in groq


def test_preview_never_records_events_or_reads_campaign(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The preview must not touch tracking persistence")
    monkeypatch.setattr("app.main.record_local_tracking_event", forbidden)
    with TestClient(app, base_url="http://127.0.0.1:8010") as client:
        response = client.get("/track/local/preview")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    assert "Desencriptando credenciales" in response.text


@pytest.mark.parametrize("environment,host", [("production", "127.0.0.1"), ("local", "public.example")])
def test_preview_unavailable_outside_local(monkeypatch, environment, host):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", environment)
    client = TestClient(app, base_url=f"http://{host}")
    assert client.get("/track/local/preview").status_code == 404


def test_renderer_rejects_nonlocal_environment(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "production")
    with pytest.raises(LocalTrackingError):
        local_awareness_html()


@pytest.mark.parametrize("valid,result", [(False, None), (True, None)])
def test_invalid_or_closed_link_never_shows_cinematic(monkeypatch, valid, result):
    monkeypatch.setattr("app.main.valid_tracking_signature", lambda *args: valid)
    monkeypatch.setattr("app.main.record_local_tracking_event", lambda *args: result)
    response = TestClient(app).get(f"/track/local/{UUID(int=1)}/click?sig=test")
    assert "No se registro ningun evento" in response.text
    assert "cinematic" not in response.text
