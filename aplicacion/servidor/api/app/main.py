import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request
from .institutional_terms import TERMS_COOKIE, TERMS_VERSION, acknowledged_version
from fastapi.middleware.cors import CORSMiddleware
from .auth import require_operator_internal_access
from .models import OrganizationClassification, OrganizationClassificationUpdateRequest
from .organization_repository import load_organization_directory, update_organization_classification
from .canonical_api import router as canonical_router
from .campaign_directory import router as campaign_directory_router
from .resource_names import ResourceRenameInput, rename_resource
from .campaign_creation import OrganizationCreateInput, create_manual_organization
from .campaign_creation import CampaignCreateInput, campaign_creation_options, create_context_campaign, list_context_campaigns
from .campaign_emails import (
    EmailCreateInput, EmailRenameInput, create_campaign_email, list_campaign_emails,
    load_campaign_email, load_legacy_email_attributions, rename_campaign_email,
)
from .campaign_revisions import (
    RevisionGenerateInput, RevisionEditInput, append_email_revision,
    list_email_revisions, load_email_revision,
)
from .campaign_recipients import (
    RecipientSelectionInput, load_email_recipients, preview_email_recipients, replace_email_recipients,
)
from .campaign_reviews import (
    RevisionReviewInput, list_revision_reviews, load_effective_content, preview_revision_review, review_revision,
)
from .campaign_selections import (
    SelectionPreviewInput, SelectionConfirmInput, SelectionDeselectInput,
    preview_execution_selection, load_execution_selection, confirm_execution_selection,
)
from .rate_limit import rate_limit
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
from .campaign_manifest_schedule import (
    ManifestScheduleInput, ManifestScheduleConfirmInput, preview_manifest_schedule,
    confirm_manifest_schedule, load_manifest_schedule,
)
from .campaign_execution import (
    ExecutionActivationInput, LegacyActivationInput, ExecutionDispatchInput, preview_execution_activation,
    activate_manifest_execution, dispatch_manifest_execution, load_manifest_execution, technical_principal,
)
from .campaign_generator import (
    build_batch_approval_recommendation,
    generate_campaign,
    generate_campaign_from_row,
    generate_campaign_variants_from_row,
)
from .campaign_scheduler import build_campaign_schedule_preview
from .brand_enricher import enrich_brand
from .brand_matching import match_brand, normalize_brand_name
from .brand_catalog_repository import import_brand_catalog
from .simulation_workbook import SimulationWorkbookError, parse_brand_catalog, parse_company_systems
from .simulation_workbook_sync import run_simulation_workbook_sync, workbook_path
from .intake_service import persist_orchestrated_local_intake, submit_approval, submit_intake
from .local_services import load_local_service_status
from .local_delivery_worker import (
    finalize_orchestrated_mailgun_delivery,
    local_delivery_worker_enabled,
    process_next_authorized_local_delivery,
    process_next_orchestrated_delivery,
    process_one_due_local_delivery,
    run_local_delivery_worker,
)
from .local_tracking import (
    LOCAL_PIXEL_GIF,
    LocalTrackingError,
    closed_or_invalid_landing_html,
    local_awareness_html,
    record_local_tracking_event,
    safe_local_landing_html,
    valid_tracking_signature,
)
from .email_transport import capture_email_in_mailpit
from .final_report import FinalReportError, build_campaign_final_report_pdf, load_campaign_final_report
from .guard_repository import (
    GuardRepositoryError,
    load_guard_status,
    require_guard_quota,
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
    LiveTestAuthorizationRequest,
    LocalEmailCaptureRequest,
    LocalEmailCaptureResponse,
    LocalLoginRequest,
    N8nIntakeEnvelope,
    N8nMailgunCompletionRequest,
    OIDCAuthConfigResponse,
    OIDCExchangeRequest,
    OIDCExchangeResponse,
    OperatorCampaignActivationRequest,
    OperatorCampaignCloseRequest,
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
    PartnerClientCreateRequest,
    PartnerOnboardingUpdateRequest,
    PartnerProductUpdateRequest,
    PartnerTeamMemberRequest,
    PartnerOrganizationLinkRequest,
)
from .operator_repository import (
    OperatorRepositoryError,
    activate_campaign,
    authorize_live_test,
    close_campaign_results,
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
from .n8n_orchestrator import (
    N8nOrchestrationError,
    orchestrate_delivery,
    orchestrate_generation,
    require_n8n_marker,
    valid_intake_envelope,
)
from .mailgun_webhooks import MailgunWebhookError, process_mailgun_webhook
from .orchestration_security import require_orchestration, consume_nonce, issue_orchestration
from .partner_repository import (
    PartnerRepositoryError,
    create_partner_client,
    link_partner_organization,
    update_partner_onboarding,
    update_partner_product,
    upsert_partner_team_member,
)
from .risk_engine import analyze_email_risk
from .participant_import import parse_participants_workbook
from .rate_limit import (
    limit_auth_exchange,
    limit_brands_match,
    limit_email_analysis,
    limit_intake_submission,
    limit_local_login,
    limit_participants_parse,
    limit_verify_consultation,
)
from .runtime_config import is_local_environment, runtime_readiness, validate_startup_configuration
from .verify_repository import VerifyQuotaExceededError
from .verify_service import create_verify_consultation, update_verify_plan, verify_quota


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_startup_configuration()
    stop_event = asyncio.Event()
    worker_task = None
    workbook_task = None
    authority_task = None
    draft_task = None
    research_task = None
    if is_local_environment():
        from .intake_drafts import run_expiry_worker
        draft_task = asyncio.create_task(run_expiry_worker(stop_event))
    from .authority_notifications import enabled as authority_notifications_enabled, run_worker as run_authority_notifications
    if authority_notifications_enabled():
        authority_task = asyncio.create_task(run_authority_notifications(stop_event))
    if local_delivery_worker_enabled():
        worker_task = asyncio.create_task(run_local_delivery_worker(stop_event))
    from .research_worker import enabled as catalog_research_enabled,run_worker as run_catalog_research
    if catalog_research_enabled():
        research_task=asyncio.create_task(run_catalog_research(stop_event))
    if workbook_path() is not None:
        workbook_task = asyncio.create_task(run_simulation_workbook_sync(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if research_task is not None:
            await research_task
        if draft_task is not None:
            await draft_task
        if authority_task is not None:
            await authority_task
        if worker_task is not None:
            stop_event.set()
            await worker_task
        if workbook_task is not None:
            stop_event.set()
            await workbook_task

app = FastAPI(
    title="Hooklight IA API",
    description="API defensiva para generacion de campanas simuladas y analisis de correos sospechosos.",
    version="0.1.0",
    lifespan=lifespan,
)

from .live_test import router as live_test_router
from .entitlements import router as entitlements_router, gate_request
app.include_router(entitlements_router)


@app.middleware('http')
async def subscription_gate(request: Request, call_next):
    from starlette.concurrency import run_in_threadpool
    from fastapi.responses import JSONResponse
    try:
        authorization=request.headers.get('authorization','')
        if authorization.startswith('Bearer ') and request.url.path.startswith(('/v1/','/campaigns/')):
            from .auth import verify_access_token
            from .internal_workspace import allows,is_internal
            if not allows(request.method,request.url.path):
                principal=await run_in_threadpool(verify_access_token,authorization.removeprefix('Bearer ').strip(),check_credential_stamp=False)
                if is_internal(principal.organization_id) or principal.support:
                    raise HTTPException(403,'Este contexto solo permite usar Guard, Verify y Academy.')
        await run_in_threadpool(gate_request,request)
    except HTTPException as exc:
        return JSONResponse({'detail':exc.detail},status_code=exc.status_code,headers=exc.headers)
    return await call_next(request)

app.include_router(live_test_router)
from .platform_administration import router as platform_administration_router
from .admin_audit import request_identity
app.include_router(platform_administration_router)
from .organization_deletion import router as organization_deletion_router
app.include_router(organization_deletion_router)
app.middleware('http')(request_identity)
app.include_router(canonical_router)
app.include_router(campaign_directory_router)
from .organization_directory import router as organization_directory_router
app.include_router(organization_directory_router)
from .organization_detail import router as organization_detail_router
app.include_router(organization_detail_router)
from .local_test_authorizations import router as local_test_authorizations_router
app.include_router(local_test_authorizations_router)
from .admin_configuration import router as configuration_router
app.include_router(configuration_router)
from .authorization_renewals import router as authorization_renewals_router
app.include_router(authorization_renewals_router)
from .operator_notifications import router as notifications_router
from .administrative_notifications import router as administrative_notifications_router
app.include_router(notifications_router)
app.include_router(administrative_notifications_router)
from .authority_notifications import router as authority_notifications_router
app.include_router(authority_notifications_router)
from .individual_reports import router as individual_reports_router
app.include_router(individual_reports_router)
from .campaign_automation import router as campaign_automation_router
app.include_router(campaign_automation_router)
from .campaign_batch_reviews import router as campaign_batch_reviews_router
app.include_router(campaign_batch_reviews_router)
from .intake_drafts import router as intake_drafts_router
app.include_router(intake_drafts_router)
from .password_recovery import router as password_recovery_router
app.include_router(password_recovery_router)
from .operator_login import router as operator_login_router
app.include_router(operator_login_router)
from .self_service import router as self_service_router
app.include_router(self_service_router)
from .partner_account import router as partner_account_router
app.include_router(partner_account_router)
from .operator_account import router as operator_account_router
app.include_router(operator_account_router)
from .partner_enrollment import router as partner_enrollment_router  # B4 · inscripción de partners
app.include_router(partner_enrollment_router)
from .organization_sites_api import router as organization_sites_router
app.include_router(organization_sites_router)
from .organization_reviews import router as organization_reviews_router
app.include_router(organization_reviews_router)
from .operator_metrics import router as operator_metrics_router
app.include_router(operator_metrics_router)


@app.get('/intake/intake-sites.js', include_in_schema=False)
def intake_sites_script():
    return FileResponse(STATIC_DIR / 'intake-sites.js', media_type='text/javascript', headers={'Cache-Control':'no-cache'})
from .scheduled_maintenance import router as scheduled_maintenance_router
app.include_router(scheduled_maintenance_router)
from .public_contact import router as public_contact_router
app.include_router(public_contact_router)
from .funnel_metrics import router as funnel_metrics_router
app.include_router(funnel_metrics_router)
from .partner_commercial import router as partner_commercial_router
app.include_router(partner_commercial_router)


@app.middleware('http')
async def fresh_operator_news(request,call_next):
    response=await call_next(request)
    if request.url.path.startswith(('/v1/operator/requests','/v1/operator/notifications')):
        response.headers['Cache-Control']='no-store'
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins(),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Hooklight-Verify-Visitor", "X-Hooklight-Academy-Learner"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.middleware("http")
async def prevent_stale_private_ui(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/v1/", "/operator/", "/partner/", "/local/", "/intake/renewal")):
        response.headers["Cache-Control"] = "no-store"
    return response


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


@app.get('/operator/sso-{provider}.svg', include_in_schema=False)
def operator_provider_icon(provider: str) -> FileResponse:
    if provider not in {'google','microsoft','apple-black'}:
        raise HTTPException(404, 'Archivo no disponible.')
    return FileResponse(STATIC_DIR / ('sso-' + provider + '.svg'), media_type='image/svg+xml',
                        headers={'Cache-Control':'public, max-age=86400'})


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
def auth_organizations(
    include_tests: bool = False, include_archived: bool = False,
    classification: OrganizationClassification | None = None,
    search: str = Query(default="", max_length=160),
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
    principal: AuthPrincipal = Depends(require_operator_read_access),
) -> dict[str, object]:
    try:
        return load_organization_directory(principal, include_tests=include_tests,
            include_archived=include_archived, classification=classification, search=search, limit=limit, offset=offset)
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.patch("/v1/operator/organizations/{organization_id}/classification")
def classify_organization(organization_id: UUID, payload: OrganizationClassificationUpdateRequest,
                         principal: AuthPrincipal = Depends(require_platform_admin_access)):
    try:
        return update_organization_classification(principal, organization_id, payload)
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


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
    return FileResponse(STATIC_DIR / "intake.html", headers={"Cache-Control": "no-store"})


@app.get("/intake/intake.html", include_in_schema=False)
def intake_form_file() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.html", headers={"Cache-Control": "no-store"})


@app.get('/intake/resume', include_in_schema=False)
def intake_resume_form():
    return FileResponse(STATIC_DIR / 'intake-resume.html', headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@app.get('/intake/intake-resume.js', include_in_schema=False)
def intake_resume_script():
    return FileResponse(STATIC_DIR / 'intake-resume.js', media_type='text/javascript', headers={'Cache-Control':'no-cache'})


@app.get("/intake/intake.css", include_in_schema=False)
def intake_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.css", media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/intake/intake.js", include_in_schema=False)
def intake_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get('/intake/intake-renewal.js', include_in_schema=False)
def intake_renewal_script():
    return FileResponse(STATIC_DIR / 'intake-renewal.js', media_type='text/javascript', headers={'Cache-Control':'no-cache'})


@app.get('/favicon.ico', include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(STATIC_DIR / 'favicon.ico', media_type='image/x-icon',
                        headers={'Cache-Control': 'public, max-age=86400'})


@app.get('/intake/renewal-diff.js', include_in_schema=False)
@app.get('/operator/renewal-diff.js', include_in_schema=False)
def renewal_diff_script():
    return FileResponse(STATIC_DIR / 'renewal-diff.js', media_type='text/javascript', headers={'Cache-Control':'no-cache'})


@app.get('/intake/brand-logos/manifest.json', include_in_schema=False)
def intake_brand_logo_manifest():
    return FileResponse(STATIC_DIR / 'brand-logos' / 'manifest.json', media_type='application/json', headers={'Cache-Control':'no-cache'})


@app.get('/intake/brand-logos/{filename}', include_in_schema=False)
def intake_brand_logo(filename: str):
    import re
    if not re.fullmatch(r'[a-f0-9]{20}\.png', filename):
        raise HTTPException(status_code=404, detail='Imagen no disponible.')
    path=STATIC_DIR / 'brand-logos' / filename
    if not path.is_file():raise HTTPException(status_code=404, detail='Imagen no disponible.')
    return FileResponse(path, media_type='image/png', headers={'Cache-Control':'no-cache'})


@app.get("/intake/terminos", include_in_schema=False)
@app.get("/intake/intake-terms.html", include_in_schema=False)
def intake_terms(request: Request) -> FileResponse:
    response = FileResponse(STATIC_DIR / "intake-terms.html", headers={'Cache-Control': 'no-store'})
    response.set_cookie(TERMS_COOKIE, TERMS_VERSION, path='/intake', httponly=True,
                        secure=request.url.scheme == 'https', samesite='lax')
    return response


@app.get("/intake/intake-complete.html", include_in_schema=False)
def intake_complete_file() -> FileResponse:
    return FileResponse(STATIC_DIR / "intake-complete.html")


@app.get("/intake/documento_informativo_previo_hooklight.pdf", include_in_schema=False)
def intake_information_pdf() -> FileResponse:
    return FileResponse(
        STATIC_DIR / "documento_informativo_previo_hooklight.pdf",
        media_type="application/pdf",
        filename="documento_informativo_previo_hooklight.pdf",
        headers={'Cache-Control': 'no-store'},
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


@app.get("/track/local/preview", response_class=HTMLResponse, include_in_schema=False)
def local_awareness_preview(request: Request) -> HTMLResponse:
    # No signature, recipient, campaign lookup or tracking write in visual QA.
    if not is_local_environment() or request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise HTTPException(status_code=404, detail="Vista previa LOCAL no disponible.")
    return HTMLResponse(local_awareness_html(), headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
    })


@app.get("/track/local/{delivery_id}/open.gif", include_in_schema=False)
def local_tracking_open(delivery_id: UUID, sig: str = Query(default="", max_length=128)) -> Response:
    if valid_tracking_signature(delivery_id, "open", sig):
        try:
            record_local_tracking_event(delivery_id, "open")
        except LocalTrackingError:
            pass
    return Response(
        content=LOCAL_PIXEL_GIF,
        media_type="image/gif",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"},
    )


@app.get('/track/local/preflight', include_in_schema=False)
def live_public_preflight(timestamp: int, nonce: str = Query(max_length=32), signature: str = Query(max_length=64)):
    from .live_test import public_preflight
    return public_preflight(timestamp,nonce,signature)


@app.get("/track/local/{delivery_id}/click", response_class=HTMLResponse, include_in_schema=False)
def local_tracking_click(delivery_id: UUID, sig: str = Query(default="", max_length=128)) -> HTMLResponse:
    if not valid_tracking_signature(delivery_id, "click", sig):
        return HTMLResponse(closed_or_invalid_landing_html(), headers={"Cache-Control": "no-store"})
    try:
        result = record_local_tracking_event(delivery_id, "click")
    except LocalTrackingError:
        result = None
    if result is None:
        return HTMLResponse(closed_or_invalid_landing_html(), headers={"Cache-Control": "no-store"})
    return HTMLResponse(
        safe_local_landing_html(str(result["landing_html"]), str(result["campaign_id"]), delivery_id),
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"},
    )


@app.get("/operator/", include_in_schema=False)
def operator_panel() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.html")


@app.get("/operator/operator.css", include_in_schema=False)
def operator_css() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.css", media_type="text/css")


@app.get("/operator/operator-live.js", include_in_schema=False)
def operator_live_javascript():
    return FileResponse(STATIC_DIR / "operator-live.js", media_type="text/javascript")


@app.get("/operator/operator.js", include_in_schema=False)
def operator_javascript() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator.js", media_type="text/javascript")


@app.get("/operator/organization-selector.js", include_in_schema=False)
def organization_selector_script() -> FileResponse:
    return FileResponse(STATIC_DIR / "organization-selector.js", media_type="text/javascript")


@app.get("/operator/operator-navigation.js", include_in_schema=False)
def operator_navigation_script() -> FileResponse:
    return FileResponse(STATIC_DIR / "operator-navigation.js", media_type="text/javascript")


@app.get('/operator/operator-administration.js', include_in_schema=False)
def platform_administration_script():
    return FileResponse(STATIC_DIR / 'operator-administration.js', media_type='text/javascript')

@app.get('/operator/operator-administration.css', include_in_schema=False)
def platform_administration_styles():
    return FileResponse(STATIC_DIR / 'operator-administration.css', media_type='text/css')

@app.get('/operator/operator-products.js', include_in_schema=False)
def operator_products_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-products.js', media_type='text/javascript')


@app.get('/operator/operator-order.js', include_in_schema=False)
def operator_order_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-order.js', media_type='text/javascript')


@app.get('/operator/entitlements.js', include_in_schema=False)
def operator_entitlements_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'entitlements.js', media_type='text/javascript')


@app.get('/operator/operator-order.css', include_in_schema=False)
def operator_order_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-order.css', media_type='text/css')


@app.get('/operator/operator-products.css', include_in_schema=False)
def operator_products_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-products.css', media_type='text/css')


@app.get('/operator/operator-metrics.js', include_in_schema=False)
def operator_metrics_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-metrics.js', media_type='text/javascript')


@app.get('/operator/operator-metrics.css', include_in_schema=False)
def operator_metrics_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-metrics.css', media_type='text/css')


@app.get('/operator/operator-ui.css', include_in_schema=False)
def operator_ui_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-ui.css', media_type='text/css')


@app.get('/operator/link-modal.js', include_in_schema=False)
def link_modal_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'link-modal.js', media_type='text/javascript')


@app.get('/operator/link-modal.css', include_in_schema=False)
def link_modal_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'link-modal.css', media_type='text/css')


@app.get('/operator/organization-detail.js', include_in_schema=False)
def organization_detail_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'organization-detail.js', media_type='text/javascript')


@app.get('/operator/organization-detail.css', include_in_schema=False)
def organization_detail_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'organization-detail.css', media_type='text/css')


@app.get('/operator/campaign-detail.js', include_in_schema=False)
def campaign_detail_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'campaign-detail.js', media_type='text/javascript')


@app.get('/operator/individual-report.js', include_in_schema=False)
def individual_report_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'individual-report.js', media_type='text/javascript')


@app.get('/operator/campaign-detail.css', include_in_schema=False)
def campaign_detail_styles() -> FileResponse:
    return FileResponse(STATIC_DIR / 'campaign-detail.css', media_type='text/css')


@app.get('/operator/vendor/{asset}', include_in_schema=False)
def operator_metrics_vendor(asset: str) -> FileResponse:
    allowed = {'chart.umd.min.js': 'text/javascript', 'leaflet.js': 'text/javascript',
               'leaflet.css': 'text/css'}
    if asset not in allowed:
        raise HTTPException(status_code=404, detail='Archivo no disponible.')
    return FileResponse(STATIC_DIR / 'vendor' / asset, media_type=allowed[asset])


@app.get('/operator/organization-directory.js',include_in_schema=False)
def organization_directory_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'organization-directory.js',media_type='text/javascript')


@app.get('/operator/campaign-directory.js',include_in_schema=False)
def campaign_directory_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'campaign-directory.js',media_type='text/javascript')


@app.get('/operator/operator-workspace.js',include_in_schema=False)
def operator_workspace_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-workspace.js',media_type='text/javascript')


@app.get('/operator/operator-flow.js',include_in_schema=False)
def operator_flow_script() -> FileResponse:
    return FileResponse(STATIC_DIR / 'operator-flow.js',media_type='text/javascript')


@app.get('/operator/local-authorized-tests.js',include_in_schema=False)
def local_authorized_tests_js():
    return FileResponse(STATIC_DIR / 'local-authorized-tests.js',media_type='text/javascript')


@app.get('/operator/operator-notifications.js',include_in_schema=False)
def operator_notifications_js():
    return FileResponse(STATIC_DIR / 'operator-notifications.js',media_type='text/javascript')


@app.get("/operator/manifest-schedule.js", include_in_schema=False)
def operator_manifest_schedule_script() -> FileResponse:
    return FileResponse(STATIC_DIR / "manifest-schedule.js", media_type="text/javascript")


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


@app.post("/intake/participants/parse", include_in_schema=False, dependencies=[Depends(limit_participants_parse)])
async def intake_participants_parse(request: Request) -> dict[str, object]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    allowed_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if content_type != allowed_type:
        return {"accepted": False, "message": "Seleccione un archivo Excel .xlsx válido.", "participants": []}
    participants = parse_participants_workbook(await request.body())
    return {"accepted": True, "count": len(participants), "participants": participants}


@app.post("/intake/submissions", response_model=IntakeSubmissionResponse, dependencies=[Depends(limit_intake_submission)])
def intake_submissions(payload: IntakeSubmissionRequest, x_hooklight_partner_consent: str | None = Header(default=None),
                       x_hooklight_invitation: str | None = Header(default=None),
                       terms_version: str | None = Cookie(default=None, alias=TERMS_COOKIE)) -> IntakeSubmissionResponse:
    payload.institutional_terms_version = acknowledged_version(terms_version)
    return submit_intake(payload,x_hooklight_partner_consent,x_hooklight_invitation)


@app.get('/intake/capabilities',include_in_schema=False)
def intake_capabilities():
    return {'fictional_only':False,'local_authorization_required':is_local_environment(),'manual_review':True}


@app.post("/internal/n8n/intake", response_model=IntakeSubmissionResponse, include_in_schema=False)
def n8n_intake_core(
    envelope: N8nIntakeEnvelope,
    x_hooklight_orchestrated_by: str | None = Header(default=None),
) -> IntakeSubmissionResponse:
    try:
        require_n8n_marker(x_hooklight_orchestrated_by)
    except N8nOrchestrationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    payload_data = envelope.payload.model_dump(mode="json")
    if not valid_intake_envelope(
        timestamp=envelope.timestamp,
        nonce=envelope.nonce,
        payload=payload_data,
        signature=envelope.signature,
    ):
        raise HTTPException(status_code=401, detail="Firma interna de Intake invalida o vencida.")
    if not consume_nonce(envelope.nonce, "intake"):
        raise HTTPException(status_code=409, detail="La solicitud de Intake ya fue procesada.")
    return persist_orchestrated_local_intake(envelope.payload)


@app.post("/webhooks/mailgun", include_in_schema=False)
async def mailgun_events(request: Request) -> dict[str, object]:
    try:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            payload = await request.json()
        else:
            form = await request.form()
            payload = {}
            for key, value in form.items():
                if key in {"event-data", "signature"}:
                    try:
                        payload[key] = json.loads(str(value))
                    except json.JSONDecodeError:
                        payload[key] = value
                else:
                    payload[key] = value
        if not isinstance(payload, dict):
            raise MailgunWebhookError("Payload Mailgun invalido.")
        return process_mailgun_webhook(payload)
    except MailgunWebhookError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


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
    return HTMLResponse(f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><link rel="stylesheet" href="/assets/review-confirmation.css"><script defer src="/assets/review-confirmation.js"></script></head><body><main><h1>{title}</h1><p>Confirmá la acción. Este paso evita que un analizador automático de correos tome la decisión por vos.</p><textarea id="notes" placeholder="Observaciones opcionales"></textarea><button id="confirm">Confirmar</button><p id="status"></p></main></body></html>')


@app.post("/reviews/confirm", response_model=ApprovalConfirmationResponse)
def reviews_confirm(payload: ApprovalConfirmationRequest) -> ApprovalConfirmationResponse:
    return submit_approval(payload)


@app.post("/brands/match", response_model=BrandMatchResponse, dependencies=[Depends(limit_brands_match)])
def brands_match(payload: BrandMatchRequest) -> BrandMatchResponse:
    return match_brand(payload)


@app.post("/brands/enrich", response_model=BrandEnrichmentResponse, dependencies=[Depends(require_operator_manage_access)])
def brands_enrich(payload: BrandEnrichmentRequest) -> BrandEnrichmentResponse:
    return enrich_brand(payload)


@app.get("/intake/catalog")
def intake_catalog():
    from .workbook_sync_repository import public_catalog
    try:
        return public_catalog()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="No se pudo cargar el catálogo. Podés declarar un sistema nuevo.") from exc


@app.get("/v1/operator/workbook-sync")
def operator_workbook_sync(principal: AuthPrincipal = Depends(require_operator_internal_access)):
    from .workbook_sync_repository import sync_status
    return _operator_result(lambda: sync_status(principal))


@app.post("/v1/operator/workbook-sync/{system_id}/resolve")
def operator_workbook_resolve(system_id: UUID, payload: dict, principal: AuthPrincipal = Depends(require_operator_approval_access)):
    from .workbook_sync_repository import resolve_conflict
    return _operator_result(lambda: resolve_conflict(principal, str(system_id), payload))


@app.post("/v1/operator/brand-catalog/preview")
async def operator_brand_catalog_preview(
    request: Request,
    principal: AuthPrincipal = Depends(require_platform_admin_access),
):
    if not is_local_environment():
        raise HTTPException(status_code=403, detail="El catálogo académico solo se carga en LOCAL.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        raise HTTPException(status_code=415, detail="Seleccioná un archivo Excel .xlsx.")
    try:
        content = await request.body()
        brands = parse_brand_catalog(content)
        systems = parse_company_systems(content)
    except SimulationWorkbookError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    selected = sum(normalize_brand_name(system["company_name"]) == normalize_brand_name(principal.organization_name) for system in systems)
    return {"brands": len(brands), "authorized": len(brands), "systems_in_workbook": len(systems), "systems_for_organization": selected, "sample": [brand["canonical_name"] for brand in brands[:5]]}


@app.post("/v1/operator/brand-catalog/import")
async def operator_brand_catalog_import(
    request: Request,
    principal: AuthPrincipal = Depends(require_platform_admin_access),
):
    if not is_local_environment():
        raise HTTPException(status_code=403, detail="El catálogo académico solo se carga en LOCAL.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        raise HTTPException(status_code=415, detail="Seleccioná un archivo Excel .xlsx.")
    try:
        content = await request.body()
        brands = parse_brand_catalog(content)
        systems = parse_company_systems(content)
    except SimulationWorkbookError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _operator_result(lambda: import_brand_catalog(principal, brands, systems))


@app.post("/campaigns/generate", response_model=GeneratedCampaign, dependencies=[Depends(require_operator_manage_access)])
def campaigns_generate(payload: CampaignGenerationRequest) -> GeneratedCampaign:
    return generate_campaign(payload)


@app.post("/campaigns/generate-from-row", response_model=GeneratedCampaignDraftResponse, dependencies=[Depends(require_operator_manage_access)])
def campaigns_generate_from_row(payload: InstitutionalParticipantRow) -> GeneratedCampaignDraftResponse:
    return generate_campaign_from_row(payload)


@app.post("/campaigns/generate-variants-from-row", response_model=GeneratedCampaignVariantSetResponse, dependencies=[Depends(require_operator_manage_access)])
def campaigns_generate_variants_from_row(payload: InstitutionalParticipantRow) -> GeneratedCampaignVariantSetResponse:
    return generate_campaign_variants_from_row(payload, variant_count=4)


@app.post("/internal/local-email-capture", response_model=LocalEmailCaptureResponse, include_in_schema=False)
def local_email_capture(
    payload: LocalEmailCaptureRequest,
    x_hooklight_local_transport_token: str | None = Header(default=None),
) -> LocalEmailCaptureResponse:
    return capture_email_in_mailpit(payload, x_hooklight_local_transport_token)


@app.post("/campaigns/generate-batch", response_model=CampaignBatchGenerationResponse, dependencies=[Depends(require_operator_manage_access)])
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
        pdf = build_campaign_final_report_pdf(report)
    except FinalReportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    filename = f"hooklight-informe-final-{campaign_id}.pdf".replace('"', "")
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _operator_result(callback):
    try:
        return callback()
    except (OperatorRepositoryError, CampaignSchedulePersistenceError, N8nOrchestrationError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def _partner_result(callback):
    try:
        return callback()
    except PartnerRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


from . import partner_portfolio


def require_partner_writer(principal: AuthPrincipal = Depends(require_partner_manage_access)):
    if principal.role == 'platform_admin' or principal.token_kind != 'user':
        raise HTTPException(403, 'Esta cartera se abrió en modo de solo lectura.')
    return principal


def require_partner_team_writer(principal: AuthPrincipal = Depends(require_partner_admin_access)):
    if principal.role == 'platform_admin' or principal.token_kind != 'user':
        raise HTTPException(403, 'Esta cartera se abrió en modo de solo lectura.')
    return principal


from .operator_metrics import query_filters as partner_metric_filters


@app.get('/v1/partner/metrics')
def partner_metrics(portfolio_id: UUID | None = None, filters=Depends(partner_metric_filters),
                    principal: AuthPrincipal = Depends(require_partner_read_access)):
    response = _operator_result(lambda: _partner_result(lambda: partner_portfolio.dashboard(principal, portfolio_id, **filters)))
    return response


from . import company_invitation_drafts, institutional_receipts, partner_settings


@app.get('/v1/operator/company-invitations')
def operator_company_invitations(offset: int = Query(0, ge=0, le=100000),
                                 origin: str = Query('own', pattern='^(own|partners|all)$'),
                                 principal=Depends(require_platform_admin_access)):
    return _partner_result(lambda: company_invitation_drafts.list_drafts(principal, offset, origin))


from .partner_intake import router as partner_intake_router
app.include_router(partner_intake_router)
from .partner_campaigns import router as partner_campaigns_router
app.include_router(partner_campaigns_router)


@app.post('/v1/operator/company-invitations', status_code=201)
def operator_create_company_invitation(payload: company_invitation_drafts.InvitationDraftInput,
                                        principal=Depends(require_platform_admin_access)):
    return _partner_result(lambda: company_invitation_drafts.create_draft(principal, payload))


@app.get('/v1/partner/company-invitations')
def partner_company_invitations(offset: int = Query(0, ge=0, le=100000),
                                principal=Depends(require_partner_writer)):
    return _partner_result(lambda: company_invitation_drafts.list_drafts(principal, offset))


@app.post('/v1/partner/company-invitations', status_code=201)
def partner_create_company_invitation(payload: company_invitation_drafts.InvitationDraftInput,
                                       principal=Depends(require_partner_writer)):
    return _partner_result(lambda: company_invitation_drafts.create_draft(principal, payload))


@app.post('/v1/partner/organizations/{client_id}/consent-link')
def partner_consent_link(client_id: UUID, principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: institutional_receipts.issue_link(principal,client_id))


@app.post('/v1/partner/organizations/{client_id}/renewal-link')
def partner_renewal_link(client_id: UUID, portfolio_id: UUID | None = None,
                         principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: partner_portfolio.partner_renewal_link(principal, str(client_id), portfolio_id))


@app.get('/v1/partner/authorizations/{identity}/receipt.pdf')
def partner_consent_pdf(identity: UUID, portfolio_id: UUID | None = None,
                        principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: institutional_receipts.partner_receipt(principal,identity,portfolio_id))


@app.get('/v1/operator/requests/{identity}/receipt.pdf')
def operator_consent_pdf(identity: UUID, principal: AuthPrincipal = Depends(require_operator_read_access)):
    return _operator_result(lambda: institutional_receipts.operator_receipt(principal,identity))


@app.get('/v1/partner/profile')
def partner_profile(portfolio_id: UUID | None = None, principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_settings.profile(principal,portfolio_id))


@app.put('/v1/partner/profile')
def partner_profile_update(payload: partner_settings.ProfileInput, principal: AuthPrincipal = Depends(require_partner_team_writer)):
    return _partner_result(lambda: partner_settings.update_profile(principal,payload))


@app.put('/v1/partner/organizations/{client_id}/campaign-note')
def partner_campaign_note(client_id: UUID, payload: partner_settings.CampaignNote,
                          principal: AuthPrincipal = Depends(require_partner_writer)):
    command = payload.model_copy(update={'campaign_id': internal_campaign_id(payload.campaign_id)})
    return _partner_result(lambda: partner_settings.campaign_note(principal,client_id,command))


@app.put('/v1/partner/organizations/{client_id}/settings')
def partner_settings_update(client_id: UUID, payload: partner_settings.ClientSettings,
                            principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: partner_settings.client_settings(principal,client_id,payload))


@app.post('/v1/partner/organizations/{client_id}/plan-requests')
def partner_plan_request(client_id: UUID, payload: partner_settings.PlanRequest,
                         principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: partner_settings.request_plan(principal,client_id,payload))


@app.get('/v1/partner/portfolios')
def partner_portfolios(principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_portfolio.portfolios(principal))


@app.get('/v1/partner/activity')
def partner_activity(portfolio_id: UUID | None = None, principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_portfolio.activity(principal, portfolio_id))


@app.get('/v1/partner/organizations/{client_id}')
def partner_client(client_id: UUID, portfolio_id: UUID | None = None, principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_portfolio.detail(principal, client_id, portfolio_id))


@app.get('/v1/partner/organizations/{client_id}/report')
def partner_campaign_report(client_id: UUID, campaign_id: str = Query(min_length=1, max_length=240),
                            portfolio_id: UUID | None = None, brand: Literal['hooklight', 'partner'] = 'hooklight',
                            principal: AuthPrincipal = Depends(require_partner_read_access)):
    report = _partner_result(lambda: partner_portfolio.aggregate_report(principal, client_id, campaign_id, portfolio_id, brand=brand))
    return Response(report, media_type='application/pdf',
                    headers={'Content-Disposition': 'attachment; filename=hooklight-informe.pdf'})


@app.get('/v1/partner/organizations/{client_id}/campaign-detail')
def partner_campaign_detail(client_id: UUID, campaign_id: str = Query(min_length=1, max_length=240),
                            portfolio_id: UUID | None = None,
                            principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_portfolio.campaign_detail(principal, client_id, campaign_id, portfolio_id))


@app.patch('/v1/partner/organizations/{client_id}/data')
def partner_client_update(client_id: UUID, payload: partner_portfolio.PartnerClientData,
                          principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: partner_portfolio.update_client_data(principal, client_id, payload))


@app.post('/v1/partner/organizations/{client_id}/requests', status_code=201)
def partner_campaign_request(client_id: UUID, payload: partner_portfolio.PartnerCampaignRequest,
                             principal: AuthPrincipal = Depends(require_partner_writer)):
    return _partner_result(lambda: partner_portfolio.submit_request(principal, client_id, payload))


@app.get("/v1/partner/overview")
def partner_overview(portfolio_id: UUID | None = None, principal: AuthPrincipal = Depends(require_partner_read_access)):
    return _partner_result(lambda: partner_portfolio.overview(principal, portfolio_id))


@app.post("/v1/partner/organizations", status_code=201)
def partner_create_organization(
    payload: PartnerClientCreateRequest,
    principal: AuthPrincipal = Depends(require_partner_writer),
):
    return _partner_result(lambda: create_partner_client(principal, payload))


@app.post("/v1/partner/organizations/{client_id}/link")
def partner_link_organization(client_id: UUID, payload: PartnerOrganizationLinkRequest,
    principal: AuthPrincipal = Depends(require_platform_admin_access)):
    return _partner_result(lambda: link_partner_organization(principal, str(client_id), str(payload.organization_id)))


@app.patch("/v1/partner/organizations/{client_id}/onboarding")
def partner_update_onboarding(
    client_id: UUID,
    payload: PartnerOnboardingUpdateRequest,
    principal: AuthPrincipal = Depends(require_partner_writer),
):
    return _partner_result(lambda: update_partner_onboarding(principal, str(client_id), payload))


@app.put("/v1/partner/organizations/{client_id}/products")
def partner_update_product(
    client_id: UUID,
    payload: PartnerProductUpdateRequest,
    principal: AuthPrincipal = Depends(require_partner_writer),
):
    raise HTTPException(403,'Los cambios de plan se solicitan a Hooklight desde Productos.')


@app.put("/v1/partner/team")
def partner_update_team(
    payload: PartnerTeamMemberRequest,
    principal: AuthPrincipal = Depends(require_partner_team_writer),
):
    return _partner_result(lambda: upsert_partner_team_member(principal, payload))


limit_campaign_creation = rate_limit(namespace="campaign-create", limit=20, window_seconds=60)
limit_resource_name = rate_limit(namespace='resource-name',limit=20,window_seconds=60)


@app.post('/v1/operator/organizations',status_code=201,dependencies=[Depends(limit_campaign_creation)])
def manual_organization_create(payload: OrganizationCreateInput,
                               principal: AuthPrincipal = Depends(require_operator_read_access)):
    return _operator_result(lambda: create_manual_organization(principal,payload))


@app.patch('/v1/operator/organizations/{organization_id}',dependencies=[Depends(limit_resource_name)])
def organization_rename(organization_id: UUID,payload: ResourceRenameInput,
                        principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: rename_resource(principal,'organization',organization_id,payload))


@app.patch('/v1/operator/campaigns/{campaign_id}',dependencies=[Depends(limit_resource_name)])
def campaign_rename(campaign_id: str,payload: ResourceRenameInput,
                    principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: rename_resource(principal,'campaign',campaign_id,payload))
limit_email_identity = rate_limit(namespace="email-identity", limit=20, window_seconds=60)
limit_email_revision = rate_limit(namespace="email-revision", limit=20, window_seconds=60)
limit_email_recipients = rate_limit(namespace="email-recipients", limit=20, window_seconds=60)
limit_revision_review = rate_limit(namespace="revision-review", limit=20, window_seconds=60)

limit_execution_selection = rate_limit(namespace="execution-selection", limit=20, window_seconds=60)


@app.get('/v1/operator/campaigns/{campaign_id}/execution-selection')
def operator_execution_selection(campaign_id: str, version: int | None = Query(None, ge=2),
                                 principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_execution_selection(principal, campaign_id, version=version))


@app.post('/v1/operator/campaigns/{campaign_id}/execution-selection/preview', dependencies=[Depends(limit_execution_selection)])
def operator_execution_selection_preview(campaign_id: str, payload: SelectionPreviewInput,
                                         principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: preview_execution_selection(principal, campaign_id, payload))


@app.post('/v1/operator/campaigns/{campaign_id}/execution-selection/select', dependencies=[Depends(limit_execution_selection)])
def operator_select_execution(campaign_id: str, payload: SelectionConfirmInput,
                              principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: confirm_execution_selection(principal, campaign_id, payload))


@app.post('/v1/operator/campaigns/{campaign_id}/execution-selection/deselect', dependencies=[Depends(limit_execution_selection)])
def operator_deselect_execution(campaign_id: str, payload: SelectionDeselectInput,
                                principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: confirm_execution_selection(principal, campaign_id, payload, deselect=True))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/reviews')
def operator_revision_reviews(campaign_id: str, email_id: UUID, limit: int = Query(50,ge=1,le=100),
                              offset: int = Query(0,ge=0), principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: list_revision_reviews(principal,campaign_id,email_id,limit=limit,offset=offset))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/effective-content')
def operator_effective_content(campaign_id: str, email_id: UUID,
                               principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_effective_content(principal,campaign_id,email_id))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/{revision_id}/preview')
def operator_revision_preview(campaign_id: str, email_id: UUID, revision_id: UUID,
                              principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: preview_revision_review(principal,campaign_id,email_id,revision_id))


@app.post('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/{revision_id}/review',
          dependencies=[Depends(limit_revision_review)])
def operator_review_revision(campaign_id: str, email_id: UUID, revision_id: UUID, payload: RevisionReviewInput,
                             principal: AuthPrincipal = Depends(require_operator_approval_access)):
    return _operator_result(lambda: review_revision(principal,campaign_id,email_id,revision_id,payload))


@app.get('/operator/revision-review.js',include_in_schema=False)
def operator_revision_review_script():
    return FileResponse(STATIC_DIR / 'revision-review.js',media_type='text/javascript')


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/recipients')
def operator_email_recipients(campaign_id: str, email_id: UUID, version: int | None = Query(None, ge=1),
                              principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_email_recipients(principal,campaign_id,email_id,version=version))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/recipients/preview')
def operator_email_recipient_preview(campaign_id: str, email_id: UUID,
                                    principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: preview_email_recipients(principal,campaign_id,email_id))


@app.put('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/recipients',
         dependencies=[Depends(limit_email_recipients)])
def operator_replace_email_recipients(campaign_id: str, email_id: UUID, payload: RecipientSelectionInput,
                                     principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: replace_email_recipients(principal,campaign_id,email_id,payload))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions')
def operator_revisions(campaign_id: str, email_id: UUID, limit: int = Query(50, ge=1, le=100),
                       offset: int = Query(0, ge=0), principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: list_email_revisions(principal,campaign_id,email_id,limit=limit,offset=offset))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/{revision_id}')
def operator_revision(campaign_id: str, email_id: UUID, revision_id: UUID,
                      principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_email_revision(principal,campaign_id,email_id,revision_id))


@app.post('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/generate',status_code=201,
          dependencies=[Depends(limit_email_revision)])
def operator_generate_revision(campaign_id: str, email_id: UUID, payload: RevisionGenerateInput,
                               principal: AuthPrincipal = Depends(require_operator_manage_access),
                               authorization: str | None = Header(default=None)):
    from .runtime_config import production_campaigns_enabled
    if production_campaigns_enabled():
        if not authorization:
            raise HTTPException(401, 'Autorización ausente.')
        return _operator_result(lambda: orchestrate_generation(campaign_id, authorization,
            email_id=str(email_id), revision_request=payload.model_dump(mode='json')))
    return _operator_result(lambda: append_email_revision(principal,campaign_id,email_id,payload))


from .research_service import ResearchInput, research_email, load_research
from .research_reviews import ReferenceReviewInput,review_reference


from .admin_brand_catalog import BrandInput, SubmissionReview, load_catalog, add_brand, decide_submission, recheck_source

@app.get('/v1/operator/admin/brands')
def admin_catalog(principal: AuthPrincipal=Depends(require_authenticated_user)):
    return _operator_result(lambda:load_catalog(principal))

@app.post('/v1/operator/admin/brands',status_code=201)
def admin_catalog_add(payload: BrandInput,principal: AuthPrincipal=Depends(require_authenticated_user)):
    return _operator_result(lambda:add_brand(principal,payload))

@app.post('/v1/operator/admin/brand-submissions/{submission_id}/review')
def admin_submission_review(submission_id: UUID,payload: SubmissionReview,principal: AuthPrincipal=Depends(require_authenticated_user)):
    return _operator_result(lambda:decide_submission(principal,submission_id,payload))

@app.post('/v1/operator/admin/brand-submissions/{submission_id}/sources/{source_index}/recheck')
def admin_source_recheck(submission_id: UUID,source_index:int,principal: AuthPrincipal=Depends(require_authenticated_user)):
    return _operator_result(lambda:recheck_source(principal,submission_id,source_index))

@app.get('/operator/operator-brand-catalog.js',include_in_schema=False)
def admin_catalog_js():
    return FileResponse(STATIC_DIR/'operator-brand-catalog.js',media_type='application/javascript')

@app.get('/operator/operator-brand-catalog.css',include_in_schema=False)
def admin_catalog_css():
    return FileResponse(STATIC_DIR/'operator-brand-catalog.css',media_type='text/css')

@app.get('/v1/operator/research/coverage')
def operator_research_coverage(principal: AuthPrincipal=Depends(require_operator_internal_access)):
    from .research_service import load_catalog_coverage
    return _operator_result(lambda:load_catalog_coverage(principal))


@app.post('/v1/operator/research/references/{reference_id}/review')
def operator_review_phishing_reference(reference_id: UUID,payload: ReferenceReviewInput,
    principal: AuthPrincipal=Depends(require_operator_internal_access)):
    return _operator_result(lambda:review_reference(principal,reference_id,payload))


@app.get('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/research')
def operator_email_research(campaign_id: str,email_id: UUID,
                           principal: AuthPrincipal=Depends(require_operator_internal_access)):
    return _operator_result(lambda:load_research(principal,campaign_id,email_id))


@app.post('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/research',dependencies=[Depends(limit_email_revision)])
def operator_research_email(campaign_id: str,email_id: UUID,payload: ResearchInput,
                           principal: AuthPrincipal=Depends(require_operator_manage_access)):
    return _operator_result(lambda:research_email(principal,campaign_id,email_id,payload))


@app.post('/v1/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/edit',status_code=201,
          dependencies=[Depends(limit_email_revision)])
def operator_edit_revision(campaign_id: str, email_id: UUID, payload: RevisionEditInput,
                           principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: append_email_revision(principal,campaign_id,email_id,payload,edit=True))


@app.post('/internal/n8n/operator/campaigns/{campaign_id}/emails/{email_id}/revisions/generate',include_in_schema=False)
def n8n_generate_revision(campaign_id: str, email_id: UUID, payload: RevisionGenerateInput,
                         authorization: str | None = Header(default=None),
                         x_hooklight_orchestration: str | None = Header(default=None),
                         x_hooklight_orchestrated_by: str | None = Header(default=None),
                         principal: AuthPrincipal = Depends(require_operator_manage_access)):
    require_orchestration(x_hooklight_orchestration,'hooklight-local-generate',campaign_id,authorization or '')
    try:
        require_n8n_marker(x_hooklight_orchestrated_by)
    except N8nOrchestrationError as exc:
        raise HTTPException(status_code=403,detail=str(exc)) from exc
    if payload.recipient_set_id is None:
        raise HTTPException(status_code=422,detail='n8n requiere el conjunto autorizado, su versión y hash.')
    return _operator_result(lambda: {**append_email_revision(principal,campaign_id,email_id,payload),'orchestrated_by':'n8n'})


@app.get("/v1/operator/campaigns/{campaign_id}/emails")
def operator_campaign_emails(campaign_id: str, limit: int = Query(50, ge=1, le=100),
                             offset: int = Query(0, ge=0),
                             principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: list_campaign_emails(principal, campaign_id, limit=limit, offset=offset))


@app.post("/v1/operator/campaigns/{campaign_id}/emails", status_code=201,
          dependencies=[Depends(limit_email_identity)])
def operator_create_email(campaign_id: str, payload: EmailCreateInput,
                          principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: create_campaign_email(principal, campaign_id, payload))


@app.get("/v1/operator/campaigns/{campaign_id}/emails/{email_id}")
def operator_email(campaign_id: str, email_id: UUID,
                   principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_campaign_email(principal, campaign_id, email_id))


@app.patch("/v1/operator/campaigns/{campaign_id}/emails/{email_id}",
           dependencies=[Depends(limit_email_identity)])
def operator_rename_email(campaign_id: str, email_id: UUID, payload: EmailRenameInput,
                          principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: rename_campaign_email(principal, campaign_id, email_id, payload))


@app.get("/v1/operator/campaigns/{campaign_id}/email-legacy-attribution")
def operator_email_legacy_attribution(campaign_id: str,
                                      principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_legacy_email_attributions(principal, campaign_id))


@app.get("/v1/operator/organizations/{organization_id}/campaigns")
def contextual_campaigns(organization_id: UUID, limit: int = Query(50, ge=1, le=100),
                         offset: int = Query(0, ge=0), principal: AuthPrincipal = Depends(require_operator_read_access)):
    return _operator_result(lambda: list_context_campaigns(principal, organization_id, limit=limit, offset=offset))


@app.get("/v1/operator/organizations/{organization_id}/campaign-options")
def contextual_campaign_options(organization_id: UUID, principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: campaign_creation_options(principal, organization_id))


@app.post("/v1/operator/organizations/{organization_id}/campaigns", status_code=201,
          dependencies=[Depends(limit_campaign_creation)])
def contextual_campaign_create(organization_id: UUID, payload: CampaignCreateInput,
                               principal: AuthPrincipal = Depends(require_operator_manage_access)):
    return _operator_result(lambda: create_context_campaign(principal, organization_id, payload))


@app.get("/operator/campaign-create.js", include_in_schema=False)
def campaign_create_javascript():
    return FileResponse(STATIC_DIR / "campaign-create.js", media_type="text/javascript")


@app.get("/v1/operator/overview")
def operator_overview(principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_operator_overview(principal))


@app.get("/v1/operator/intakes")
def operator_intakes(principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: {"items": list_intake_submissions(principal)})


@app.get("/v1/operator/intakes/{submission_id}")
def operator_intake_detail(
    submission_id: UUID,
    principal: AuthPrincipal = Depends(require_operator_internal_access),
):
    return _operator_result(lambda: load_intake_submission(principal, str(submission_id)))


@app.get("/v1/operator/intakes/{submission_id}/recipients")
def operator_intake_recipients(
    submission_id: UUID,
    include_individual_detail: bool = Query(default=False),
    reason: str | None = Query(default=None, max_length=2000),
    principal: AuthPrincipal = Depends(require_operator_internal_access),
):
    if include_individual_detail and principal.role not in {"platform_admin", "campaign_manager", "approver"}:
        raise HTTPException(status_code=403, detail="Tu rol no permite ver el detalle individual.")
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
    def review_and_prepare():
        result=review_intake(principal,str(submission_id),payload)
        if payload.action=='approved':
            from .campaign_automation import after_approval
            result=after_approval(principal,result,submission_id)
        return result
    return _operator_result(review_and_prepare)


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
    authorization: str | None = Header(default=None),
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    if not authorization:
        raise HTTPException(status_code=401, detail="Autorizacion ausente.")
    return _operator_result(lambda: orchestrate_generation(campaign_id, authorization))


@app.post("/internal/n8n/operator/campaigns/{campaign_id}/drafts/generate", include_in_schema=False)
def n8n_operator_generate_drafts(
    campaign_id: str,
    authorization: str | None = Header(default=None),
    x_hooklight_orchestration: str | None = Header(default=None),
    x_hooklight_orchestrated_by: str | None = Header(default=None),
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    from .runtime_config import production_campaigns_enabled
    if production_campaigns_enabled():
        raise HTTPException(404, 'La generación de producción requiere el correo y conjunto versionados.')
    require_orchestration(x_hooklight_orchestration, "hooklight-local-generate", campaign_id, authorization or "")
    try:
        require_n8n_marker(x_hooklight_orchestrated_by)
    except N8nOrchestrationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    def generate():
        result = dict(generate_operator_campaign_drafts(principal, campaign_id))
        result["orchestrated_by"] = "n8n"
        return result

    return _operator_result(generate)


@app.get("/v1/operator/campaigns/{campaign_id}/drafts")
def operator_campaign_drafts(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_internal_access),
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


@app.get('/v1/operator/campaigns/{campaign_id}/schedule')
def operator_manifest_schedule(campaign_id: str, version: int | None = Query(None, ge=2),
    principal: AuthPrincipal = Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_manifest_schedule(principal, campaign_id, version=version))


@app.post("/v1/operator/campaigns/{campaign_id}/schedule/preview", dependencies=[Depends(limit_execution_selection)])
def operator_schedule_preview(
    campaign_id: str,
    payload: ManifestScheduleInput | OperatorScheduleRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    if isinstance(payload, ManifestScheduleInput):
        return _operator_result(lambda: preview_manifest_schedule(principal, campaign_id, payload))
    return _operator_result(lambda: preview_operator_schedule(principal, campaign_id, payload))


@app.post("/v1/operator/campaigns/{campaign_id}/schedule/confirm", dependencies=[Depends(limit_execution_selection)])
def operator_schedule_confirm(
    campaign_id: str,
    payload: ManifestScheduleConfirmInput | OperatorScheduleRequest,
    principal: AuthPrincipal = Depends(require_operator_manage_access),
):
    if isinstance(payload, ManifestScheduleConfirmInput):
        return _operator_result(lambda: confirm_manifest_schedule(principal, campaign_id, payload))
    return _operator_result(lambda: commit_operator_schedule(principal, campaign_id, payload))


@app.post("/v1/operator/campaigns/{campaign_id}/activate")
def operator_activate_campaign(
    campaign_id: str,
    payload: ExecutionActivationInput | LegacyActivationInput,
    authorization: str | None = Header(default=None),
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    if not authorization:
        raise HTTPException(status_code=401, detail="Autorizacion ausente.")

    if isinstance(payload, ExecutionActivationInput):
        return _operator_result(lambda: activate_manifest_execution(principal,campaign_id,payload))

    def activate_and_capture():
        result = dict(activate_campaign(principal, campaign_id, payload.notes))
        delivery = orchestrate_delivery(campaign_id, authorization)
        result["local_delivery"] = delivery.get("delivery", "idle")
        result["transport"] = delivery.get("transport")
        result["orchestrated_by"] = "n8n"
        return result

    return _operator_result(activate_and_capture)


@app.post('/v1/operator/campaigns/{campaign_id}/execution/preview', dependencies=[Depends(limit_execution_selection)])
def operator_execution_preview(campaign_id: str,principal: AuthPrincipal=Depends(require_operator_approval_access)):
    return _operator_result(lambda: preview_execution_activation(principal,campaign_id))


@app.get('/v1/operator/campaigns/{campaign_id}/execution')
def operator_execution_state(campaign_id: str,principal: AuthPrincipal=Depends(require_operator_internal_access)):
    return _operator_result(lambda: load_manifest_execution(principal,campaign_id))


@app.post('/internal/n8n/manifest-execute',include_in_schema=False,dependencies=[Depends(limit_execution_selection)])
def n8n_manifest_execute(payload: ExecutionDispatchInput,x_hooklight_orchestration: str|None=Header(default=None),
    x_hooklight_orchestrated_by: str|None=Header(default=None)):
    from .orchestration_security import require_execution_capability
    require_execution_capability(x_hooklight_orchestration,payload)
    if x_hooklight_orchestrated_by!='hooklight-local-orchestrator-v1':
        raise HTTPException(status_code=403,detail='Se requiere el contrato interno n8n.')
    return _operator_result(lambda: dispatch_manifest_execution(technical_principal(payload.organization_id),payload))


@app.post("/v1/operator/campaigns/{campaign_id}/live-test/authorize")
def operator_authorize_live_test(
    campaign_id: str,
    payload: LiveTestAuthorizationRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: authorize_live_test(principal, campaign_id, payload))


@app.post("/internal/n8n/operator/campaigns/{campaign_id}/deliver", include_in_schema=False)
def n8n_operator_deliver(
    campaign_id: str,
    authorization: str | None = Header(default=None),
    x_hooklight_orchestration: str | None = Header(default=None),
    x_hooklight_orchestrated_by: str | None = Header(default=None),
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    require_orchestration(x_hooklight_orchestration, "hooklight-local-deliver", campaign_id, authorization or "")
    try:
        require_n8n_marker(x_hooklight_orchestrated_by)
    except N8nOrchestrationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    def deliver():
        result = process_next_orchestrated_delivery(campaign_id, principal.organization_id)
        if result.get('delivery') == 'prepared':
            result['completion_capability'] = issue_orchestration('mailgun-complete', str(result['delivery_id']), authorization or '')
        return {**result, "orchestrated_by": "n8n"}

    return _operator_result(deliver)


@app.post("/internal/n8n/local-safe/status", include_in_schema=False)
def n8n_safe_status(x_hooklight_orchestration: str | None = Header(default=None),
                    x_hooklight_workflow_revision: str | None = Header(default=None)):
    require_orchestration(x_hooklight_orchestration, "hooklight-local-status", "")
    from .local_services import WORKFLOW_REVISION
    if x_hooklight_workflow_revision != WORKFLOW_REVISION:
        raise HTTPException(status_code=409, detail="Workflow LOCAL desactualizado.")
    return {"status": "ready", "revision": WORKFLOW_REVISION}


@app.post("/internal/n8n/local-safe/tick", include_in_schema=False)
def n8n_safe_tick(x_hooklight_orchestration: str | None = Header(default=None)):
    require_orchestration(x_hooklight_orchestration, "hooklight-local-tick", "")
    if not local_delivery_worker_enabled():
        raise HTTPException(status_code=409, detail="La agenda segura esta deshabilitada.")
    return {"delivery": process_one_due_local_delivery(), "transport": "mailpit", "orchestrated_by": "n8n"}


@app.post("/internal/n8n/operator/deliveries/{delivery_id}/mailgun-complete", include_in_schema=False)
def n8n_operator_complete_mailgun_delivery(
    delivery_id: UUID,
    payload: N8nMailgunCompletionRequest,
    authorization: str | None = Header(default=None),
    x_hooklight_orchestration: str | None = Header(default=None),
    x_hooklight_orchestrated_by: str | None = Header(default=None),
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    require_orchestration(x_hooklight_orchestration, 'mailgun-complete', str(delivery_id), authorization or '')
    try:
        require_n8n_marker(x_hooklight_orchestrated_by)
    except N8nOrchestrationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    return _operator_result(
        lambda: finalize_orchestrated_mailgun_delivery(
            delivery_id,
            organization_id=principal.organization_id,
            accepted=payload.accepted,
            provider_message_id=payload.provider_message_id,
            failure_reason=payload.failure_reason,
        )
    )


@app.post("/v1/operator/campaigns/{campaign_id}/deactivate")
def operator_deactivate_campaign(
    campaign_id: str,
    payload: OperatorCampaignDeactivationRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: deactivate_campaign(principal, campaign_id, payload.reason))


@app.post("/v1/operator/campaigns/{campaign_id}/close-results")
def operator_close_campaign_results(
    campaign_id: str,
    payload: OperatorCampaignCloseRequest,
    principal: AuthPrincipal = Depends(require_operator_approval_access),
):
    return _operator_result(lambda: close_campaign_results(principal, campaign_id, payload.reason))


@app.get("/v1/operator/campaigns/{campaign_id}/monitoring")
def operator_campaign_monitoring(
    campaign_id: str,
    principal: AuthPrincipal = Depends(require_operator_read_access),
    email_id: UUID | None = None,
    revision_id: UUID | None = None,
):
    filters = {"email_id": email_id, "revision_id": revision_id} if email_id or revision_id else {}
    return _operator_result(lambda: load_campaign_monitoring(principal, campaign_id, **filters))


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
    principal: AuthPrincipal = Depends(require_operator_internal_access),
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
        if status.permission_enabled and not status.campaign_active:
            require_guard_quota(status.quota)
        if not status.available:
            raise GuardRepositoryError(status.blocked_reason or "Guard no está disponible.", status_code=409 if status.campaign_active else 403)
        analysis = analyze_email_risk(payload)
        save_guard_analysis(principal, payload, analysis)
        return analysis
    except GuardRepositoryError as exc:
        headers = {'Retry-After': str(exc.retry_after)} if exc.retry_after is not None else None
        raise HTTPException(status_code=exc.status_code, detail=str(exc), headers=headers) from exc


@app.get("/v1/verify/quota", response_model=VerifyQuotaResponse)
def public_verify_quota(
    request: Request,
    authorization: str | None = Header(default=None),
    visitor_id: UUID | None = Header(default=None,alias="X-Hooklight-Verify-Visitor"),
) -> VerifyQuotaResponse:
    from .entitlements import subscription_verify_quota
    from .rate_limit import client_identifier
    return subscription_verify_quota(authorization,visitor_id,anonymous_ip=client_identifier(request))


@app.post("/v1/operator/verify/plan", response_model=VerifyPlanChangeResponse)
def operator_verify_plan(
    payload: VerifyPlanChangeRequest,
    principal: AuthPrincipal = Depends(require_platform_admin_access),
) -> VerifyPlanChangeResponse:
    try:
        raise HTTPException(409,"Plus se administra desde el suscriptor autenticado en Planes y productos.")
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post(
    "/v1/verify/consultations",
    response_model=VerifyConsultationResponse,
)
def public_verify_consultation(
    request: Request,
    payload: VerifyConsultationRequest,
    authorization: str | None = Header(default=None),
    visitor_id: UUID | None = Header(default=None,alias="X-Hooklight-Verify-Visitor"),
) -> VerifyConsultationResponse:
    try:
        from .entitlements import subscription_verify_consultation
        from .rate_limit import client_identifier
        return subscription_verify_consultation(authorization,visitor_id,payload,anonymous_ip=client_identifier(request))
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


# Pending requests have no invented tenant. B12 authority is rechecked in DB.
from .institutional_requests import (list_requests,request_detail,review_request,resolve_request,
    RequestDecisionInput,RequestResolutionInput)
from .campaign_execution import ExecutionRunInput,run_authorized_mailpit_execution


@app.get('/v1/operator/requests')
def operator_request_inbox(limit: int=Query(30,ge=1,le=100),offset: int=Query(0,ge=0),
        include_resolved: bool=False,state: str|None=None,principal: AuthPrincipal=Depends(require_operator_read_access)):
    return _operator_result(lambda:list_requests(principal,limit=limit,offset=offset,include_resolved=include_resolved,state=state))


@app.get('/v1/operator/requests/{identity}')
def operator_request_detail(identity: UUID,principal: AuthPrincipal=Depends(require_operator_read_access)):
    return _operator_result(lambda:request_detail(principal,identity))


@app.post('/v1/operator/requests/{identity}/review',dependencies=[Depends(limit_execution_selection)])
def operator_request_decision(identity: UUID,payload: RequestDecisionInput,principal: AuthPrincipal=Depends(require_operator_read_access)):
    def review_and_prepare():
        result=review_request(principal,identity,payload)
        if payload.action=='approved' and result.get('organization_id'):
            from .campaign_automation import after_approval
            result=after_approval(principal,result,identity)
        return result
    return _operator_result(review_and_prepare)


@app.post('/v1/operator/requests/{identity}/resolve',dependencies=[Depends(limit_execution_selection)])
def operator_request_resolution(identity: UUID,payload: RequestResolutionInput,principal: AuthPrincipal=Depends(require_operator_read_access)):
    def resolve_and_prepare():
        from .campaign_automation import after_approval
        return after_approval(principal,resolve_request(principal,identity,payload),identity)
    return _operator_result(resolve_and_prepare)


@app.post('/v1/operator/campaigns/{campaign_id}/execution/run-mailpit',dependencies=[Depends(limit_execution_selection)])
def operator_run_mailpit(campaign_id: str,payload: ExecutionRunInput,principal: AuthPrincipal=Depends(require_operator_approval_access)):
    return _operator_result(lambda:run_authorized_mailpit_execution(principal,campaign_id,payload))


from .local_test_execution import (LiveExecutionRunInput,LiveExecutionCompletionInput,
    run_authorized_live_execution,prepare_live_manifest_payload,complete_live_manifest)
from .orchestration_security import require_orchestration,execution_resource


@app.post('/v1/operator/campaigns/{campaign_id}/execution/run-live',dependencies=[Depends(limit_execution_selection)])
def operator_run_live(campaign_id: str,payload: LiveExecutionRunInput,principal: AuthPrincipal=Depends(require_operator_approval_access)):
    return _operator_result(lambda:run_authorized_live_execution(principal,campaign_id,payload))


@app.post('/internal/n8n/manifest-live/prepare',include_in_schema=False)
def n8n_manifest_live_prepare(payload: ExecutionDispatchInput,x_hooklight_orchestration: str|None=Header(default=None),
        x_hooklight_orchestrated_by: str|None=Header(default=None),x_hooklight_mailgun_credential_id: str|None=Header(default=None)):
    require_n8n_marker(x_hooklight_orchestrated_by)
    require_orchestration(x_hooklight_orchestration,'hooklight-manifest-live',execution_resource(payload))
    if x_hooklight_mailgun_credential_id!=os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID'):
        raise HTTPException(409,'La credencial del adaptador no coincide con el perfil aprobado. No se liberó el correo.')
    return _operator_result(lambda:prepare_live_manifest_payload(technical_principal(payload.organization_id),payload))


@app.post('/internal/n8n/manifest-live/complete',include_in_schema=False)
def n8n_manifest_live_complete(payload: LiveExecutionCompletionInput,x_hooklight_orchestration: str|None=Header(default=None),
        x_hooklight_orchestrated_by: str|None=Header(default=None)):
    require_n8n_marker(x_hooklight_orchestrated_by)
    reference=ExecutionDispatchInput(**payload.model_dump(exclude={'outcome','provider_message_id'}))
    require_orchestration(x_hooklight_orchestration,'hooklight-manifest-live-complete',execution_resource(reference))
    return _operator_result(lambda:complete_live_manifest(technical_principal(payload.organization_id),payload))


from .campaign_controls import router as campaign_controls_router
app.include_router(campaign_controls_router)

# Administration data browser: explicit routes, no wildcard static serving.
from .system_data import router as system_data_router
app.include_router(system_data_router)

@app.get('/operator/operator-system-data.js', include_in_schema=False)
def system_data_script():
    return FileResponse(STATIC_DIR / 'operator-system-data.js', media_type='text/javascript')

@app.get('/operator/operator-system-data.css', include_in_schema=False)
def system_data_styles():
    return FileResponse(STATIC_DIR / 'operator-system-data.css', media_type='text/css')

@app.get('/operator/operator-configuration.js',include_in_schema=False)
def configuration_js():
    return FileResponse(STATIC_DIR/'operator-configuration.js',media_type='application/javascript')

@app.get('/operator/operator-configuration.css',include_in_schema=False)
def configuration_css():
    return FileResponse(STATIC_DIR/'operator-configuration.css',media_type='text/css')


# P3: explicit search assets and authorized server projections.
from .global_search import router as global_search_router
app.include_router(global_search_router)

@app.get('/operator/global-search.js', include_in_schema=False)
def global_search_script():
    return FileResponse(STATIC_DIR / 'global-search.js', media_type='text/javascript')

@app.get('/operator/global-search.css', include_in_schema=False)
def global_search_styles():
    return FileResponse(STATIC_DIR / 'global-search.css', media_type='text/css')


from .security_headers import SecurityHeadersMiddleware
from .demo_presentation import campaign_identity_boundary, internal_campaign_id

app.middleware('http')(campaign_identity_boundary)
app.add_middleware(SecurityHeadersMiddleware)

@app.exception_handler(Exception)
async def secure_unhandled_error(request: Request, exc: Exception):
    from fastapi.responses import JSONResponse
    from .security_headers import headers
    values=headers(STATIC_DIR,https=request.url.scheme=='https')
    if request.url.path.startswith(('/intake/','/reviews/','/partner/activar','/partner/inscripcion','/operator/recupero','/partner/recupero')):
        values.update({'Referrer-Policy':'no-referrer','Cache-Control':'no-store'})
    return JSONResponse({'detail':'Error interno del servidor.'},status_code=500,headers=values)

@app.get('/assets/{security_asset}', include_in_schema=False)
def security_ui_asset(security_asset: str):
    allowed={'inert-preview.js':'text/javascript','ui-style-values.js':'text/javascript','review-confirmation.js':'text/javascript','review-confirmation.css':'text/css'}
    if security_asset not in allowed:
        raise HTTPException(404,'Archivo no disponible.')
    return FileResponse(STATIC_DIR/security_asset,media_type=allowed[security_asset])
