"""B01: prospective wire contracts only; not imported by the running application.

Validation here checks a document, not database ownership, consent or permission.
No repositories, routers, providers, environment configuration or effects belong here.
"""
import hashlib
import json
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, model_validator, model_serializer,
)


CONTRACT_VERSION = "hooklight.domain.v1"
TextId = Annotated[str, Field(min_length=1, max_length=200, strict=True)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$", strict=True)]
Version = Annotated[int, Field(ge=1, strict=True)]
Count = Annotated[int, Field(ge=0, strict=True)]
Role = Literal[
    "platform_admin", "campaign_manager", "approver", "analyst", "member",
    "partner_admin", "partner_manager", "partner_analyst",
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


def document_hash(kind: str, value: Contract) -> str:
    """Versioned canonical JSON, exact Unicode/HTML; not a signature or authority.

    Object keys are sorted; array order is significant. Do not reuse this digest
    for legacy Live Test, whose existing hash protocol remains unchanged.
    """
    encoded = json.dumps(
        {"contract": CONTRACT_VERSION, "kind": kind, "value": value.model_dump(mode="json")},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class OrganizationRef(Contract):
    organization_id: UUID


class CampaignRef(OrganizationRef):
    # Campaign IDs are text, including intake-..., live-... and historical IDs.
    campaign_id: TextId


class EmailRef(CampaignRef):
    email_id: UUID


class EmailDocument(EmailRef):
    name: Annotated[str, Field(min_length=1, max_length=240)]
    scenario: Annotated[str, Field(min_length=1, max_length=1000)]


class SiteSnapshot(Contract):
    id: UUID
    name: str
    country: str | None = None
    province: str | None = None
    department: str | None = None
    locality: str | None = None


class Recipient(Contract):
    site: SiteSnapshot | None = None
    participant_id: UUID
    address: EmailStr
    recipient_type: Literal["individual", "shared_mailbox"] = "individual"
    shared_mailbox_label: Annotated[str, Field(min_length=2, max_length=160)] | None = None

    @model_serializer(mode='wrap')
    def preserve_historical_wire(self, handler):
        data = handler(self)
        if self.site is None:
            data.pop('site', None)
        return data

    @model_validator(mode="after")
    def shared_identity(self):
        if self.recipient_type == "shared_mailbox" and not self.shared_mailbox_label:
            raise ValueError("shared_mailbox_label_required")
        return self


class RecipientSet(EmailRef):
    recipient_set_id: UUID
    version: Version
    basis: Literal["explicit", "all_authorized_snapshot"]
    recipients: Annotated[tuple[Recipient, ...], Field(min_length=1, max_length=10000)]

    @model_validator(mode="after")
    def distinct_recipients(self):
        ids = [item.participant_id for item in self.recipients]
        addresses = [str(item.address).casefold() for item in self.recipients]
        if len(set(ids)) != len(ids) or len(set(addresses)) != len(addresses):
            raise ValueError("duplicate_recipient")
        return self


class Content(Contract):
    subject: Annotated[str, Field(min_length=1, max_length=240)]
    sender_name: Annotated[str, Field(min_length=1, max_length=160)]
    sender_email: EmailStr
    html_body: Annotated[str, Field(min_length=1, max_length=500000)]
    landing_html: Annotated[str, Field(min_length=1, max_length=500000)]
    # CTA and tracking origin in this snapshot cannot change after approval.
    public_origin: Annotated[str, Field(pattern=r"^https?://[^\s/?#]+(?::[0-9]+)?$", max_length=2048)]

    @model_validator(mode="after")
    def origin_without_credentials(self):
        origin = urlsplit(self.public_origin)
        # Validate the port too. Origin allowlisting/DNS/redirect controls are B20.
        origin.port
        if not origin.hostname or origin.username is not None or origin.password is not None:
            raise ValueError("invalid_public_origin")
        return self


class Artifact(Contract):
    artifact_id: UUID
    recipient: Recipient
    content: Content


class Revision(EmailRef):
    revision_id: UUID
    number: Version  # Not variant_number; no legacy 1..32 revision limit.
    origin: Literal["ai_provider", "offline_fallback", "manual", "legacy_snapshot"]
    provider: TextId | None = None
    model: TextId | None = None
    artifacts: Annotated[tuple[Artifact, ...], Field(min_length=1, max_length=10000)]

    @model_validator(mode="after")
    def effective_content(self):
        if self.origin == "ai_provider" and (not self.provider or not self.model):
            raise ValueError("provider_provenance_required")
        for values in (
            [item.artifact_id for item in self.artifacts],
            [item.recipient.participant_id for item in self.artifacts],
            [str(item.recipient.address).casefold() for item in self.artifacts],
        ):
            if len(values) != len(set(values)):
                raise ValueError("duplicate_artifact_or_recipient")
        return self


class Approval(EmailRef):
    approval_id: UUID
    revision_id: UUID
    revision_hash: Digest
    decision: Literal["approved", "rejected", "correction_requested"]
    reviewed_by: UUID
    reviewed_at: AwareDatetime


class ExecutionItem(Contract):
    """A selected item: approval alone is never an execution item."""
    revision: Revision
    approval: Approval
    recipients: RecipientSet

    @model_validator(mode="after")
    def exact_approved_scope(self):
        identity = (self.revision.organization_id, self.revision.campaign_id, self.revision.email_id)
        for item in (self.approval, self.recipients):
            if (item.organization_id, item.campaign_id, item.email_id) != identity:
                raise ValueError("scope_mismatch")
        if self.approval.decision != "approved":
            raise ValueError("approval_required")
        if self.approval.revision_id != self.revision.revision_id:
            raise ValueError("revision_mismatch")
        if self.approval.revision_hash != document_hash("revision", self.revision):
            raise ValueError("stale_approval")
        artifacts = {item.recipient.participant_id: item.recipient for item in self.revision.artifacts}
        if any(artifacts.get(item.participant_id) != item for item in self.recipients.recipients):
            raise ValueError("recipient_not_in_approved_artifacts")
        return self


class ExecutionSelection(CampaignRef):
    selection_id: UUID
    version: Version
    items: Annotated[tuple[ExecutionItem, ...], Field(min_length=1, max_length=10000)]

    @model_validator(mode="after")
    def selected_scope(self):
        email_ids = [item.revision.email_id for item in self.items]
        if len(set(email_ids)) != len(email_ids):
            raise ValueError("one_revision_per_email_per_selection")
        identities = {}
        addresses = {}
        for item in self.items:
            if (item.revision.organization_id, item.revision.campaign_id) != (
                self.organization_id, self.campaign_id,
            ):
                raise ValueError("scope_mismatch")
            for recipient in item.recipients.recipients:
                previous = identities.setdefault(recipient.participant_id, recipient)
                if previous != recipient:
                    raise ValueError("inconsistent_recipient_snapshot")
                address_owner = addresses.setdefault(str(recipient.address).casefold(), recipient.participant_id)
                if address_owner != recipient.participant_id:
                    raise ValueError("ambiguous_recipient_address")
        return self

    @property
    def planned_deliveries(self) -> int:
        return sum(len(item.recipients.recipients) for item in self.items)

    @property
    def unique_recipients(self) -> int:
        return len({recipient.participant_id for item in self.items for recipient in item.recipients.recipients})


class EmailState(Contract):
    """Independent axes; no single 'approved means sent' lifecycle."""
    content: Literal["empty", "available"] = "empty"
    review: Literal["unreviewed", "approved", "rejected", "correction_requested"] = "unreviewed"
    selection: Literal["not_selected", "selected"] = "not_selected"
    delivery: Literal["none", "planned", "partial", "complete", "uncertain"] = "none"

    @model_validator(mode="after")
    def possible_axes(self):
        if self.content == "empty" and (self.review != "unreviewed" or self.selection != "not_selected" or self.delivery != "none"):
            raise ValueError("content_required")
        if self.selection == "selected" and self.review != "approved":
            raise ValueError("approval_required")
        # Delivery history may remain after deselection or while a new revision is reviewed.
        return self


class DeliveryRef(CampaignRef):
    delivery_id: UUID
    participant_id: UUID
    draft_id: UUID | None


class DeliveryAttribution(DeliveryRef):
    draft_id: UUID  # New deliveries keep a compatible draft; legacy DeliveryRef may be NULL.
    email_id: UUID
    revision_id: UUID
    artifact_id: UUID
    selection_id: UUID
    selection_version: Version
    content_hash: Digest


class LegacyEvidence(Contract):
    """Read-only compatibility descriptor, not a backfill or a rewrite DTO."""
    organization_id: str | None
    campaign_id: TextId
    draft_id: str | None = None
    participant_id: str | None = None
    delivery_id: str | None = None
    event_id: str | None = None
    original_status: str | None = None
    attribution: Literal["unattributed", "draft_link", "verified_snapshot"] = "unattributed"
    sent_content_evidence: Literal["unknown", "verified_snapshot"] = "unknown"
    writable: Literal[False] = False

    @model_validator(mode="after")
    def no_invented_attribution(self):
        if self.attribution == "draft_link" and self.draft_id is None:
            raise ValueError("draft_link_required")
        if self.sent_content_evidence == "verified_snapshot" and self.attribution != "verified_snapshot":
            raise ValueError("verified_snapshot_required")
        return self


class EventRef(Contract):
    # Historical NULL links are retained, never guessed from another row.
    event_id: TextId
    campaign_id: TextId | None
    participant_id: TextId | None
    delivery_id: TextId | None


class PreparationPlan(CampaignRef):
    preparation_id: UUID
    selection: ExecutionSelection
    configuration_hash: Digest
    environment: Literal["local"] = "local"
    target_mode: Literal["local_live_test"] = "local_live_test"
    transport: Literal["mailgun"] = "mailgun"
    public_origin: str
    expires_at: AwareDatetime
    webhook_evidence: Literal["unverified", "manual_for_origin", "provider_configuration"]

    @model_validator(mode="after")
    def unitary_live_scope(self):
        if (self.selection.organization_id, self.selection.campaign_id) != (self.organization_id, self.campaign_id):
            raise ValueError("scope_mismatch")
        if self.selection.planned_deliveries != 1:
            raise ValueError("live_test_requires_one_delivery")
        revision = self.selection.items[0].revision
        if revision.origin != "ai_provider":
            raise ValueError("live_test_requires_ai_provider")
        chosen = self.selection.items[0].recipients.recipients[0].participant_id
        artifact = next(item for item in revision.artifacts if item.recipient.participant_id == chosen)
        if artifact.content.public_origin != self.public_origin:
            raise ValueError("public_origin_mismatch")
        if urlsplit(self.public_origin).scheme != "https":
            raise ValueError("live_test_requires_https_origin")
        return self


class LocalOperationState(Contract):
    operation_id: UUID
    state: Literal["requested", "authorized", "running", "requires_action", "ready", "expired", "failed", "uncertain"]
    reservation: Literal["free", "pending", "consumed", "uncertain"]
    # Even a ready preparation is not authority to dispatch a message.
    send_authorized: Literal[False] = False


class WorkflowDeliveryEnvelope(Contract):
    payload_version: Literal["hooklight.delivery.v2"] = "hooklight.delivery.v2"
    attribution: DeliveryAttribution
    configuration_hash: Digest
    idempotency_key: UUID


class ReportPopulation(CampaignRef):
    email_id: UUID | None = None
    revision_id: UUID | None = None
    attribution: Literal["explicit", "legacy_unattributed"]
    population: Literal["selected", "scheduled", "accepted", "delivered"]
    metric: Literal["opened_unique", "clicked_unique", "delivered_unique"]
    unit: Literal["deliveries", "unique_recipients", "shared_mailboxes"]
    denominator: Count
    numerator: Count
    period_start: AwareDatetime
    period_end: AwareDatetime

    @model_validator(mode="after")
    def comparable_rate(self):
        if self.numerator > self.denominator or self.period_end < self.period_start:
            raise ValueError("invalid_population")
        if self.revision_id is not None and self.email_id is None:
            raise ValueError("email_required_for_revision")
        if self.attribution == "legacy_unattributed" and (self.email_id is not None or self.revision_id is not None):
            raise ValueError("legacy_attribution_unknown")
        return self


class ContractAvailability(Contract):
    contract_version: Literal["hooklight.domain.v1"] = CONTRACT_VERSION
    runtime_enabled: Literal[False] = False
    reason: Literal["contracts_only_B01"] = "contracts_only_B01"

