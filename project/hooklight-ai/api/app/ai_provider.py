import json
import os
import urllib.error
import urllib.request
from abc import ABC, abstractmethod


class AIProviderError(RuntimeError):
    pass


class CampaignAIProvider(ABC):
    @abstractmethod
    def generate_json(self, prompt: str) -> dict:
        raise NotImplementedError


class OpenAICompatibleChatProvider(CampaignAIProvider):
    def __init__(self, api_key: str, model: str, base_url: str) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip()
        self.base_url = base_url.rstrip("/")
        if not self.api_key:
            raise AIProviderError("API key is not configured")

    def generate_json(self, prompt: str) -> dict:
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "Devolve solo JSON valido. No incluyas markdown ni explicaciones fuera del JSON.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.4,
        }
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
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise AIProviderError(f"AI request failed: {exc}") from exc

        try:
            text = raw["choices"][0]["message"]["content"]
            return json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise AIProviderError("AI response was not valid JSON") from exc


def get_ai_provider() -> CampaignAIProvider | None:
    provider_name = os.getenv("HOOKLIGHT_AI_PROVIDER", "none").strip().lower()

    if provider_name == "none":
        return None

    if provider_name == "groq":
        return OpenAICompatibleChatProvider(
            api_key=os.getenv("GROQ_API_KEY", ""),
            model=os.getenv("HOOKLIGHT_AI_MODEL", "llama-3.3-70b-versatile"),
            base_url="https://api.groq.com/openai/v1",
        )

    if provider_name == "openai":
        return OpenAICompatibleChatProvider(
            api_key=os.getenv("OPENAI_API_KEY", ""),
            model=os.getenv("HOOKLIGHT_AI_MODEL", "gpt-4.1-mini"),
            base_url="https://api.openai.com/v1",
        )

    return None
