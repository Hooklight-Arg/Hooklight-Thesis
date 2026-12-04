"""Short-lived, single-use capabilities for API -> n8n -> API callbacks."""
from .admin_audit import system_connect as audited_connect
import base64
import hashlib
import hmac
import json
import os
import time
from uuid import UUID, uuid4

from fastapi import HTTPException
from .runtime_config import auth_signing_secret, is_local_environment, production_campaigns_enabled, live_campaign_mode


def orchestration_action_allowed(action: str) -> bool:
    if is_local_environment():
        return True
    return bool(production_campaigns_enabled() and live_campaign_mode()
                and len(auth_signing_secret().encode()) >= 32
                and action in {'hooklight-manifest-live', 'hooklight-manifest-live-complete',
                    'hooklight-local-generate', 'hooklight-admin-notification',
                    'hooklight-admin-notification-complete', 'hooklight-authority-notification',
                    'hooklight-authority-notification-complete'})


def issue_orchestration(action: str, resource: str, authorization: str = "") -> str:
    payload = json.dumps({"action": action, "resource": resource, "exp": int(time.time()) + 120,
                          "nonce": str(uuid4()), "bearer": hashlib.sha256(authorization.encode()).hexdigest()},
                         separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    signature = hmac.new(auth_signing_secret().encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return encoded + "." + signature


def require_orchestration(token: str | None, action: str, resource: str, authorization: str = "") -> None:
    try:
        if not orchestration_action_allowed(action) or not token:
            raise ValueError()
        encoded, signature = token.split(".")
        expected = hmac.new(auth_signing_secret().encode(), encoded.encode(), hashlib.sha256).hexdigest()
        body = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if not hmac.compare_digest(expected, signature) or not int(time.time()) <= body["exp"] <= int(time.time()) + 120:
            raise ValueError()
        if (body["action"], body["resource"], body["bearer"]) != (action, resource, hashlib.sha256(authorization.encode()).hexdigest()):
            raise ValueError()
        UUID(body["nonce"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=403, detail="La firma interna no es valida o vencio.") from None
    if not consume_nonce(body["nonce"], action):
        raise HTTPException(status_code=409, detail="La operacion interna ya fue consumida.")


def consume_nonce(nonce: str, action: str) -> bool:
    import psycopg
    with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"]) as connection:
        row = connection.execute(
            "INSERT INTO local_orchestration_receipts(nonce,action) VALUES (%s::uuid,%s) ON CONFLICT DO NOTHING RETURNING nonce",
            (nonce, action),
        ).fetchone()
        connection.execute("DELETE FROM local_orchestration_receipts WHERE consumed_at < NOW() - INTERVAL '1 day'")
        return row is not None


def execution_resource(reference) -> str:
    """All identity fields and the server payload digest are signed together."""
    return json.dumps(reference.model_dump(mode='json'),sort_keys=True,separators=(',',':'))


def require_execution_capability(token: str | None, reference) -> None:
    # B10 retries use the same capability; DB execution state replaces nonce
    # consumption. This deliberately leaves legacy single-use semantics intact.
    try:
        if not is_local_environment() or not token:
            raise ValueError()
        encoded,signature=token.split('.')
        expected=hmac.new(auth_signing_secret().encode(),encoded.encode(),hashlib.sha256).hexdigest()
        body=json.loads(base64.urlsafe_b64decode(encoded+'='*(-len(encoded)%4)))
        if not hmac.compare_digest(expected,signature) or not int(time.time())<=body['exp']<=int(time.time())+120:
            raise ValueError()
        if (body['action'],body['resource'],body['bearer'])!=('hooklight-manifest-execute',execution_resource(reference),hashlib.sha256(b'').hexdigest()):
            raise ValueError()
        UUID(body['nonce'])
    except (ValueError,KeyError,TypeError):
        raise HTTPException(status_code=403,detail='La capacidad de ejecución no coincide con esta unidad.') from None
