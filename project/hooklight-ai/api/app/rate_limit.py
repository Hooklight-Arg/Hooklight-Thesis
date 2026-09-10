import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request, status


_LOCK = threading.Lock()
_REQUESTS: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(*, namespace: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        client = forwarded or (request.client.host if request.client else "unknown")
        key = f"{namespace}:{client}"
        now = time.monotonic()
        cutoff = now - window_seconds

        with _LOCK:
            bucket = _REQUESTS[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Try again later.",
                    headers={"Retry-After": str(window_seconds)},
                )
            bucket.append(now)

    return dependency


limit_auth_exchange = rate_limit(namespace="oidc-exchange", limit=10, window_seconds=300)
limit_local_login = rate_limit(namespace="local-login", limit=10, window_seconds=300)
limit_email_analysis = rate_limit(namespace="email-analysis", limit=30, window_seconds=60)
limit_verify_consultation = rate_limit(namespace="verify-consultation", limit=10, window_seconds=60)
