import os
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .runtime_config import runtime_readiness
from .local_delivery_worker import local_delivery_worker_enabled


SERVICE_URLS = {
    "site": ("http://host.docker.internal:8765/index.html", "http://hooklight-web:8765/index.html"),
    "grafana": ("http://grafana:3000/api/health",),
    "mailpit": ("http://mailpit:8025/api/v1/info",),
    "n8n": ("http://n8n:5678/healthz",),
    "pgadmin": ("http://pgadmin/misc/ping", "http://pgadmin/"),
}


def _probe_service(urls: tuple[str, ...]) -> bool:
    for url in urls:
        request = Request(url, headers={"User-Agent": "Hooklight-LOCAL-status/1.0"})
        try:
            with urlopen(request, timeout=2) as response:
                if response.status < 500:
                    return True
        except HTTPError as exc:
            if exc.code < 500:
                return True
        except (OSError, URLError, TimeoutError):
            continue
    return False


def load_local_service_status() -> dict[str, object]:
    if os.getenv("HOOKLIGHT_ENVIRONMENT", "").strip().lower() != "local":
        raise RuntimeError("El estado de servicios sólo está disponible en LOCAL.")

    readiness = runtime_readiness(check_database=True)
    core_ready = readiness["status"] == "ready"
    database_ready = readiness.get("checks", {}).get("database_connectivity") == "ok"
    with ThreadPoolExecutor(max_workers=len(SERVICE_URLS)) as executor:
        futures = {name: executor.submit(_probe_service, urls) for name, urls in SERVICE_URLS.items()}
        services = {name: future.result() for name, future in futures.items()}

    services["simulator"] = core_ready
    services["partner"] = core_ready
    services["intake"] = core_ready
    services["delivery_worker"] = local_delivery_worker_enabled()
    return {
        "environment": "local",
        "api": core_ready,
        "database": database_ready,
        "services": services,
    }
