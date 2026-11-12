"""B01 command schemas and declarations; deliberately no command handlers.

Roles below describe future endpoint requirements, not a grant of permission.
The running auth dependencies and RLS remain the only current authority.
"""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .domain_contracts import (
    Artifact, CampaignRef, Contract, Digest, PreparationPlan, Recipient,
    RecipientSet, Role, Version, document_hash,
)


class CommandError(Contract):
    code: Literal[
        "capability_disabled", "invalid_contract", "forbidden", "scope_mismatch",
        "invalid_state", "stale_version", "idempotency_conflict", "approval_required",
        "consent_required", "content_invalid", "allowlist_mismatch",
        "preparation_expired", "configuration_changed", "reservation_blocked",
        "outcome_uncertain", "legacy_read_only",
    ]
    retry_same_operation_only: Literal[True] = True


class CommandRequest(CampaignRef):
    contract_version: Literal["hooklight.domain.v1"] = "hooklight.domain.v1"
    idempotency_key: UUID
    expected_version: Version


class CreateEmailRequest(CommandRequest):
    name: Annotated[str, Field(min_length=1, max_length=240)]
    scenario: Annotated[str, Field(min_length=1, max_length=1000)]


class CreateCampaignRequest(CommandRequest):
    authorization_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=240)]


class RevisionRequest(CommandRequest):
    email_id: UUID
    parent_revision_id: UUID | None
    parent_revision_hash: Digest | None
    intent: Literal["generate", "edit"]

    @model_validator(mode="after")
    def parent_pair(self):
        if (self.parent_revision_id is None) != (self.parent_revision_hash is None):
            raise ValueError("parent_revision_and_hash_required_together")
        if self.intent == "edit" and self.parent_revision_id is None:
            raise ValueError("edit_requires_parent_revision")
        return self


class ReviewRevisionRequest(CommandRequest):
    email_id: UUID
    revision_id: UUID
    revision_hash: Digest
    decision: Literal["approved", "rejected", "correction_requested"]


class GenerateRevisionRequest(RevisionRequest):
    intent: Literal["generate"] = "generate"


class EditRevisionRequest(RevisionRequest):
    intent: Literal["edit"] = "edit"
    replacement_artifacts: Annotated[tuple[Artifact, ...], Field(min_length=1, max_length=10000)]


class ApproveRevisionRequest(ReviewRevisionRequest):
    decision: Literal["approved"] = "approved"


class RejectRevisionRequest(ReviewRevisionRequest):
    decision: Literal["rejected"] = "rejected"


class RequestCorrectionRequest(ReviewRevisionRequest):
    decision: Literal["correction_requested"] = "correction_requested"


class ReplaceRecipientsRequest(CommandRequest):
    recipients: RecipientSet

    @model_validator(mode="after")
    def same_scope(self):
        if (self.organization_id, self.campaign_id) != (self.recipients.organization_id, self.recipients.campaign_id):
            raise ValueError("scope_mismatch")
        return self


class SelectionRequest(CommandRequest):
    # Reference to a server-loaded manifest, not a client claim of approval.
    selection_id: UUID
    selection_hash: Digest


class ScheduleRequest(SelectionRequest):
    preview_hash: Digest


class ActivateRequest(ScheduleRequest):
    confirmation: Literal["ACTIVAR"]


class PrepareLiveRequest(CommandRequest):
    plan: PreparationPlan
    plan_hash: Digest
    confirmation: Literal["PREPARAR SIN ENVIAR"]

    @model_validator(mode="after")
    def plan_matches(self):
        if (self.organization_id, self.campaign_id) != (self.plan.organization_id, self.plan.campaign_id):
            raise ValueError("scope_mismatch")
        if self.plan_hash != document_hash("preparation", self.plan):
            raise ValueError("stale_plan")
        return self


class SendLiveRequest(CommandRequest):
    preparation_id: UUID
    preparation_hash: Digest
    selection_hash: Digest
    preview_hash: Digest
    recipient: Recipient
    delivery_count: Annotated[int, Field(strict=True, ge=1, le=1)] = 1
    confirmation: str

    @model_validator(mode="after")
    def explicit_human_confirmation(self):
        if self.confirmation != f"ENVIAR 1 CORREO REAL A {self.recipient.address}":
            raise ValueError("literal_recipient_confirmation_required")
        return self


class AuthorizeRecipientRequest(CommandRequest):
    recipient: Recipient
    confirmation: str

    @model_validator(mode="after")
    def separate_allowlist_authority(self):
        if self.confirmation != f"AUTORIZAR DESTINATARIO DE PRUEBA {self.recipient.address}":
            raise ValueError("literal_recipient_authorization_required")
        return self


class ReasonedRequest(CommandRequest):
    reason: Annotated[str, Field(min_length=10, max_length=2000)]


class SafeRequest(ReasonedRequest):
    configuration_hash: Digest
    tracking_policy: Literal["keep_authorized_tracking", "request_connectivity_shutdown"]


@dataclass(frozen=True)
class CommandSpec:
    name: str
    request_schema: type[CommandRequest]
    roles: frozenset[Role]
    dependency: str
    preconditions: tuple[str, ...]
    effect: str
    # Declarative transitions: (axis, admissible source states, target).
    transitions: tuple[tuple[str, tuple[str, ...], str], ...]
    errors: tuple[str, ...]
    idempotency: str = "actor+tenant+campaign+command+key; same hash returns same result; different hash conflicts"
    runtime_enabled: Literal[False] = False


MANAGE = frozenset({"platform_admin", "campaign_manager"})
APPROVE = frozenset({"platform_admin", "approver"})
ADMIN = frozenset({"platform_admin"})
COMMON = ("authenticated_current_membership", "tenant_and_resource_ownership", "capability_enabled", "expected_version_matches")
COMMON_ERRORS = ("capability_disabled", "invalid_contract", "forbidden", "scope_mismatch", "invalid_state", "stale_version", "idempotency_conflict")
LIVE = ("local_environment", "recent_authentication", "executor_authority", "exclusive_configuration_version")


def _spec(name, schema, roles, block, preconditions, effect, transitions=(), errors=()):
    return CommandSpec(name, schema, roles, block, COMMON + preconditions, effect, transitions, COMMON_ERRORS + errors)


# Inventory only. Nothing dispatches these declarations or registers routes.
COMMANDS = MappingProxyType({item.name: item for item in (
    _spec("create_campaign", CreateCampaignRequest, MANAGE, "B03", ("institutional_authorization",), "create_draft_campaign", (("campaign", ("absent",), "draft"),), ("consent_required",)),
    _spec("create_email", CreateEmailRequest, MANAGE, "B04", ("campaign_editable",), "create_email_identity", (("content", ("absent",), "empty"),)),
    _spec("generate_revision", GenerateRevisionRequest, MANAGE, "B05", ("campaign_editable", "generation_intent", "authorized_recipients", "validate_effective_content"), "append_unreviewed_revision", (("review", ("new_revision",), "unreviewed"),), ("consent_required", "content_invalid")),
    _spec("edit_revision", EditRevisionRequest, MANAGE, "B05", ("campaign_editable", "edit_intent", "parent_hash_matches", "validate_effective_content"), "append_unreviewed_revision", (("review", ("new_revision",), "unreviewed"),), ("content_invalid",)),
    _spec("replace_recipients", ReplaceRecipientsRequest, MANAGE, "B06", ("authorized_recipients", "new_snapshot_version", "invalidate_pending_preview"), "append_recipient_set", errors=("consent_required",)),
    _spec("approve_revision", ApproveRevisionRequest, APPROVE, "B07", ("approved_decision", "effective_artifact_hash_matches", "content_validated", "consent_current"), "record_approval_only", (("review", ("unreviewed",), "approved"),), ("content_invalid", "consent_required")),
    _spec("reject_revision", RejectRevisionRequest, APPROVE, "B07", ("rejected_decision", "effective_artifact_hash_matches"), "record_rejection_only", (("review", ("unreviewed",), "rejected"),)),
    _spec("request_correction", RequestCorrectionRequest, APPROVE, "B07", ("correction_requested_decision", "effective_artifact_hash_matches"), "record_correction_request_only", (("review", ("unreviewed",), "correction_requested"),)),
    _spec("select_execution", SelectionRequest, MANAGE, "B08", ("approved_manifest", "consent_current", "no_incompatible_claim", "invalidate_pending_preview"), "append_selected_manifest", (("selection", ("not_selected", "selected"), "selected"),), ("approval_required", "consent_required", "reservation_blocked")),
    _spec("deselect_execution", SelectionRequest, MANAGE, "B08", ("no_incompatible_claim", "invalidate_pending_preview"), "append_deselected_manifest", (("selection", ("selected",), "not_selected"),), ("reservation_blocked",)),
    _spec("confirm_schedule", ScheduleRequest, MANAGE, "B09", ("approved_selected_manifest", "schedule_preview_matches", "consent_window_current", "no_incompatible_claim"), "persist_planned_deliveries", (("schedule", ("absent", "planned"), "planned"),), ("approval_required", "consent_required", "reservation_blocked")),
    _spec("activate_campaign", ActivateRequest, APPROVE, "B10", ("ordinary_campaign_not_live_test", "approved_selected_manifest", "confirmed_schedule", "consent_window_current", "effective_transport_allowed"), "enable_ordinary_execution", (("activation", ("inactive",), "active"),), ("approval_required", "consent_required")),
    _spec("deactivate_campaign", ReasonedRequest, APPROVE, "B10", ("ordinary_campaign_not_live_test", "preserve_pending_claims"), "stop_new_ordinary_claims", (("activation", ("active",), "inactive"),)),
    _spec("close_campaign", ReasonedRequest, APPROVE, "B11", ("results_window_ended", "no_unresolved_delivery", "preserve_evidence"), "close_results", (("results", ("open",), "closed"),), ("outcome_uncertain",)),
    _spec("authorize_live_recipient", AuthorizeRecipientRequest, ADMIN, "B19", LIVE + ("explicit_recipient_authorization", "unitary_scope", "no_incompatible_claim"), "record_limited_recipient_authority", errors=("reservation_blocked",)),
    _spec("prepare_live", PrepareLiveRequest, ADMIN, "B21", LIVE + ("allowlist_already_authorized", "approved_ai_provider_content", "unitary_scope", "plan_hash_matches", "no_incompatible_claim", "never_activate_claim_or_send"), "prepare_session_without_sending", (("preparation", ("absent", "expired", "requires_action"), "requested"),), ("allowlist_mismatch", "approval_required", "configuration_changed", "reservation_blocked")),
    _spec("send_live", SendLiveRequest, ADMIN, "B22", LIVE + ("fresh_preparation_and_preview", "approved_ai_provider_content", "allowlist_matches_recipient", "consent_window_current", "literal_human_confirmation", "reserve_atomically_if_free", "no_automatic_retry"), "request_one_real_delivery", (("reservation", ("free",), "pending"),), ("approval_required", "allowlist_mismatch", "preparation_expired", "configuration_changed", "reservation_blocked", "outcome_uncertain", "consent_required")),
    _spec("reconcile_live", ReasonedRequest, ADMIN, "B22", ("local_environment", "authorized_evidence_only", "no_send_reset_or_fabricated_events"), "read_reconciliation_evidence", errors=("outcome_uncertain",)),
    _spec("block_live_sends", ReasonedRequest, ADMIN, "B23", LIVE + ("preserve_pending_claims",), "close_real_send_admission", (("admission", ("open", "closed", "unknown"), "closed"),)),
    _spec("return_safe", SafeRequest, ADMIN, "B23", LIVE + ("send_admission_closed", "reconcile_pending_claims", "explicit_tracking_policy", "verify_effective_mode"), "request_safe_profile", (("mode", ("local_live_test", "local_safe", "unknown"), "local_safe"),), ("configuration_changed", "outcome_uncertain")),
)})

