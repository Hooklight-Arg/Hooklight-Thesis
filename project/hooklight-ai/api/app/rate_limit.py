import os
import threading
from math import ceil
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status


_LOCK = threading.Lock()
_REQUESTS: dict[str, deque[float]] = defaultdict(deque)


def trusted_proxy_hops() -> int:
    """Cantidad de reverse-proxies de confianza que agregan X-Forwarded-For.

    Por defecto 0: se ignora el encabezado X-Forwarded-For provisto por el
    cliente y se usa el par de socket directo (request.client.host). Esto deja
    intacto el comportamiento LOCAL (loopback) y evita que un atacante evada el
    limite falsificando el encabezado. En produccion detras de un unico reverse
    proxy (por ejemplo Caddy), definir HOOKLIGHT_TRUSTED_PROXY_HOPS=1 para tomar
    la IP real del cliente desde la entrada agregada por el proxy (la de mas a
    la derecha) en lugar de la de mas a la izquierda, que es falsificable.
    """
    try:
        return max(0, int(os.getenv("HOOKLIGHT_TRUSTED_PROXY_HOPS", "0")))
    except ValueError:
        return 0


def client_identifier(request: Request) -> str:
    hops = trusted_proxy_hops()
    if hops > 0:
        forwarded = [
            part.strip()
            for part in request.headers.get("x-forwarded-for", "").split(",")
            if part.strip()
        ]
        if len(forwarded) >= hops:
            return forwarded[-hops]
    return request.client.host if request.client else "unknown"


def rate_limit(*, namespace: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        client = client_identifier(request)
        key = f"{namespace}:{client}"
        now = time.monotonic()
        cutoff = now - window_seconds

        with _LOCK:
            bucket = _REQUESTS[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1,ceil(bucket[0]+window_seconds-now))
                minutes,seconds = divmod(retry,60)
                duration = ' y '.join([f'{minutes} minuto'+('s' if minutes!=1 else '')] if minutes else [])
                if seconds:
                    duration += (' y ' if minutes else '')+f'{seconds} segundo'+('s' if seconds!=1 else '')
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Demasiados intentos de ingreso. Volvé a intentar en {duration}." if namespace in {'local-login','oidc-exchange'} else "Too many requests. Try again later.",
                    headers={"Retry-After": str(retry)},
                )
            bucket.append(now)

    return dependency


limit_auth_exchange = rate_limit(namespace="oidc-exchange", limit=10, window_seconds=300)
limit_local_login = rate_limit(namespace="local-login", limit=10, window_seconds=300)
limit_email_analysis = rate_limit(namespace="email-analysis", limit=30, window_seconds=60)
limit_verify_consultation = rate_limit(namespace="verify-consultation", limit=10, window_seconds=60)

# Public, unauthenticated endpoints. Limits are generous enough for legitimate
# LOCAL use (a person submits the intake form or uploads a workbook rarely) but
# cap automated abuse. brands/match is not called by the current front-end.
limit_intake_submission = rate_limit(namespace="intake-submission", limit=10, window_seconds=300)
limit_participants_parse = rate_limit(namespace="participants-parse", limit=15, window_seconds=300)
limit_brands_match = rate_limit(namespace="brands-match", limit=30, window_seconds=60)
