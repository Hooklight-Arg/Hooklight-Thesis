import json
from urllib.error import HTTPError, URLError

import pytest

from app import ai_provider
from app.campaign_generator import generate_campaign
from app.models import CampaignGenerationRequest


def test_local_groq_default_matches_supported_local_configuration(monkeypatch):
    monkeypatch.setenv("HOOKLIGHT_ENVIRONMENT", "local")
    monkeypatch.setenv("HOOKLIGHT_AI_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-not-for-network")
    monkeypatch.delenv("HOOKLIGHT_AI_MODEL", raising=False)
    provider = ai_provider.get_ai_provider()
    assert provider.model == "openai/gpt-oss-120b"
    assert provider.base_url == "https://api.groq.com/openai/v1"
    monkeypatch.setenv("HOOKLIGHT_AI_MODEL", "explicit-configured-model")
    assert ai_provider.get_ai_provider().model == "explicit-configured-model"


@pytest.fixture
def request_and_provider(monkeypatch):
    request = CampaignGenerationRequest(
        organization={"company_name": "QA", "industry": "Servicios"},
        participant={"first_name": "QA", "email": "qa@example.com"},
    )
    provider = ai_provider.OpenAICompatibleChatProvider(
        "synthetic-secret-not-for-network", "qa-model", "https://provider.example.test/v1"
    )
    monkeypatch.setattr("app.campaign_generator.get_ai_provider", lambda: provider)
    return request, provider


@pytest.mark.parametrize("failure", [
    TimeoutError("synthetic timeout"),
    ConnectionResetError("synthetic reset"),
    URLError("synthetic connection failure"),
    HTTPError("https://provider.example.test/v1", 503, "unavailable", {}, None),
])
def test_network_failure_uses_identified_fallback(monkeypatch, request_and_provider, failure):
    request, _ = request_and_provider
    def fail(*args, **kwargs):
        raise failure
    monkeypatch.setattr(ai_provider.urllib.request, "urlopen", fail)
    result = generate_campaign(request)
    assert result.generation_mode == "offline_fallback"
    assert result.requires_human_approval
    assert "{{TRACKING_LINK}}" in result.html_body
    assert ai_provider.provider_diagnostics()["status"] == "unavailable"


def test_success_uses_provider_content_without_fallback(monkeypatch, request_and_provider):
    request, _ = request_and_provider
    content = generate_campaign(request, force_offline=True).model_dump()
    from app.generation_context import identity
    expected_sender=identity(request)['name']
    content['html_body']=content['html_body'].replace(content['sender_name'],expected_sender)
    content['sender_name']=expected_sender
    content.pop("generation_mode")
    content["validation_warnings"] = []
    content["subject"] = "Contenido real del proveedor simulado"
    seen = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps(content)}}]}).encode()
    def respond(outbound, timeout):
        seen.append(json.loads(outbound.data))
        return Response()
    monkeypatch.setattr(ai_provider.urllib.request, "urlopen", respond)
    result = generate_campaign(request)
    assert result.generation_mode == "ai_provider"
    assert result.subject == content["subject"]
    assert result.validation_warnings == []
    assert result.requires_human_approval
    assert seen[0]["response_format"] == {"type": "json_object"}
    assert ai_provider.provider_diagnostics()["http_status"] == 200
