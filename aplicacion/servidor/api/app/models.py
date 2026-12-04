import re
import unicodedata
from datetime import date, datetime, timedelta
from uuid import UUID
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PrivateAttr, SecretStr, model_validator, field_validator, model_serializer
from .demographics import AgeBand
from .cuit import OrganizationCUIT
from .organization_sites import IntakeSiteInput


def _normalized_catalog_name(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value.strip().lower())
    compact = re.sub(r"[^a-z0-9]", "", "".join(char for char in normalized if unicodedata.category(char) != "Mn"))
    aliases = {"afip": "arca", "agenciaderecaudacionycontroladuanero": "arca", "office365": "microsoft365", "microsoftoffice": "microsoft365"}
    return aliases.get(compact, compact)


def _email_uses_organization_domain(email: str, domains: list[str]) -> bool:
    email_domain = email.strip().lower().rsplit("@", 1)[-1]
    return any(email_domain == domain or email_domain.endswith(f".{domain}") for domain in domains)


class OrganizationContext(BaseModel):
    company_name: str = Field(..., min_length=2)
    industry: str = Field(..., min_length=2)
    country: str = "Argentina"
    province: str | None = None
    corporate_domain: str | None = None
    audience: str = "empleados"
    authorized_brand_names: list[str] = Field(default_factory=list)
    brand_contexts: list[dict[str, str | None]] = Field(default_factory=list)
    system_names: list[str] = Field(default_factory=list)
    preferred_brand_name: str | None = None
    declared_system_contexts: list[dict] = Field(default_factory=list)
    known_brand_names: list[str] = Field(default_factory=list)
    brand_reference: dict | None = None
    _brand_reference_prepared: bool = PrivateAttr(default=False)


class ParticipantContext(BaseModel):
    first_name: str = Field(..., min_length=1)
    last_name: str | None = None
    email: str = Field(..., min_length=5)
    area: str | None = None
    role: str | None = None
    # Generation also reads historical recipients and shared mailboxes without demographics.
    age_range: AgeBand | None = None
    location: str | None = None
    recipient_type: str = Field(default="individual", pattern="^(individual|shared_mailbox)$")
    shared_mailbox_label: str | None = Field(default=None, min_length=2, max_length=120)
    shared_mailbox_usage_scope: str | None = Field(
        default=None,
        pattern="^(single_area|multiple_areas|organization)$",
    )
    shared_mailbox_estimated_users: int | None = Field(default=None, ge=1, le=1000)

    @model_validator(mode="after")
    def validate_recipient_identity(self):
        if self.recipient_type == "shared_mailbox":
            if not self.shared_mailbox_label or not self.shared_mailbox_usage_scope:
                raise ValueError("Una casilla compartida requiere nombre y alcance de uso.")
            if self.shared_mailbox_estimated_users is None:
                raise ValueError("Una casilla compartida requiere una cantidad estimada de usuarios.")
        return self


class CampaignContext(BaseModel):
    campaign_goal: str = "medir riesgo frente a correos sospechosos"
    difficulty: str = Field(default="media", pattern="^(baja|media|alta)$")
    tone: str = "formal"
    language: str = "es-AR"
    variant_number: int = Field(default=1, ge=1, le=32)
    scenario_hint: str | None = Field(default=None, max_length=240)
    used_scenarios: list[str] = Field(default_factory=list, max_length=32)
    revision_feedback: str | None = Field(default=None, max_length=1200)
    contextual_generation: bool = False
    scenario_label: str | None = None


class CampaignGenerationRequest(BaseModel):
    organization: OrganizationContext
    participant: ParticipantContext
    campaign: CampaignContext = Field(default_factory=CampaignContext)


class CampaignBatchGenerationRequest(BaseModel):
    items: list[CampaignGenerationRequest] = Field(..., min_length=1)


class ScheduleParticipant(BaseModel):
    participant_id: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    recipient_type: str = Field(default="individual", pattern="^(individual|shared_mailbox)$")
    recipient_label: str | None = Field(default=None, min_length=2, max_length=160)

    @model_validator(mode="after")
    def validate_recipient_label(self):
        if self.recipient_type == "shared_mailbox" and not self.recipient_label:
            raise ValueError("Una casilla compartida requiere una etiqueta para la agenda.")
        return self


class CampaignSchedulePreviewRequest(BaseModel):
    local_quick_demo: bool = False
    campaign_id: str = Field(..., min_length=1, max_length=200)
    participants: list[ScheduleParticipant] = Field(..., min_length=1, max_length=10000)
    allowed_start_date: date
    allowed_end_date: date
    emails_per_participant: int = Field(default=4, ge=1, le=32)
    randomization_seed: str = Field(default="hooklight-v1", min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_schedule_scope(self):
        if self.allowed_end_date < self.allowed_start_date:
            raise ValueError("La fecha de finalizacion no puede ser anterior a la fecha de inicio.")
        participant_ids = [participant.participant_id.strip().lower() for participant in self.participants]
        participant_emails = [str(participant.email).strip().lower() for participant in self.participants]
        if len(participant_ids) != len(set(participant_ids)):
            raise ValueError("La programacion contiene participantes duplicados.")
        if len(participant_emails) != len(set(participant_emails)):
            raise ValueError("La programacion contiene correos duplicados.")
        return self


class CampaignScheduleWarning(BaseModel):
    code: str
    message: str


class ScheduledCampaignEmail(BaseModel):
    delivery_id: str
    participant_id: str
    participant_email: EmailStr
    recipient_type: str = "individual"
    recipient_label: str | None = None
    sequence_number: int
    scheduled_at: datetime
    local_date: date
    is_working_hours: bool
    status: str = "planned"


class CampaignSchedulePreviewResponse(BaseModel):
    campaign_id: str
    schedulable: bool
    execution_enabled: bool = False
    delivery_mode: str = "preview_only"
    timezone: str
    participants_count: int
    emails_per_participant: int
    scheduled_email_count: int
    minimum_end_date: date
    first_email_at: datetime | None = None
    last_email_at: datetime | None = None
    results_close_at: datetime | None = None
    tracking_mode: str
    warnings: list[CampaignScheduleWarning] = Field(default_factory=list)
    deliveries: list[ScheduledCampaignEmail] = Field(default_factory=list)


class CampaignScheduleCommitResponse(CampaignSchedulePreviewResponse):
    persisted_delivery_count: int
    campaign_status: str


class InstitutionalParticipantRow(BaseModel):
    site_id: UUID | None = None
    site_name: str | None = None
    site_country: str | None = None
    site_province: str | None = None
    site_department: str | None = None
    site_locality: str | None = None
    organization_name: str
    organization_industry: str
    organization_domain: str | None = None
    authority_first_name: str | None = None
    authority_last_name: str | None = None
    authority_role: str | None = None
    authority_email: str | None = None
    authorization_confirmed: bool = True
    allowed_start_date: str | None = None
    allowed_end_date: str | None = None
    authorized_brand_names: str | None = None
    brand_contexts: list[dict[str, str | None]] = Field(default_factory=list)
    system_names: list[str] = Field(default_factory=list)
    preferred_brand_name: str | None = None
    declared_system_contexts: list[dict] = Field(default_factory=list)
    known_brand_names: list[str] = Field(default_factory=list)
    notes: str | None = None
    campaign_id: str = "camp01"
    campaign_goal: str = "medir riesgo ante comunicaciones internas falsas"
    difficulty: str = "media"
    first_name: str
    last_name: str | None = None
    email: str
    area: str | None = None
    role: str | None = None
    age_range: str | None = None
    province: str | None = None
    department: str | None = None
    recipient_type: str = Field(default="individual", pattern="^(individual|shared_mailbox)$")
    shared_mailbox_label: str | None = Field(default=None, min_length=2, max_length=120)
    shared_mailbox_usage_scope: str | None = Field(
        default=None,
        pattern="^(single_area|multiple_areas|organization)$",
    )
    shared_mailbox_estimated_users: int | None = Field(default=None, ge=1, le=1000)

    @model_validator(mode="after")
    def validate_row_recipient_identity(self):
        if self.recipient_type == "shared_mailbox":
            if not self.shared_mailbox_label or not self.shared_mailbox_usage_scope:
                raise ValueError("Una casilla compartida requiere nombre y alcance de uso.")
            if self.shared_mailbox_estimated_users is None:
                raise ValueError("Una casilla compartida requiere una cantidad estimada de usuarios.")
        return self


class GeneratedCampaign(BaseModel):
    # Internal preparation metadata; preserve the existing public/legacy serialization.
    research_generation: dict | None = Field(default=None,exclude=True)
    scenario: str
    subject: str
    sender_name: str
    sender_email: str
    html_body: str
    landing_html: str
    risk_signals: list[str]
    ethical_notes: list[str]
    requires_human_approval: bool = True
    generation_mode: str = "offline_fallback"
    validation_warnings: list[str] = Field(default_factory=list)


class CampaignBatchItemResult(BaseModel):
    participant_email: str
    participant_area: str | None = None
    participant_role: str | None = None
    recipient_type: str = "individual"
    recipient_label: str | None = None
    campaign: GeneratedCampaign


class CampaignBatchGenerationResponse(BaseModel):
    total_items: int
    generated_items: int
    items_with_warnings: int
    approval_recommendation: str
    results: list[CampaignBatchItemResult]


class GeneratedCampaignDraftResponse(BaseModel):
    user_id: str
    campaign_id: str
    email: str
    first_name: str
    last_name: str | None = None
    area: str | None = None
    role: str | None = None
    recipient_type: str = "individual"
    recipient_label: str | None = None
    shared_mailbox_usage_scope: str | None = None
    shared_mailbox_estimated_users: int | None = None
    variant_number: int = 1
    approval_status: str
    campaign: GeneratedCampaign


class GeneratedCampaignVariantSetResponse(BaseModel):
    user_id: str
    campaign_id: str
    email: str
    organization_name: str
    organization_domain: str | None = None
    requested_variants: int
    generated_variants: int
    requires_human_approval: bool = True
    variants: list[GeneratedCampaignDraftResponse]


class LocalEmailCaptureRequest(BaseModel):
    delivery_id: UUID
    to_email: EmailStr
    subject: str = Field(..., min_length=1, max_length=240)
    html_body: str = Field(..., min_length=1, max_length=500000)
    from_name: str = Field(default="Hooklight LOCAL", min_length=1, max_length=160)
    from_email: EmailStr = "no-reply@local.hooklight.test"
    reply_to: EmailStr | None = None


class LocalEmailCaptureResponse(BaseModel):
    captured: bool
    delivery_id: UUID
    transport: str = "mailpit"
    external_delivery: bool = False


class EmailLinkEvidence(BaseModel):
    href: str = Field(max_length=8192)
    text: str = Field(default="", max_length=2000)


class EmailAnalysisRequest(BaseModel):
    sender: str = ""
    subject: str = ""
    body: str = ""
    links: list[str] = Field(default_factory=list)
    attachments: list[str] = Field(default_factory=list)
    link_details: list[EmailLinkEvidence] = Field(default_factory=list, max_length=100)
    reply_to: str = Field(default="", max_length=320)
    sender_verification: Literal['unavailable', 'gmail_verified'] = 'unavailable'


class RiskReason(BaseModel):
    evidence: dict = Field(default_factory=dict)
    code: str
    description: str
    weight: int


class EmailAnalysisResponse(BaseModel):
    engine_version: str = "rules-20261105"
    rules_score: int = 0
    catalog_status: str = "unavailable"
    ai_status: str = "disabled"
    risk_level: str
    risk_score: int
    reasons: list[RiskReason]
    suggested_action: str
    preventive_advice: list[str]
    category_scores: dict[str, int] = Field(default_factory=dict)
    category_limits: dict[str, int] = Field(default_factory=dict)
    metadata_status: dict[str, str] = Field(default_factory=dict)


class VerifyConsultationRequest(BaseModel):
    consultation_type: str = Field(..., pattern="^(message|email|link|receipt)$")
    sender: str = Field(default="", max_length=320)
    subject: str = Field(default="", max_length=240)
    content: str = Field(..., min_length=4, max_length=12000)
    links: list[str] = Field(default_factory=list, max_length=10)
    attachment_names: list[str] = Field(default_factory=list, max_length=10)
    link_details: list[EmailLinkEvidence] = Field(default_factory=list, max_length=10)
    reply_to: str = Field(default="", max_length=320)
    voluntary_submission: bool

    @model_validator(mode="after")
    def require_voluntary_submission(self):
        if not self.voluntary_submission:
            raise ValueError("La consulta solo puede analizar contenido compartido voluntariamente.")
        return self


class VerifyQuotaResponse(BaseModel):
    base_remaining: int | None = None
    addon_remaining: int = 0
    addon_limit: int = 0
    next_renewal_at: datetime | None = None
    limit: int | None = None
    window_hours: int | None = None
    plan: str
    remaining: int | None
    unlimited_reason: Literal['administration', 'evaluation', 'configured', 'support'] | None = None
    plus_expires_at: datetime | None = None
    next_available_at: datetime | None = None
    security_limited: bool = False


class VerifyConsultationResponse(BaseModel):
    consultation_id: UUID
    analysis: EmailAnalysisResponse
    quota: VerifyQuotaResponse
    content_retained: bool = False
    privacy_notice: str = "El contenido se analizó en memoria y no fue conservado."


class VerifyPlanChangeRequest(BaseModel):
    visitor_id: UUID
    action: str = Field(..., pattern="^(activate_plus|revoke_plus)$")
    confirmation: str = Field(..., pattern="^(ACTIVAR_PLUS|REVOCAR_PLUS)$")
    commercial_reference: str = Field(..., min_length=3, max_length=240)

    @model_validator(mode="after")
    def validate_plan_confirmation(self):
        expected = "ACTIVAR_PLUS" if self.action == "activate_plus" else "REVOCAR_PLUS"
        if self.confirmation != expected:
            raise ValueError(f"La confirmacion debe ser {expected}.")
        return self


class VerifyPlanChangeResponse(BaseModel):
    visitor_hash_prefix: str
    quota: VerifyQuotaResponse
    action: str
    commercial_reference: str


class AcademyExerciseResponse(BaseModel):
    id: str
    prompt: str
    options: list[str]


class AcademyLessonResponse(BaseModel):
    slug: str
    title: str
    summary: str
    duration_minutes: int
    topics: list[str]
    exercise: AcademyExerciseResponse
    completed: bool = False
    attempts: int = 0


class AcademyRecommendationResponse(BaseModel):
    lesson_slug: str
    source: str
    reason: str
    priority: str = Field(..., pattern="^(baja|media|alta)$")


class AcademyPathResponse(BaseModel):
    audience: str
    lessons: list[AcademyLessonResponse]
    recommendations: list[AcademyRecommendationResponse]
    completed_lessons: int
    total_lessons: int
    completion_percent: int
    privacy_notice: str


class AcademyAttemptRequest(BaseModel):
    answer: str = Field(..., min_length=1, max_length=120)


class AcademyAttemptResponse(BaseModel):
    correct: bool
    explanation: str
    attempts: int
    completed: bool
    path: AcademyPathResponse


class AcademyOrganizationOverviewResponse(BaseModel):
    organization_name: str
    active_learners: int
    attempted_exercises: int
    completed_exercises: int
    completion_percent: int
    simulator_click_rate_percent: int
    verify_risk_counts: dict[str, int]
    recommendations: list[AcademyRecommendationResponse]
    lesson_metrics: list[dict[str, object]]
    privacy_notice: str


class GuardQuotaResponse(BaseModel):
    base_remaining: int | None = None
    addon_remaining: int = 0
    addon_limit: int = 0
    limit: int | None = None
    window_hours: int | None = None
    remaining: int | None = None
    next_renewal_at: datetime | None = None


class GuardStatusResponse(BaseModel):
    has_used: bool | None = None
    activity: dict = Field(default_factory=dict)
    available: bool
    permission_enabled: bool
    campaign_active: bool
    blocked_reason: str | None = None
    quota: GuardQuotaResponse | None = None
    analysis_scope: str = "selected_email_only"
    content_retained: bool = False


class GuardAuthorizationRequest(BaseModel):
    enabled: bool
    confirmation: str = Field(..., pattern="^(HABILITAR|DESHABILITAR)$")
    reason: str = Field(..., min_length=5, max_length=500)

    @model_validator(mode="after")
    def validate_guard_confirmation(self):
        expected = "HABILITAR" if self.enabled else "DESHABILITAR"
        if self.confirmation != expected:
            raise ValueError(f"La confirmación debe ser {expected}.")
        return self


class GuardAuthorizationResponse(BaseModel):
    status: GuardStatusResponse
    message: str


class PartnerClientCreateRequest(BaseModel):
    legal_name: str = Field(..., min_length=2, max_length=180)
    trade_name: str | None = Field(default=None, max_length=180)
    industry: str = Field(..., min_length=2, max_length=120)
    size_band: str = Field(..., pattern="^(micro|small|medium|large)$")
    contact_name: str = Field(..., min_length=2, max_length=160)
    contact_email: EmailStr
    contact_phone: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)


class PartnerOnboardingUpdateRequest(BaseModel):
    status: str = Field(..., pattern="^(draft|contacted|collecting|authorization_pending|ready|active|suspended)$")
    notes: str | None = Field(default=None, max_length=2000)


class PartnerProductUpdateRequest(BaseModel):
    product_code: str = Field(..., pattern="^(simulator|verify|academy|guard)$")
    status: str = Field(..., pattern="^(proposed|trial|active|paused|closed)$")
    commercial_reference: str | None = Field(default=None, max_length=240)
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def validate_product_dates(self):
        if self.starts_at and self.ends_at and self.ends_at < self.starts_at:
            raise ValueError("La fecha de fin no puede ser anterior al inicio.")
        return self


class PartnerTeamMemberRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(..., min_length=2, max_length=160)
    role: str = Field(..., pattern="^(partner_admin|partner_manager|partner_analyst)$")
    status: str = Field(default="invited", pattern="^(invited|active|suspended)$")
    initial_password: SecretStr | None = Field(default=None, min_length=8, max_length=128)


class PartnerOrganizationLinkRequest(BaseModel):
    organization_id: UUID
    confirmation: str = Field(pattern="^VINCULAR$")


class OIDCAuthConfigResponse(BaseModel):
    authorization_endpoint: str
    client_id: str
    scope: str
    operator_redirect_uri: str | None = None
    partner_redirect_uri: str | None = None


class AuthCapabilitiesResponse(BaseModel):
    environment: str
    oidc_enabled: bool
    local_login_enabled: bool
    technical_token_enabled: bool
    operator_password_login_enabled: bool = False
    operator_password_recovery_enabled: bool = False
    operator_identity_provider: Literal['google', 'microsoft', 'apple'] | None = None
    partner_password_login_enabled: bool = False
    partner_password_recovery_enabled: bool = False
    partner_oidc_enabled: bool = False


class LocalLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    context: Literal['organization', 'global', 'auto', 'products'] = 'organization'


class OIDCExchangeRequest(BaseModel):
    code: str = Field(..., min_length=8, max_length=4096)
    code_verifier: str = Field(..., min_length=43, max_length=128)
    redirect_uri: str = Field(..., min_length=20, max_length=500)
    organization_id: UUID | None = None
    context: Literal['organization', 'global', 'auto', 'products'] = 'organization'


class AuthenticatedUserResponse(BaseModel):
    email: EmailStr
    organization_id: str | None
    organization_name: str | None
    role: str
    analysis_enabled: bool = False
    support: bool = False


class OIDCExchangeResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: AuthenticatedUserResponse


class BrandCatalogCandidate(BaseModel):
    brand_id: str
    canonical_name: str
    aliases: list[str] = Field(default_factory=list)
    sector: str | None = None
    official_website: str | None = None


class BrandMatchRequest(BaseModel):
    submitted_name: str = Field(..., min_length=2, max_length=160)
    sector: str | None = Field(default=None, max_length=120)
    candidates: list[BrandCatalogCandidate] = Field(default_factory=list, max_length=500)


class BrandMatchResponse(BaseModel):
    normalized_name: str
    match_type: str
    confidence: float = Field(..., ge=0, le=1)
    matched_brand: BrandCatalogCandidate | None = None
    requires_confirmation: bool = True


class EnrichmentSource(BaseModel):
    title: str
    url: str
    description: str = ""


class BrandEnrichmentRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    sector: str | None = Field(default=None, max_length=120)
    declared_usage: str | None = Field(default=None, max_length=1200)
    local_context: str | None = Field(default=None, max_length=3000)
    country: str = Field(default="Argentina", max_length=80)


class BrandEnrichmentResponse(BaseModel):
    canonical_name: str
    sector: str | None = None
    organization_type: str | None = None
    official_website: str | None = None
    official_email: str | None = None
    local_context: str
    enriched_context: str | None = None
    effective_context: str
    sources: list[EnrichmentSource] = Field(default_factory=list)
    confidence_level: str = "pending"
    enrichment_status: str = "fallback"
    enrichment_error: str | None = None


class IntakeSystemInput(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    sector: str = Field(..., min_length=2, max_length=120)
    declared_usage: str = Field(..., min_length=2, max_length=1200)
    visibility: str = Field(default="commercial_internal_use", pattern="^(public|commercial_internal_use|custom_internal)$")


class IntakeParticipantInput(BaseModel):
    site_id: UUID | None = None

    @model_serializer(mode='wrap')
    def historical_site_wire(self,handler):
        data=handler(self)
        if self.site_id is None:data.pop('site_id',None)
        return data
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    area: str = Field(..., min_length=1, max_length=120)
    role: str = Field(..., min_length=1, max_length=120)
    age: AgeBand
    location: str | None = Field(default=None, max_length=120)


class IntakeSharedMailboxInput(BaseModel):
    site_id: UUID | None = None

    @model_serializer(mode='wrap')
    def historical_site_wire(self,handler):
        data=handler(self)
        if self.site_id is None:data.pop('site_id',None)
        return data
    label: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    usage_scope: str = Field(default="single_area", pattern="^(single_area|multiple_areas|organization)$")
    area: str = Field(..., min_length=2, max_length=120)
    estimated_users: int = Field(..., ge=1, le=1000)
    location: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def normalize_organization_scope(self):
        if self.usage_scope == "organization":
            self.area = "Toda la organización"
        return self


class IntakeSubmissionRequest(BaseModel):
    organization_cuit: OrganizationCUIT = None
    sites: list[IntakeSiteInput] = Field(default_factory=list, max_length=100)
    organization_locality: str | None = Field(default=None, max_length=120)
    submission_key: UUID | None = None
    organization_name: str = Field(..., min_length=2, max_length=200)
    organization_logo: str | None = Field(default=None, max_length=2796236)
    organization_sector: str = Field(..., min_length=2, max_length=120)
    organization_domain: str | None = Field(default=None, max_length=255)
    organization_domains: list[str] = Field(default_factory=list, max_length=10)
    email_setup_type: str = Field(default="corporate_domain", pattern="^(corporate_domain|external_service|mixed)$")
    recipient_mode: str = Field(default="individual", pattern="^(individual|shared|mixed)$")
    organization_country: str = Field(default="Argentina", min_length=2, max_length=80)
    organization_province: str = Field(..., min_length=2, max_length=120)
    organization_department: str = Field(..., min_length=2, max_length=120)
    contact_name: str = Field(..., min_length=2, max_length=160)
    contact_role: str = Field(..., min_length=2, max_length=120)
    contact_email: EmailStr
    contact_phone: str | None = Field(default=None, max_length=50)
    participant_source: str = Field(default="manual", pattern="^(manual|xlsx)$")
    participants: list[IntakeParticipantInput] = Field(default_factory=list, max_length=1000)
    shared_mailboxes: list[IntakeSharedMailboxInput] = Field(default_factory=list, max_length=100)
    allowed_start_date: date
    allowed_end_date: date
    campaign_goal: str | None = Field(default=None, max_length=1200)
    campaign_difficulty: str = Field(default="media", pattern="^(baja|media|alta)$")
    authorization_confirmed: bool
    detailed_information_opened: bool
    information_acknowledged: bool
    institutional_terms_version: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')
    # Devolución del tribunal (C1): la autoridad declara que la organización informa previamente a sus integrantes.
    participants_informed: bool = False
    accepts_no_real_credentials: bool = True
    accepts_educational_use: bool = True
    accepts_aggregate_reporting: bool = True
    accepts_data_minimization: bool = True
    systems: list[IntakeSystemInput] = Field(..., min_length=1, max_length=50)

    @model_serializer(mode='wrap')
    def historical_submission_wire(self,handler):
        data=handler(self)
        if not self.sites:data.pop('sites',None)
        if self.organization_locality is None:data.pop('organization_locality',None)
        if self.organization_cuit is None:data.pop('organization_cuit',None)
        if not self.participants_informed:data.pop('participants_informed',None)
        if self.institutional_terms_version is None:data.pop('institutional_terms_version',None)
        return data

    @model_validator(mode='before')
    @classmethod
    def workplace_compatibility_projection(cls, value):
        if isinstance(value,dict) and value.get('sites'):
            value=dict(value)
            site=value['sites'][0]
            if isinstance(site,BaseModel):site=site.model_dump()
            for key in ('country','province','department','locality'):
                value['organization_'+key]=site.get(key)
        return value

    @field_validator('organization_logo')
    @classmethod
    def validate_organization_logo(cls, value):
        from .organization_logos import normalize_logo
        return normalize_logo(value)

    @field_validator('organization_name','organization_sector','contact_name','contact_role',mode='before')
    @classmethod
    def human_intake_names(cls,value):
        if not isinstance(value,str) or not value.strip() or any(unicodedata.category(c).startswith('C') for c in value):
            raise ValueError('Escribí un nombre visible sin caracteres de control.')
        return value.strip()

    @model_validator(mode="after")
    def validate_institutional_authorization(self):
        if self.sites:
            ids = [s.id for s in self.sites]
            names = [s.name.casefold() for s in self.sites]
            if len(set(ids)) != len(ids) or len(set(names)) != len(names):
                raise ValueError('Las sedes deben tener nombres e identificadores distintos.')
            for recipient in [*self.participants, *self.shared_mailboxes]:
                if recipient.site_id is None and len(ids) == 1:
                    recipient.site_id = ids[0]
                if recipient.site_id not in ids:
                    raise ValueError('Elegí una sede declarada para cada destinatario.')
            first = self.sites[0]
            self.organization_country, self.organization_province = first.country, first.province
            self.organization_department, self.organization_locality = first.department, first.locality
        elif any(r.site_id is not None for r in [*self.participants,*self.shared_mailboxes]):
            raise ValueError('Declará las sedes de los destinatarios.')
        today = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
        if self.allowed_start_date < today + timedelta(days=2):
            raise ValueError("La fecha de inicio debe ser al menos dos días después de hoy (horario de Argentina), para permitir retirar la autorización antes del inicio.")
        if self.allowed_end_date < self.allowed_start_date:
            raise ValueError("La fecha de finalización no puede ser anterior a la fecha de inicio.")
        if not self.detailed_information_opened:
            raise ValueError("Debe abrir el Documento Informativo Previo antes de continuar.")
        if not self.information_acknowledged:
            raise ValueError("Debe declarar que leyó y comprendió el Documento Informativo Previo.")
        if not self.participants_informed:
            raise ValueError("Debe declarar que las políticas internas o el aviso de privacidad de la organización informan a sus integrantes el uso de sus datos de contacto laborales en actividades de capacitación y concientización.")
        if not self.authorization_confirmed:
            raise ValueError("Debe prestar su consentimiento institucional expreso.")
        declared_domains = [*self.organization_domains]
        if self.organization_domain:
            declared_domains.insert(0, self.organization_domain)
        normalized_domains: list[str] = []
        for declared_domain in declared_domains:
            domain = declared_domain.strip().lower().lstrip("@")
            if not re.fullmatch(r"(?=.{3,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", domain):
                raise ValueError("El dominio institucional informado no es válido.")
            if domain not in normalized_domains:
                normalized_domains.append(domain)
        if self.email_setup_type in {"corporate_domain", "mixed"} and not normalized_domains:
            raise ValueError("Debe informar al menos un dominio propio de la organización.")
        if self.email_setup_type == "external_service" and normalized_domains:
            raise ValueError("No debe informar dominios propios cuando selecciona solamente servicios externos.")
        self.organization_domains = normalized_domains
        self.organization_domain = normalized_domains[0] if normalized_domains else None

        occurrences = {}
        for label, items in (("persona", self.participants), ("casilla compartida", self.shared_mailboxes)):
            for index, item in enumerate(items, 1):
                email = str(item.email).strip().lower()
                occurrences.setdefault(email, []).append(f"{label} {index}")
        repeated = [f'El correo "{email}" está repetido en: {", ".join(positions)}.'
                    for email, positions in occurrences.items() if len(positions) > 1]
        if repeated:
            raise ValueError(" ".join(repeated) + " Revisá las entradas indicadas y dejá cada dirección una sola vez antes de continuar. No se descartó ningún destinatario.")

        if self.recipient_mode == "individual" and not self.participants:
            raise ValueError("Debe incorporar al menos una persona autorizada.")
        if self.recipient_mode == "shared" and not self.shared_mailboxes:
            raise ValueError("Debe incorporar al menos una casilla compartida autorizada.")
        if self.recipient_mode == "mixed" and (not self.participants or not self.shared_mailboxes):
            raise ValueError("La modalidad mixta requiere personas y casillas compartidas.")

        participant_emails = [str(participant.email).strip().lower() for participant in self.participants]
        shared_emails = [str(mailbox.email).strip().lower() for mailbox in self.shared_mailboxes]
        recipient_emails = [*participant_emails, *shared_emails]
        corporate_matches = [_email_uses_organization_domain(email, normalized_domains) for email in recipient_emails]
        if self.email_setup_type == "corporate_domain" and any(not matches for matches in corporate_matches):
            raise ValueError("Todas las direcciones deben pertenecer a uno de los dominios propios autorizados.")
        if self.email_setup_type == "mixed" and (not any(corporate_matches) or all(corporate_matches)):
            raise ValueError("Al seleccionar ambos orígenes, debe incluir al menos una dirección de dominio propio y una de un servicio externo.")
        system_names = [_normalized_catalog_name(system.name) for system in self.systems]
        if len(system_names) != len(set(system_names)):
            raise ValueError("La selección contiene marcas o sistemas duplicados.")
        return self


class IntakeSubmissionResponse(BaseModel):
    accepted: bool
    submission_id: str
    message: str
    receipt_pdf_base64: str


class N8nIntakeEnvelope(BaseModel):
    timestamp: int
    nonce: str = Field(..., min_length=36, max_length=36)
    payload: IntakeSubmissionRequest
    signature: str = Field(..., min_length=64, max_length=64)


class ApprovalConfirmationRequest(BaseModel):
    token: str = Field(..., min_length=36, max_length=36)
    action: str = Field(..., pattern="^(approved|correction_requested|rejected)$")
    notes: str | None = Field(default=None, max_length=2000)


class ApprovalConfirmationResponse(BaseModel):
    accepted: bool
    action: str
    message: str


class OperatorIntakeReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(approved|correction_requested|rejected)$")
    notes: str | None = Field(default=None, max_length=2000)


class OperatorSystemReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(approved|correction_requested|rejected)$")
    effective_context: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=2000)


class OperatorDraftUpdateRequest(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=240)
    sender_name: str | None = Field(default=None, min_length=1, max_length=160)
    sender_email: EmailStr | None = None
    html_body: str | None = Field(default=None, min_length=1, max_length=500000)
    landing_html: str | None = Field(default=None, min_length=1, max_length=500000)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_draft_change(self):
        editable = (self.subject, self.sender_name, self.sender_email, self.html_body, self.landing_html)
        if all(value is None for value in editable):
            raise ValueError("Debe informar al menos un cambio para el borrador.")
        return self


class OperatorDraftBatchReviewRequest(BaseModel):
    draft_ids: list[UUID] = Field(..., min_length=1, max_length=10000)
    action: str = Field(..., pattern="^(approved|correction_requested|rejected)$")
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def reject_duplicate_drafts(self):
        if len(self.draft_ids) != len(set(self.draft_ids)):
            raise ValueError("El lote contiene borradores duplicados.")
        return self


class OperatorScheduleRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    local_quick_demo: bool = False
    emails_per_participant: int = Field(default=4, ge=1, le=32)
    randomization_seed: str = Field(default="hooklight-operator-v1", min_length=1, max_length=200)


class OperatorCampaignActivationRequest(BaseModel):
    confirmation: str = Field(..., pattern="^ACTIVAR$")
    notes: str | None = Field(default=None, max_length=2000)


class LiveTestAuthorizationRequest(BaseModel):
    recipient_email: EmailStr
    confirmation: str = Field(..., min_length=20, max_length=500)

    @model_validator(mode="after")
    def require_literal_confirmation(self):
        expected = f"AUTORIZO UN ENVIO REAL A {str(self.recipient_email).lower()}"
        if self.confirmation.strip() != expected:
            raise ValueError(f"La confirmacion debe ser exactamente: {expected}")
        return self


class N8nMailgunCompletionRequest(BaseModel):
    accepted: bool
    provider_message_id: str | None = Field(default=None, max_length=500)
    failure_reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def require_provider_id_for_accepted_delivery(self):
        if self.accepted and not (self.provider_message_id or "").strip():
            raise ValueError("Mailgun debe devolver un identificador para confirmar el envio.")
        return self


class OperatorCampaignDeactivationRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=2000)


class OperatorCampaignCloseRequest(BaseModel):
    confirmation: str = Field(..., pattern="^CERRAR_RESULTADOS$")
    reason: str = Field(..., min_length=10, max_length=2000)


class OperatorOrganizationSwitchRequest(BaseModel):
    organization_id: UUID


OrganizationClassification = Literal["operational", "demo", "qa", "live_test", "unclassified"]


class OrganizationClassificationUpdateRequest(BaseModel):
    model_config = {"extra": "forbid"}
    classification: OrganizationClassification
    archived: bool = Field(strict=True)
    expected_version: int = Field(ge=1, strict=True)
    reason: str = Field(min_length=10, max_length=1000, pattern=r"\S")
