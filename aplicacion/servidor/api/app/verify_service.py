import os
from uuid import UUID, uuid4

from .models import (
    EmailAnalysisRequest,
    VerifyConsultationRequest,
    VerifyConsultationResponse,
    VerifyPlanChangeRequest,
    VerifyPlanChangeResponse,
    VerifyQuotaResponse,
)
from .risk_engine import analyze_email_risk, level_to_action
from .email_evidence import fingerprint_metadata
from .verify_repository import (
    VerifyUsage,
    content_hash,
    change_verify_plan,
    load_verify_usage,
    save_verify_consultation,
    visitor_hash,
)


VERIFY_ACTIONS = {level: level_to_action(level) for level in ("Bajo", "Medio", "Alto", "Critico")}


def verify_quota(visitor_id: UUID) -> VerifyQuotaResponse:
    usage = load_verify_usage(_database_url(), visitor_hash(visitor_id))
    return _quota_response(usage)


def create_verify_consultation(visitor_id: UUID, payload: VerifyConsultationRequest) -> VerifyConsultationResponse:
    analysis = analyze_email_risk(
        EmailAnalysisRequest(
            sender=payload.sender,
            subject=payload.subject,
            body=payload.content,
            links=payload.links,
            attachments=payload.attachment_names,
            link_details=payload.link_details,
            reply_to=payload.reply_to,
        )
    )
    analysis = analysis.model_copy(update={"suggested_action": VERIFY_ACTIONS[analysis.risk_level]})
    consultation_id = uuid4()
    usage = save_verify_consultation(
        database_url=_database_url(),
        consultation_id=consultation_id,
        hashed_visitor=visitor_hash(visitor_id),
        consultation_type=payload.consultation_type,
        hashed_content=content_hash(payload.sender, payload.subject, payload.content, *payload.links, *payload.attachment_names,
                                   *fingerprint_metadata(payload)),
        analysis=analysis,
    )
    return VerifyConsultationResponse(
        consultation_id=consultation_id,
        analysis=analysis,
        quota=_quota_response(usage),
    )


def update_verify_plan(principal, payload: VerifyPlanChangeRequest) -> VerifyPlanChangeResponse:
    return change_verify_plan(_database_url(), principal, payload)


def _quota_response(usage: VerifyUsage) -> VerifyQuotaResponse:
    return VerifyQuotaResponse(
        plan=usage.plan,
        remaining=usage.remaining,
        plus_expires_at=usage.plus_expires_at,
        next_available_at=usage.next_available_at,
    )


def _database_url() -> str:
    value = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("HOOKLIGHT_DATABASE_URL no está configurada.")
    return value
