import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .models import EnrichmentSource


class SearchProviderError(RuntimeError):
    pass


def search_brand(name: str, sector: str | None, country: str) -> list[EnrichmentSource]:
    provider = os.getenv("HOOKLIGHT_SEARCH_PROVIDER", "none").strip().lower()
    if provider == "none":
        raise SearchProviderError("Search provider is not configured")
    if provider != "brave":
        raise SearchProviderError(f"Unsupported search provider: {provider}")

    api_key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    if not api_key:
        raise SearchProviderError("Brave Search API key is not configured")

    query_parts = [f'"{name}"', country]
    if sector:
        query_parts.append(sector)
    query_parts.append("sitio oficial contacto servicios")
    query = " ".join(query_parts)
    params = urllib.parse.urlencode(
        {
            "q": query,
            "count": 8,
            "country": "AR",
            "search_lang": "es",
            "safesearch": "strict",
        }
    )
    request = urllib.request.Request(
        f"https://api.search.brave.com/res/v1/web/search?{params}",
        headers={
            "Accept": "application/json",
            "X-Subscription-Token": api_key,
            "User-Agent": "Hooklight-AI/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise SearchProviderError(f"Search request failed: {exc}") from exc

    results = payload.get("web", {}).get("results", [])
    sources: list[EnrichmentSource] = []
    for result in results[:8]:
        url = str(result.get("url", "")).strip()
        title = str(result.get("title", "")).strip()
        if not url or not title:
            continue
        sources.append(
            EnrichmentSource(
                title=title[:300],
                url=url[:2000],
                description=str(result.get("description", "")).strip()[:1200],
            )
        )
    if not sources:
        raise SearchProviderError("Search returned no usable results")
    return sources
