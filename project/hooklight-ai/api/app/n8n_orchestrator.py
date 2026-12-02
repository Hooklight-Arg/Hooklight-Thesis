import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request
from uuid import uuid4

from .models import IntakeSubmissionRequest, IntakeSubmissionResponse
from .runtime_config import auth_signing_secret, n8n_webhook_base_url, production_campaigns_enabled
from .orchestration_security import issue_orchestration


class N8nOrchestrationError(RuntimeError):
    status_code = 503


def orchestrate_intake(payload: IntakeSubmissionRequest) -> IntakeSubmissionResponse:
    payload_data = payload.model_dump(mode="json")
    timestamp = int(time.time())
    nonce = str(uuid4())
    envelope = {
        "timestamp": timestamp,
        "nonce": nonce,
        "payload": payload_data,
        "signature": _intake_signature(timestamp, nonce, payload_data),
    }
    response = _post_json("hooklight-local-intake", envelope)
    return IntakeSubmissionResponse(**response)


def orchestrate_generation(campaign_id: str, authorization: str, *, email_id: str | None = None,
                           revision_request: dict | None = None) -> dict[str, object]:
    if (email_id is None) != (revision_request is None):
        raise N8nOrchestrationError('La generación por correo requiere su comando de revisión completo.')
    if production_campaigns_enabled() and email_id is None:
        raise N8nOrchestrationError('La generación de producción requiere un correo y su conjunto autorizado versionado.')
    if email_id:
        from .campaign_revisions import RevisionGenerateInput
        from pydantic import ValidationError
        try:
            request = RevisionGenerateInput.model_validate(revision_request)
            if request.recipient_set_id is None:
                raise ValueError('recipient_set_required')
        except (ValidationError, ValueError) as exc:
            raise N8nOrchestrationError('La generación por correo requiere el conjunto versionado autorizado.') from exc
    return _post_json(
        "hooklight-local-generate",
        {"campaign_id": campaign_id, **({'email_id':email_id,'revision_request':revision_request} if email_id else {})},
        authorization=authorization,
    )


def orchestrate_delivery(campaign_id: str, authorization: str) -> dict[str, object]:
    return _post_json(
        "hooklight-local-deliver",
        {"campaign_id": campaign_id},
        authorization=authorization,
    )


def orchestrate_safe_tick() -> str:
    return str(_post_json("hooklight-local-tick", {}).get("delivery", "idle"))


def orchestrate_manifest_unit(unit: dict) -> dict:
    from .campaign_execution import ExecutionDispatchInput
    from .orchestration_security import execution_resource
    reference=ExecutionDispatchInput.model_validate(unit)
    return _post_json('hooklight-manifest-execute',reference.model_dump(mode='json'),resource=execution_resource(reference))


def valid_intake_envelope(
    *,
    timestamp: int,
    nonce: str,
    payload: dict[str, object],
    signature: str,
    now: int | None = None,
) -> bool:
    reference = int(time.time()) if now is None else now
    if abs(reference - timestamp) > 120 or not nonce or not signature:
        return False
    expected = _intake_signature(timestamp, nonce, payload)
    return hmac.compare_digest(expected, signature)


def require_n8n_marker(value: str | None) -> None:
    if value != "hooklight-local-orchestrator-v1":
        raise N8nOrchestrationError("La operacion debe atravesar el workflow LOCAL de n8n.")


def _intake_signature(timestamp: int, nonce: str, payload: dict[str, object]) -> str:
    secret = auth_signing_secret()
    if len(secret.encode("utf-8")) < 32:
        raise N8nOrchestrationError("La firma interna de Hooklight no esta configurada.")
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    message = f"hooklight-n8n-intake:{timestamp}:{nonce}:{canonical}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _post_json(path: str, payload: dict[str, object], *, authorization: str | None = None, timeout: int = 60, resource: str | None = None) -> dict[str, object]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Hooklight-local-orchestrator/1.0",
    }
    if authorization:
        headers["Authorization"] = authorization
    headers["X-Hooklight-Orchestration"] = issue_orchestration(
        path, resource if resource is not None else str(payload.get("campaign_id", "")), authorization or ""
    )
    request = urllib.request.Request(
        f"{n8n_webhook_base_url()}/{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = _safe_http_error(exc)
        raise N8nOrchestrationError(f"n8n rechazo la operacion: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise N8nOrchestrationError("n8n no completo la operacion LOCAL.") from exc
    if not isinstance(body, dict):
        raise N8nOrchestrationError("n8n devolvio una respuesta invalida.")
    return body


def _safe_http_error(exc: urllib.error.HTTPError) -> str:
    try:
        body = json.loads(exc.read().decode("utf-8"))
        return str(body.get("detail") or body.get("message") or exc.code)[:300]
    except Exception:
        return str(exc.code)
