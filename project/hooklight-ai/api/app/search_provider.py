from .platform_settings import runtime_value
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod

from .models import EnrichmentSource
from .runtime_config import is_local_environment


class SearchProviderError(RuntimeError):
    pass


class PublicationSearchProvider(ABC):
    @abstractmethod
    def search(self, query: str) -> list[EnrichmentSource]:
        """Candidates only. Snippets never establish verification."""
        raise NotImplementedError


class NoPublicationSearch(PublicationSearchProvider):
    def search(self, query):
        return []


class BravePublicationSearch(PublicationSearchProvider):
    def search(self, query):
        if is_local_environment():raise SearchProviderError('Brave está bloqueado en LOCAL; sólo descubrimiento keyless.')
        key=os.getenv('BRAVE_SEARCH_API_KEY','').strip()
        if not key:raise SearchProviderError('Búsqueda Brave sin configurar.')
        params=urllib.parse.urlencode({'q':query[:600],'count':8,'country':'AR','search_lang':'es','safesearch':'strict'})
        request=urllib.request.Request('https://api.search.brave.com/res/v1/web/search?'+params,
            headers={'Accept':'application/json','X-Subscription-Token':key,'User-Agent':'Hooklight-research/1.0'})
        try:
            with urllib.request.urlopen(request,timeout=8) as response:
                data=response.read(512*1024+1)
                if len(data)>512*1024:raise SearchProviderError('Respuesta de búsqueda demasiado grande.')
                payload=json.loads(data)
        except (urllib.error.URLError,TimeoutError,ValueError) as exc:
            raise SearchProviderError('La búsqueda no estuvo disponible.') from exc
        return [EnrichmentSource(title=str(r.get('title') or '')[:300],url=str(r['url'])[:2000],description='')
            for r in payload.get('web',{}).get('results',[])[:8] if r.get('url') and r.get('title')]


def get_publication_search_provider():
    provider=runtime_value('HOOKLIGHT_SEARCH_PROVIDER','none').strip().lower()
    if provider=='none':return NoPublicationSearch()
    if provider=='brave':return NoPublicationSearch() if is_local_environment() else BravePublicationSearch()
    raise SearchProviderError('Proveedor de búsqueda no admitido.')


def search_brand(name: str, sector: str | None, country: str) -> list[EnrichmentSource]:
    if is_local_environment():
        raise SearchProviderError("La busqueda externa esta bloqueada en el entorno LOCAL")
    provider = runtime_value('HOOKLIGHT_SEARCH_PROVIDER', "none").strip().lower()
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
