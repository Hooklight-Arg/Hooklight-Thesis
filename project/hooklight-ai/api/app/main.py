import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from .auth import (
    AuthPrincipal,
    authenticate_local_user,
    configured_cors_origins,
    exchange_oidc_code,
    principal_response,
    public_auth_capabilities,
    public_oidc_config,
    operator_organizations,
    require_authenticated_user,
    require_campaign_management_access,
    require_operator_approval_access,
    require_operator_manage_access,
    require_operator_read_access,
    require_partner_admin_access,
    require_partner_manage_access,
    require_partner_read_access,
    require_platform_admin_access,
    switch_operator_organization,
)
from .academy_repository import AcademyRepositoryError
from .academy_service import (
    organization_academy_overview,
    personal_academy_path,
    submit_organization_attempt,
    submit_personal_attempt,
)
from .campaign_schedule_repository import CampaignSchedulePersistenceError, persist_campaign_schedule
from .campaign_generator import (
    build_batch_approval_recommendation,
    generate_campaign,
    generate_campaign_from_row,
    generate_campaign_variants_from_row,
)
from .campaign_scheduler import build_campaign_schedule_preview
from .brand_enricher import enrich_brand
from .brand_matching import match_brand
from .intake_service import submit_approval, submit_intake
from .local_services import load_local_service_status
from .local_delivery_worker import local_delivery_worker_enabled, run_local_delivery_worker
from .email_transport import capture_email_in_mailpit
from .final_report import FinalReportError, build_campaign_final_report_pdf, load_campaign_final_report
from .guard_repository import (
    GuardRepositoryError,
    load_guard_status,
    save_guard_analysis,
    set_guard_authorization,
)
from .models import (
    BrandEnrichmentRequest,
    BrandEnrichmentResponse,
    BrandMatchRequest,
    BrandMatchResponse,
    ApprovalConfirmationRequest,
    ApprovalConfirmationResponse,
    CampaignBatchGenerationRequest,
    CampaignBatchGenerationResponse,
    CampaignBatchItemResult,
    CampaignGenerationRequest,
    CampaignSchedulePreviewRequest,
    CampaignSchedulePreviewResponse,
    CampaignScheduleCommitResponse,
    EmailAnalysisRequest,
    EmailAnalysisResponse,
    AuthenticatedUserResponse,
    AuthCapabilitiesResponse,
    GeneratedCampaign,
    GeneratedCampaignDraftResponse,
    GeneratedCampaignVariantSetResponse,
    GuardAuthorizationRequest,
    GuardAuthorizationResponse,
    GuardStatusResponse,
    InstitutionalParticipantRow,
    IntakeSubmissionRequest,
    IntakeSubmissionResponse,
    LocalEmailCaptureRequest,
    LocalEmailCaptureResponse,
    LocalLoginRequest,
    OIDCAuthConfigResponse,
    OIDCExchangeRequest,
    OIDCExchangeResponse,
    OperatorCampaignActivationRequest,
    OperatorCampaignDeactivationRequest,
    OperatorDraftBatchReviewRequest,
    OperatorDraftUpdateRequest,
    OperatorIntakeReviewRequest,
    OperatorOrganizationSwitchRequest,
    OperatorScheduleRequest,
    OperatorSystemReviewRequest,
    AcademyAttemptRequest,
    AcademyAttemptResponse,
    AcademyOrganizationOverviewResponse,
    AcademyPathResponse,
    VerifyConsultationRequest,
    VerifyConsultationResponse,
    VerifyQuotaResponse,
    VerifyPlanChangeRequest,
    VerifyPlanChangeResponse,
    PartnerAuthorizationCreateRequest,
    PartnerClientCreateRequest,
    PartnerOnboardingUpdateRequest,
    PartnerProductUpdateRequest,
    PartnerTeamMemberRequest,
)
from .operator_repository import (
    OperatorRepositoryError,
    activate_campaign,
    deactivate_campaign,
    list_campaign_drafts,
    list_intake_submissions,
    list_recipients,
    list_security_audit,
    load_campaign_monitoring,
    load_intake_submission,
    load_operator_overview,
    review_campaign_drafts,
    review_company_system,
    review_intake,
    update_campaign_draft,
)
from .operator_service import (
    commit_operator_schedule,
    generate_operator_campaign_drafts,
    preview_operator_schedule,
)
from .partner_repository import (
    PartnerRepositoryError,
    create_partner_authorization,
    create_partner_client,
    load_partner_overview,
    update_partner_onboarding,
    update_partner_product,
    upsert_partner_team_member,
)
from .risk_engine import analyze_email_risk
from .participant_import import parse_participants_workbook
from .rate_limit import limit_auth_exchange, limit_email_analysis, limit_local_login, limit_verify_consultation
from .runtime_config import runtime_readiness, validate_startup_configuration
from .verify_repository import VerifyQuotaExceededError
from .verify_service import create_verify_consultation, update_verify_plan, verify_quota


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_startup_configuration()
    stop_event = asyncio.Event()
    worker_task = None
    if local_delivery_worker_enabled():
        worker_task = asyncio.create_task(run_local_delivery_worker(stop_event))
    try:
        yield
    finally:
        if worker_task is not None:
            stop_event.set()
            await worker_task

app = FastAPI(
    title="Hooklight IA API",
    description="API defensiva para generacion de campanas simuladas y analisis de correos sospechosos.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins(),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Hooklight-Verify-Visitor", "X-Hooklight-Academy-Learner"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "hooklight-ia"}


@app.get("/health/ready")
def health_ready() -> JSONResponse:
    report = runtime_readiness(check_database=True)
    return JSONResponse(report, status_code=200 if report["status"] == "ready" else 503)


@app.get("/v1/auth/config", response_model=OIDCAuthConfigResponse)
def auth_config() -> OIDCAuthConfigResponse:
    return public_oidc_config()


@app.get("/v1/auth/capabilities", response_model=AuthCapabilitiesResponse)
def auth_capabilities() -> AuthCapabilitiesResponse:
    return public_auth_capabilities()


@app.post("/v1/auth/local-login", response_model=OIDCExchangeResponse, dependencies=[Depends(limit_local_login)])
def auth_local_login(payload: LocalLoginRequest) -> OIDCExchangeResponse:
    return authenticate_local_user(payload)


@app.post("/v1/auth/exchange", response_model=OIDCExchangeResponse, dependencies=[Depends(limit_auth_exchange)])
def auth_exchange(payload: OIDCExchangeRequest) -> OIDCExchangeResponse:
    return exchange_oidc_code(payload)


@app.get("/v1/auth/me", response_model=AuthenticatedUserResponse)
def auth_me(principal: AuthPrincipal = Depends(require_authenticated_user)) -> AuthenticatedUserResponse:
    return principal_response(principal)


@app.get("/v1/auth/organizations")
def auth_organizations(principal: AuthPrincipal = Depends(require_operator_read_access)) -> dict[str, object]:
    return {"organizations": operator_organizations(principal), "selected_organization_id": principal.organization_id}


@app.post("/v1/auth/organization", response_model=OIDCExchangeResponse)
def auth_switch_organization(
    payload: OperatorOrganizationSwitchRequest,
    principal: AuthPrincipal = Depends(require_operator_read_access),
) -> OIDCExchangeResponse:
    return switch_operator_organization(principal, payload)


@app.get("/intake", include_in_schema=False)
def intake_redirect() -> RedirectResponse:
    return RedirectResponse(url="/intake/", status_code=307)


@app.get("/intake/", include_in_schema=False)
def intake_form() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.html")


@app.get("/intake/intake.html", include_in_schema=False)
def intake_form_file() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.html")


@app.get("/intake/intake.css", include_in_schema=False)
def intake_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.css", media_type="text/css")


@app.get("/intake/intake.js", include_in_schema=False)
def intake_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.js", media_type="text/javascript")


@app.get("/intake/terminos", include_in_schema=False)
def intake_terms() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake-terms.html")


@app.get("/intake/intake-terms.html", include_in_schema=False)
def intake_terms_file() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake-terms.html")


@app.get("/intake/intake-complete.html", include_in_schema=False)
def intake_complete_file() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake-complete.html")


@app.get("/intake/documento_informativo_previo_hooklight.pdf", include_in_schema=False)
def intake_information_pdf() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "documento_informativo_previo_hooklight.pdf",
        media_type="application/pdf",
        filename="documento_informativo_previo_hooklight.pdf",
    )


@app.get("/intake/plantilla-participantes.xlsx", include_in_schema=False)
def intake_participants_template() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "plantilla_participantes_hooklight.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="plantilla_participantes_hooklight.xlsx",
    )


@app.get("/intake/plantilla_participantes_hooklight.xlsx", include_in_schema=False)
def intake_participants_template_file() -> FileResponse:
    return intake_participants_template()


@app.get("/operator", include_in_schema=False)
def operator_redirect() -> RedirectResponse:
    return RedirectResponse(url="/operator/", status_code=307)


@app.get("/local", include_in_schema=False)
def local_home_redirect() -> RedirectResponse:
    return RedirectResponse(url="/local/", status_code=307)


@app.get("/local/", include_in_schema=False)
def local_home() -> FileResponse:
    return FileResponse(STATIC_DIR / "local-home.html")


@app.get("/local/local-home.css", include_in_schema=False)
def local_home_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "local-home.css", media_type="text/css")


@app.get("/local/local-home.js", include_in_schema=False)
def local_home_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "local-home.js", media_type="text/javascript")


@app.get("/v1/local/services", include_in_schema=False)
def local_services() -> dict[str, object]:
    try:
        return load_local_service_status()
    except RuntimeError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/operator/", include_in_schema=False)
def operator_panel() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.html")


@app.get("/operator/operator.css", include_in_schema=False)
def operator_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.css", media_type="text/css")


@app.get("/operator/operator.js", include_in_schema=False)
def operator_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.js", media_type="text/javascript")


@app.get("/partner", include_in_schema=False)
def partner_redirect() -> RedirectResponse:
    return RedirectResponse(url="/partner/", status_code=307)


@app.get("/partner/", include_in_schema=False)
def partner_panel() -> FileResponse:
    return FileResponse(STATIC_DIR / "partner.html")


@app.get("/partner/partner.css", include_in_schema=False)
def partner_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "partner.css", media_type="text/css")


@app.get("/partner/partner.js", include_in_schema=False)
def partner_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "partner.js", media_type="text/javascript")


@app.post("/intake/participants/parse", include_in_schema=False)
async def intake_participants_parse(request: Request) -> dict[str, object]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    allowed_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if content_type != allowed_type:
        return {"accepted": False, "message": "Seleccione un archivo Excel .xlsx válido.", "participants": []}
    participants = parse_participants_workbook(await request.body())
    return {"accepted": True, "count": len(participants), "participants": participants}


@app.post("/intake/submissions", response_model=IntakeSubmissionResponse)
def intake_submissions(payload: IntakeSubmissionRequest) -> IntakeSubmissionResponse:
    return submit_intake(payload)


@app.get("/reviews/{token}", response_class=HTMLResponse, include_in_schema=False)
def review_confirmation(token: str, action: str = "approved") -> HTMLResponse:
    allowed_actions = {"approved": "Aprobar y continuar", "correction_requested": "Solicitar corrección", "rejected": "Rechazar"}
    try:
        safe_token = str(UUID(token))
    except ValueError:
        return HTMLResponse("Enlace de revisión inválido.", status_code=400)
    if action not in allowed_actions:
        return HTMLResponse("Enlace de revisión inválido.", status_code=400)
    title = allowed_actions[action]
    return HTMLResponse(f"""<!doctype html><html lang=\"es\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{title}</title><style>body{{font-family:Segoe UI,sans-serif;background:#071426;color:#eef5ff;margin:0;display:grid;place-items:center;min-height:100vh}}main{{width:min(560px,90vw);background:#0d2440;border:1px solid #31577d;border-radius:18px;padding:30px}}button{{background:#ffad52;border:0;border-radius:10px;padding:13px 18px;font-weight:700;cursor:pointer}}textarea{{width:100%;box-sizing:border-box;margin:12px 0;padding:10px;border-radius:8px}}p{{color:#b7cbe1}}</style></head><body><main><h1>{title}</h1><p>Confirmá la acción. Este paso evita que un analizador automático de correos tome la decisión por vos.</p><textarea id=\"notes\" placeholder=\"Observaciones opcionales\"></textarea><button id=\"confirm\">Confirmar</button><p id=\"status\"></p></main><script>document.querySelector('#confirm').onclick=async()=>{{const b=document.querySelector('#confirm');b.disabled=true;const r=await fetch('/reviews/confirm',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{token:{safe_token!r},action:{action!r},notes:document.querySelector('#notes').value||null}})}});const j=await r.json();document.querySelector('#status').textContent=j.message||j.detail||'No se pudo registrar la decisión.';if(!r.ok)b.disabled=false;}};</script></body></html>""")


@app.post("/reviews/confirm", response_model=ApprovalConfirmationResponse)
def reviews_confirm(payload: ApprovalConfirmationRequest) -> ApprovalConfirmationResponse:
    return submit_approval(payload)


@app.post("/brands/match", response_model=BrandMatchResponse)
def brands_match(payload: BrandMatchRequest) -> BrandMatchResponse:
    return match_brand(payload)


@app.post("/brands/enrich", response_model=BrandEnrichmentResponse)
def brands_enrich(payload: BrandEnrichmentRequest) -> BrandEnrichmentResponse:
    return enrich_brand(payload)


@app.post("/campaigns/generate", response_model=GeneratedCampaign)
def campaigns_generate(payload: CampaignGenerationRequest) -> GeneratedCampaign:
    return generate_campaign(payload)


@app.post("/campaigns/generate-from-row", response_model=GeneratedCampaignDraftResponse)
def campaigns_generate_from_row(payload: InstitutionalParticipantRow) -> GeneratedCampaignDraftResponse:
    return generate_campaign_from_row(payload)


@app.post("/campaigns/generate-variants-from-row", response_model=GeneratedCampaignVariantSetResponse)
def campaigns_generate_variants_from_row(payload: InstitutionalParticipantRow) -> GeneratedCampaignVariantSetResponse:
    return generate_campaign_variants_from_row(payload, variant_count=4)


@app.post("/internal/local-email-capture", response_model=LocalEmailCaptureResponse, include_in_schema=False)
def local_email_capture(
    payload: LocalEmailCaptureRequest,
    x_hooklight_local_transport_token: str | None = Header(default=None),
) -> LocalEmailCaptureResponse:
    return capture_email_in_mailpit(payload, x_hooklight_local_transport_token)


@app.post("/campaigns/generate-batch", response_model=CampaignBatchGenerationResponse)
def campaigns_generate_batch(payload: CampaignBatchGenerationRequest) -> CampaignBatchGenerationResponse:
    results: list[CampaignBatchItemResult] = []

    for item in payload.items:
        campaign = generate_campaign(item)
        results.append(
            CampaignBatchItemResult(
                participant_email=item.participant.email,
                participant_area=item.participant.area,
                participant_role=item.participant.role,
                recipient_type=item.participant.recipient_type,
                recipient_label=(
                    item.participant.shared_mailbox_label
                    if item.participant.recipient_type == "shared_mailbox"
                    else None
                ),
                campaign=campaign,
            )
        )

    items_with_warnings = sum(1 for result in results if result.campaign.validation_warnings)
    return CampaignBatchGenerationResponse(
        total_items=len(payload.items),
        generated_items=len(results),
        items_with_warnings=items_with_warnings,
        approval_recommendation=build_batch_approval_recommendation(len(results), items_with_warnings),
        results=results,
    )


@app.post("/campaigns/schedule/preview", response_model=CampaignSchedulePreviewResponse)
@app.post("/v1/campaigns/schedule/preview", response_model=CampaignSchedulePreviewResponse)
def campaigns_schedule_preview(
    payload: CampaignSchedulePreviewRequest,
    _principal: AuthPrincipal = Depends(require_campaign_management_access),
) -> CampaignSchedulePreviewResponse:
    """Calculate a disabled, side-effect-free schedule. It never sends or persists email."""
    return build_campaign_schedule_preview(payload)


@app.post("/campaigns/schedule/commit", response_model=CampaignScheduleCommitResponse)
@app.post("/v1/campaigns/schedule/commit", response_model=CampaignScheduleCommitResponse)
def campaigns_schedule_commit(
    payload: CampaignSchedulePreviewRequest,
    principal: AuthPrincipal = Depends(require_campaign_management_access),
) -> CampaignScheduleCommitResponse:
    """Persist an approved schedule while keeping execution disabled."""
    try:
        return persist_campaign_schedule(payload, principal)
    except CampaignSchedulePersistenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/v1/campaigns/{campaign_id}/final-report", response_class=Response)
def campaigns_final_report(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_campaign_management_access),
) -> Response:
    try:
        report = load_campaign_final_report(campaign_id, principal)
    except FinalReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    filename = f"hooklight-informe-final-{campaign_id}.pdf".replace('"', "")
    return Response(
        content=build_campaign_final_report_pdf(report),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _operator_result(callback):
    try:
        return callback()
    except (OperatorRepositoryError, CampaignSchedulePersistenceError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _partner_result(callback):
    try:
        return callback()
    except PartnerRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/v1/partner/overview")
def partner_overview(principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: load_partner_overview(principal))


@app.post("/v1/partner/organizations", status_code=201)
def partner_create_organization(
    payload: PartnerClientCreateRequest,
    principal: AuthPrincipal = Depends(require_partner_manage_access),
):
    return _partner_result(lambda: create_partner_client(principal, payload))


@app.patch("/v1/partner/organizations/{client_id}/onboarding")
def partner_update_onboarding(
    client_id: UUID,
    payload: PartnerOnboardingUpdateRequest,
    principal: AuthPrincipal = Depends(require_partner_manage_access),
):
    return _partner_result(lambda: update_partner_onboarding(principal, str(client_id), payload))


@app.put("/v1/partner/organizations/{client_id}/products")
def partner_update_product(
    client_id: UUID,
    payload: PartnerProductUpdateRequest,
    principal: AuthPrincipal = Depends(require_partner_manage_access),
):
    return _partner_result(lambda: update_partner_product(principal, str(client_id), payload))


@app.post("/v1/partner/organizations/{client_id}/authorizations", status_code=201)
def partner_create_authorization(
    client_id: UUID,
    payload: PartnerAuthorizationCreateRequest,
    principal: AuthPrincipal = Depends(require_partner_manage_access),
):
    return _partner_result(lambda: create_partner_authorization(principal, str(client_id), payload))


@app.put("/v1/partner/team")
def partner_update_team(
    payload: PartnerTeamMemberRequest,
    principal: AuthPrincipal = Depends(require_partner_admin_access),
):
    return _partner_result(lambda: upsert_partner_team_member(principal, payload))


@app.get("/v1/operator/overview")
def operator_overview(principal: AuthPrincipal = Depends(require_operator_read_access)):
    return _operator_result(lambda: load_operator_overview(principal))


@app.get("/v1/operator/intakes")
def operator_intakes(principal: AuthPrincipal = Depends(require_operator_read_access)):
    return _operator_result(lambda: {"items": list_intake_submissions(principal)})


@app.get("/v1/operator/intakes/{submission_id}")
def operator_intake_detail(
    submission_id: UUID,
    principal: AuthPrincipal = Depends(require_operator_read_access),
):
    return _operator_result(lambda: load_intake_submission(principal, str(submission_id)))


@app.get("/v1/operator/intakes/{submission_id}/recipients")
def operator_intake_recipients(
    submission_id: UUID,
    include_individual_detail: bool = Query(default=False),
    reason: str | None = Query(default=None, max_length=2000),
    principal: AuthPrincipal = Depends(require_operator_read_access),
):
    if include_individual_detail and principal.role not in {"platform_admin", "campaign_manager", "approver"}:
        raise HTTPException(status_code=403, detail="Individual detail permission is required")
    return _operator_result(
        lambda: list_recipients(
            principal,
            str(submission_id),
            include_individual_detail=include_individual_detail,
            reason=reason,
        )
    )


@app.post("/v1/operator/intakes/{submission_id}/review")
def operator_review_intake(
    submission_id: UUID,
    payload: OperatorIntakeReviewRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: review_intake(principal, str(submission_id), payload))


@app.post("/v1/operator/systems/{system_id}/review")
def operator_review_system(
    system_id: UUID,
    payload: OperatorSystemReviewRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: review_company_system(principal, str(system_id), payload))


@app.post("/v1/operator/campaigns/{campaign_id}/drafts/generate")
def operator_generate_drafts(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    return _operator_result(lambda: generate_operator_campaign_drafts(principal, campaign_id))


@app.get("/v1/operator/campaigns/{campaign_id}/drafts")
def operator_campaign_drafts(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_read_access),
):
    return _operator_result(lambda: {"items": list_campaign_drafts(principal, campaign_id)})


@app.patch("/v1/operator/drafts/{draft_id}")
def operator_update_draft(
    draft_id: UUID,
    payload: OperatorDraftUpdateRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    return _operator_result(lambda: update_campaign_draft(principal, str(draft_id), payload))


@app.post("/v1/operator/campaigns/{campaign_id}/drafts/review")
def operator_review_drafts(
    campaign_id: str,
    payload: OperatorDraftBatchReviewRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: review_campaign_drafts(principal, campaign_id, payload))


@app.post("/v1/operator/campaigns/{campaign_id}/schedule/preview", response_model=CampaignSchedulePreviewResponse)
def operator_schedule_preview(
    campaign_id: str,
    payload: OperatorScheduleRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    return _operator_result(lambda: preview_operator_schedule(principal, campaign_id, payload))


@app.post("/v1/operator/campaigns/{campaign_id}/schedule/confirm", response_model=CampaignScheduleCommitResponse)
def operator_schedule_confirm(
    campaign_id: str,
    payload: OperatorScheduleRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    return _operator_result(lambda: commit_operator_schedule(principal, campaign_id, payload))


@app.post("/v1/operator/campaigns/{campaign_id}/activate")
def operator_activate_campaign(
    campaign_id: str,
    payload: OperatorCampaignActivationRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: activate_campaign(principal, campaign_id, payload.notes))


@app.post("/v1/operator/campaigns/{campaign_id}/deactivate")
def operator_deactivate_campaign(
    campaign_id: str,
    payload: OperatorCampaignDeactivationRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: deactivate_campaign(principal, campaign_id, payload.reason))


@app.get("/v1/operator/campaigns/{campaign_id}/monitoring")
def operator_campaign_monitoring(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_read_access),
):
    return _operator_result(lambda: load_campaign_monitoring(principal, campaign_id))


@app.get("/v1/operator/campaigns/{campaign_id}/report.pdf", response_class=Response)
def operator_campaign_report(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_read_access),
) -> Response:
    try:
        report = load_campaign_final_report(campaign_id, principal)
    except FinalReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return Response(
        content=build_campaign_final_report_pdf(report),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="hooklight-informe-final-{campaign_id}.pdf"'},
    )


@app.get("/v1/operator/audit")
def operator_audit(
    campaign_id: str | None = Query(default=None, max_length=200),
    principal: AuthPrincipal = Depends(require_operator_read_access),
):
    return _operator_result(lambda: {"items": list_security_audit(principal, campaign_id)})


@app.get("/v1/guard/status", response_model=GuardStatusResponse)
def guard_status(principal: AuthPrincipal = Depends(require_authenticated_user)) -> GuardStatusResponse:
    try:
        return load_guard_status(principal)
    except GuardRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/v1/operator/guard/authorization", response_model=GuardAuthorizationResponse)
def operator_guard_authorization(
    payload: GuardAuthorizationRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
) -> GuardAuthorizationResponse:
    try:
        status = set_guard_authorization(principal, enabled=payload.enabled, reason=payload.reason)
    except GuardRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return GuardAuthorizationResponse(
        status=status,
        message="Guard quedó habilitado." if payload.enabled else "Guard quedó deshabilitado.",
    )


@app.post("/v1/emails/analyze", response_model=EmailAnalysisResponse, dependencies=[Depends(limit_email_analysis)])
def emails_analyze(
    payload: EmailAnalysisRequest,
    principal: AuthPrincipal = Depends(require_authenticated_user),
) -> EmailAnalysisResponse:
    try:
        status = load_guard_status(principal)
        if not status.available:
            raise GuardRepositoryError(status.blocked_reason or "Guard no está disponible.", status_code=409 if status.campaign_active else 403)
        analysis = analyze_email_risk(payload)
        save_guard_analysis(principal, payload, analysis)
        return analysis
    except GuardRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/v1/verify/quota", response_model=VerifyQuotaResponse)
def public_verify_quota(
    visitor_id: UUID = Header(alias="X-Hooklight-Verify-Visitor"),
) -> VerifyQuotaResponse:
    return verify_quota(visitor_id)


@app.post("/v1/operator/verify/plan", response_model=VerifyPlanChangeResponse)
def operator_verify_plan(
    payload: VerifyPlanChangeRequest,
    principal: AuthPrincipal = Depends(require_platform_admin_access),
) -> VerifyPlanChangeResponse:
    try:
        return update_verify_plan(principal, payload)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post(
    "/v1/verify/consultations",
    response_model=VerifyConsultationResponse,
    dependencies=[Depends(limit_verify_consultation)],
)
def public_verify_consultation(
    payload: VerifyConsultationRequest,
    visitor_id: UUID = Header(alias="X-Hooklight-Verify-Visitor"),
) -> VerifyConsultationResponse:
    try:
        return create_verify_consultation(visitor_id, payload)
    except VerifyQuotaExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


@app.get("/v1/academy/path", response_model=AcademyPathResponse)
def public_academy_path(
    learner_id: UUID = Header(alias="X-Hooklight-Academy-Learner"),
) -> AcademyPathResponse:
    try:
        return personal_academy_path(learner_id)
    except AcademyRepositoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/academy/lessons/{lesson_slug}/attempts", response_model=AcademyAttemptResponse)
def public_academy_attempt(
    lesson_slug: str,
    payload: AcademyAttemptRequest,
    learner_id: UUID = Header(alias="X-Hooklight-Academy-Learner"),
) -> AcademyAttemptResponse:
    try:
        return submit_personal_attempt(learner_id, lesson_slug, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="El contenido de Academy no existe.") from exc
    except AcademyRepositoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/academy/organization/overview", response_model=AcademyOrganizationOverviewResponse)
def academy_organization_overview(
    principal: AuthPrincipal = Depends(require_operator_read_access),
) -> AcademyOrganizationOverviewResponse:
    try:
        return organization_academy_overview(principal)
    except AcademyRepositoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/academy/organization/lessons/{lesson_slug}/attempts", response_model=AcademyAttemptResponse)
def academy_organization_attempt(
    lesson_slug: str,
    payload: AcademyAttemptRequest,
    principal: AuthPrincipal = Depends(require_authenticated_user),
) -> AcademyAttemptResponse:
    try:
        return submit_organization_attempt(principal, lesson_slug, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="El contenido de Academy no existe.") from exc
    except AcademyRepositoryError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
