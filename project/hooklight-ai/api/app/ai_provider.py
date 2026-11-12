from .platform_settings import runtime_value
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from abc import ABC, abstractmethod

from .runtime_config import is_local_environment


class AIProviderError(RuntimeError):
    def __init__(self,message,*,code=None):
        super().__init__(message)
        self.code=code


_last_attempt = {"status": "unchecked", "checked_at": None, "http_status": None, "retry_after_seconds": None}


def provider_diagnostics() -> dict:
    return {"provider": runtime_value('HOOKLIGHT_AI_PROVIDER', "none"), "model": os.getenv("HOOKLIGHT_AI_MODEL", ""),
            "configured": bool(os.getenv("GROQ_API_KEY", "").strip()), "fallback_available": True, **_last_attempt}


class CampaignAIProvider(ABC):
    @abstractmethod
    def generate_json(self, prompt: str, *, system_prompt: str | None = None, response_schema: dict | None = None) -> dict:
        raise NotImplementedError


class OpenAICompatibleChatProvider(CampaignAIProvider):
    def __init__(self, api_key: str, model: str, base_url: str) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.base_url = base_url.rstrip("/")
        if not self.api_key:
            raise AIProviderError("API key is not configured")

    def generate_json(self, prompt: str, *, system_prompt: str | None = None, response_schema: dict | None = None) -> dict:
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt or "Devolve solo JSON valido. No incluyas markdown ni explicaciones fuera del JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        }
        if response_schema is not None and self.model in {'openai/gpt-oss-120b','openai/gpt-oss-20b'} and self.base_url=='https://api.groq.com/openai/v1':
            body['response_format']={'type':'json_schema','json_schema':{'name':'hooklight_educational_email','strict':True,'schema':response_schema}}
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "Hooklight-AI/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=getattr(self, "request_timeout", 45)) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            _last_attempt.update(status="unavailable", checked_at=datetime.now(timezone.utc).isoformat(), http_status=getattr(exc, 'code', None))
            headers=getattr(exc,'headers',None)
            retry=headers.get('Retry-After','') if headers else ''
            _last_attempt['retry_after_seconds']=int(retry) if str(retry).isdigit() else None
            _last_attempt['rate_limit_reset_tokens']=headers.get('x-ratelimit-reset-tokens') if headers else None
            _last_attempt['rate_limit_reset_requests']=headers.get('x-ratelimit-reset-requests') if headers else None
            code=None
            if isinstance(exc,urllib.error.HTTPError):
                try:
                    error=json.loads(exc.read(16384)).get('error',{})
                    candidate=error.get('code') or error.get('type')
                    if candidate in {'json_validate_failed','rate_limit_exceeded','model_not_found','invalid_api_key','authentication_error'}:code=candidate
                except (ValueError,OSError):pass
            _last_attempt['error_code']=code
            raise AIProviderError("AI request failed",code=code) from exc

        try:
            text = raw["choices"][0]["message"]["content"]
            result = json.loads(text)
            _last_attempt.update(status="available", checked_at=datetime.now(timezone.utc).isoformat(), http_status=200,
                retry_after_seconds=None,rate_limit_reset_tokens=None,rate_limit_reset_requests=None,error_code=None)
            return result
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            _last_attempt.update(status="invalid_response", checked_at=datetime.now(timezone.utc).isoformat(), http_status=200)
            raise AIProviderError("AI response was not valid JSON") from exc


def get_ai_provider() -> CampaignAIProvider | None:
    provider_name = runtime_value('HOOKLIGHT_AI_PROVIDER', "none").strip().lower()

    if provider_name == "none":
        return None

    # The two local modes deliberately allow only Groq. Other external
    # providers stay disabled so a configuration typo cannot expand the data
    # recipients beyond the approved provider.
    if is_local_environment() and provider_name != "groq":
        return None

    if provider_name == "groq":
        return OpenAICompatibleChatProvider(
            api_key=os.getenv("GROQ_API_KEY", ""),
            model=os.getenv("HOOKLIGHT_AI_MODEL", "openai/gpt-oss-120b" if is_local_environment() else "llama-3.3-70b-versatile"),
            base_url="https://api.groq.com/openai/v1",
        )

    if provider_name == "openai":
        return OpenAICompatibleChatProvider(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            model=os.getenv("HOOKLIGHT_AI_MODEL", "gpt-4.1-mini"),
            base_url="https://api.openai.com/v1",
        )

    return None
