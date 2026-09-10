import json
import os
import base64
import urllib.error
import urllib.request
from uuid import uuid4

from fastapi import HTTPException

from .models import (
    ApprovalConfirmationRequest,
    ApprovalConfirmationResponse,
    IntakeSubmissionRequest,
    IntakeSubmissionResponse,
)
from .pdf_documents import build_authorization_receipt


def submit_intake(payload: IntakeSubmissionRequest) -> IntakeSubmissionResponse:
    webhook_url = os.getenv("HOOKLIGHT_INTAKE_WEBHOOK_URL", "").strip()
    webhook_secret = os.getenv("HOOKLIGHT_INTAKE_WEBHOOK_SECRET", "").strip()
    if not webhook_url or not webhook_secret:
        raise HTTPException(status_code=503, detail="El formulario aún no está conectado con el flujo de ingreso.")

    submission_id = str(uuid4())
    body = payload.model_dump(mode="json")
    body["submission_id"] = submission_id
    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Hooklight-Webhook-Secret": webhook_secret,
            "User-Agent": "Hooklight-AI/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status < 200 or response.status >= 300:
                raise HTTPException(status_code=502, detail="El flujo de ingreso rechazo la solicitud.")
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=502, detail="No se pudo contactar el flujo de ingreso.") from exc

    return IntakeSubmissionResponse(
        accepted=True,
        submission_id=submission_id,
        message="La autorización institucional y el período elegido fueron registrados correctamente.",
        receipt_pdf_base64=base64.b64encode(build_authorization_receipt(payload, submission_id)).decode("ascii"),
    )


def submit_approval(payload: ApprovalConfirmationRequest) -> ApprovalConfirmationResponse:
    webhook_url = os.getenv("HOOKLIGHT_APPROVAL_WEBHOOK_URL", "").strip()
    webhook_secret = os.getenv("HOOKLIGHT_APPROVAL_WEBHOOK_SECRET", "").strip()
    if not webhook_url or not webhook_secret:
        raise HTTPException(status_code=503, detail="La confirmacion aun no esta conectada con el flujo de aprobacion.")

    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload.model_dump(), ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Hooklight-Webhook-Secret": webhook_secret,
            "User-Agent": "Hooklight-AI/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8") or "{}")
    except (urllib.error.URLError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=502, detail="No se pudo confirmar la decision.") from exc

    if not result.get("accepted"):
        raise HTTPException(status_code=409, detail=result.get("message") or "El enlace no es valido o ya fue utilizado.")
    return ApprovalConfirmationResponse(
        accepted=True,
        action=payload.action,
        message=str(result.get("message") or "La decision fue registrada correctamente."),
    )
