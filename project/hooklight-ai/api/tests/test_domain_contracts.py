"""B01 contract examples and regression; no DB, provider, worker or router calls."""
from datetime import datetime, timezone
import json
import socket
import sys
from types import SimpleNamespace
from typing import get_args
from uuid import UUID

import pytest
from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from app import auth
from app.domain_contracts import (
    Approval, Artifact, Content, ContractAvailability, DeliveryAttribution,
    EmailState, EventRef, ExecutionItem, ExecutionSelection, LegacyEvidence,
    LocalOperationState, PreparationPlan, Recipient, RecipientSet, ReportPopulation,
    Revision, Role, WorkflowDeliveryEnvelope, document_hash,
)
from app.domain_commands import (
    COMMANDS, ApproveRevisionRequest, AuthorizeRecipientRequest, CommandError,
    CreateEmailRequest, EditRevisionRequest, GenerateRevisionRequest,
    PrepareLiveRequest, SafeRequest, SendLiveRequest,
)
from app.models import (
    CampaignContext, GeneratedCampaign, LiveTestAuthorizationRequest,
    OperatorCampaignActivationRequest, OperatorDraftBatchReviewRequest,
    OperatorScheduleRequest,
)


ORG = UUID(int=1)
CAMPAIGN = "intake-historical-text-id"
NOW = datetime(2026, 10, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_external_io(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("B01 must not connect to a network or database")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    # B01 does not require a PostgreSQL driver installed in the unit-test venv.
    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=forbidden))
    monkeypatch.setattr("urllib.request.urlopen", forbidden)


def content(**changes):
    return Content(**{
        "subject": "Prueba sintética", "sender_name": "Hooklight",
        "sender_email": "sender@example.com", "html_body": "<p>Revisar</p>",
        "landing_html": "<p>Aprender</p>", "public_origin": "https://tracking.example.com",
        **changes,
    })


def selected_item(email_number=1, count=1, **revision_changes):
    recipients = tuple(
        Recipient(participant_id=UUID(int=1000 + i), address=f"person{i}@example.com")
        for i in range(count)
    )
    scope = {"organization_id": ORG, "campaign_id": CAMPAIGN, "email_id": UUID(int=email_number)}
    revision = Revision(**{
        **scope, "revision_id": UUID(int=100 + email_number), "number": 1,
        "origin": "ai_provider", "provider": "synthetic-provider", "model": "synthetic-model",
        "artifacts": tuple(Artifact(artifact_id=UUID(int=email_number * 10000 + i), recipient=r, content=content()) for i, r in enumerate(recipients)),
        **revision_changes,
    })
    approval = Approval(**scope, approval_id=UUID(int=200 + email_number),
                        revision_id=revision.revision_id, revision_hash=document_hash("revision", revision),
                        decision="approved", reviewed_by=UUID(int=999), reviewed_at=NOW)
    return ExecutionItem(
        revision=revision, approval=approval,
        recipients=RecipientSet(**scope, recipient_set_id=UUID(int=300 + email_number), version=1,
                                basis="explicit", recipients=recipients),
    )


def selection(*items):
    return ExecutionSelection(organization_id=ORG, campaign_id=CAMPAIGN,
                              selection_id=UUID(int=400), version=1, items=items)


def preparation():
    return PreparationPlan(organization_id=ORG, campaign_id=CAMPAIGN, preparation_id=UUID(int=500),
                           selection=selection(selected_item()), configuration_hash="a" * 64,
                           public_origin="https://tracking.example.com", expires_at=NOW,
                           webhook_evidence="manual_for_origin")


def request_fields():
    return {"organization_id": ORG, "campaign_id": CAMPAIGN, "expected_version": 1,
            "idempotency_key": UUID(int=600)}


def test_abc_example_approval_is_not_selection_or_delivery():
    a, b, c = selected_item(1, 50), selected_item(2, 1), selected_item(3, 60)
    c_data = c.model_dump(mode="json")
    c_data["recipients"]["basis"] = "all_authorized_snapshot"
    c = ExecutionItem.model_validate(c_data)
    manifest = selection(a, c)
    assert b.approval.decision == "approved"
    assert manifest.planned_deliveries == 110
    assert manifest.unique_recipients == 60
    assert [item.revision.email_id for item in manifest.items] == [UUID(int=1), UUID(int=3)]
    state_b = EmailState(content="available", review="approved")
    assert state_b.selection == "not_selected" and state_b.delivery == "none"
    assert ExecutionSelection.model_validate_json(manifest.model_dump_json()) == manifest
    # A later participant does not become part of the frozen 'all' snapshot.
    Recipient(participant_id=UUID(int=5000), address="later@example.com")
    assert manifest.unique_recipients == 60


@pytest.mark.parametrize("field,value", [
    ("subject", "Otro asunto"), ("sender_name", "Otro remitente"),
    ("sender_email", "other@example.com"), ("html_body", "<p>Otro CTA</p>"),
    ("landing_html", "<p>Otro destino</p>"), ("public_origin", "https://new.example.com"),
])
def test_any_effective_content_change_invalidates_approval(field, value):
    document = selected_item().model_dump(mode="json")
    document["revision"]["artifacts"][0]["content"][field] = value
    with pytest.raises(ValidationError, match="stale_approval"):
        ExecutionItem.model_validate(document)


def test_hash_is_versioned_stable_and_preserves_exact_bytes():
    revision = selected_item().revision
    data = revision.model_dump(mode="json")
    reordered = dict(reversed(list(data.items())))
    assert document_hash("revision", revision) == document_hash("revision", Revision.model_validate(reordered))
    assert document_hash("revision", revision) != document_hash("preparation", revision)
    assert document_hash("content", content(html_body="é")) != document_hash("content", content(html_body="e\u0301"))
    assert document_hash("content", content(html_body="x")) != document_hash("content", content(html_body="x "))


@pytest.mark.parametrize("part,field,value", [
    ("approval", "organization_id", str(UUID(int=2))),
    ("recipients", "organization_id", str(UUID(int=2))),
    ("approval", "campaign_id", "other-campaign"),
    ("recipients", "email_id", str(UUID(int=22))),
    ("approval", "revision_id", str(UUID(int=12345))),
    ("approval", "decision", "rejected"),
])
def test_mismatched_relationship_or_unapproved_content_fails_closed(part, field, value):
    data = selected_item().model_dump(mode="json")
    data[part][field] = value
    with pytest.raises(ValidationError):
        ExecutionItem.model_validate(data)


def test_recipient_change_not_covered_by_approval_is_rejected():
    data = selected_item().model_dump(mode="json")
    data["recipients"]["recipients"][0]["address"] = "new@example.com"
    with pytest.raises(ValidationError, match="recipient_not_in_approved_artifacts"):
        ExecutionItem.model_validate(data)
    with pytest.raises(ValidationError, match="scope_mismatch"):
        ExecutionSelection(organization_id=UUID(int=2), campaign_id=CAMPAIGN,
                           selection_id=UUID(int=400), version=1, items=(selected_item(),))


def test_duplicates_and_multiple_revisions_of_same_email_are_rejected():
    item = selected_item()
    with pytest.raises(ValidationError, match="one_revision_per_email"):
        selection(item, item)
    data = item.recipients.model_dump(mode="json")
    data["recipients"].append(data["recipients"][0])
    with pytest.raises(ValidationError, match="duplicate_recipient"):
        RecipientSet.model_validate(data)


def test_same_address_cannot_masquerade_as_two_unique_recipients():
    other = selected_item(2).model_dump(mode="json")
    new_id = str(UUID(int=8000))
    other["recipients"]["recipients"][0]["participant_id"] = new_id
    other["revision"]["artifacts"][0]["recipient"]["participant_id"] = new_id
    other["approval"]["revision_hash"] = document_hash("revision", Revision.model_validate(other["revision"]))
    with pytest.raises(ValidationError, match="ambiguous_recipient_address"):
        selection(selected_item(1), ExecutionItem.model_validate(other))


def test_revisions_are_immutable_and_not_legacy_variant_slots():
    r1 = selected_item().revision
    r2 = selected_item(number=33, revision_id=UUID(int=2000)).revision
    assert r1.number == 1 and r2.number == 33
    assert document_hash("revision", r1) != document_hash("revision", r2)
    with pytest.raises(ValidationError, match="frozen_instance"):
        r1.artifacts[0].content.subject = "overwrite"
    # Even a programmatically copied nested model must be revalidated at the boundary.
    forged = selected_item().approval.model_copy(update={"decision": "rejected"})
    with pytest.raises(ValidationError, match="approval_required"):
        ExecutionItem(revision=r1, approval=forged, recipients=selected_item().recipients)


@pytest.mark.parametrize("values", [
    {"review": "approved"}, {"content": "available", "selection": "selected"},
    {"content": "available", "review": "sent"}, {"send": True},
])
def test_impossible_or_implicit_states_rejected(values):
    with pytest.raises(ValidationError):
        EmailState(**values)


def test_legacy_closed_draft_mutable_and_missing_links_preserve_identity():
    for status in ("closed", "completed", "draft", "correction_requested"):
        original = {"organization_id": None, "campaign_id": "mvp-controlado-20260820",
                    "draft_id": "Exact-Draft-ID", "original_status": status}
        evidence = LegacyEvidence(**original)
        assert evidence.model_dump(include=set(original)) == original
        assert evidence.attribution == "unattributed" and evidence.sent_content_evidence == "unknown"
        assert evidence.writable is False
    event = EventRef(event_id="42", campaign_id=None, participant_id=None, delivery_id=None)
    assert event.model_dump() == {"event_id": "42", "campaign_id": None, "participant_id": None, "delivery_id": None}
    with pytest.raises(ValidationError):
        LegacyEvidence(organization_id=None, campaign_id=CAMPAIGN, writable=True)
    with pytest.raises(ValidationError, match="verified_snapshot_required"):
        LegacyEvidence(organization_id=None, campaign_id=CAMPAIGN, draft_id="x", sent_content_evidence="verified_snapshot")


def test_prepare_schema_cannot_activate_claim_or_send():
    plan = preparation()
    payload = PrepareLiveRequest(**request_fields(), plan=plan, plan_hash=document_hash("preparation", plan),
                                 confirmation="PREPARAR SIN ENVIAR")
    for forbidden_field in ("activate", "send", "claim", "reset_guard"):
        with pytest.raises(ValidationError, match="extra_forbidden"):
            PrepareLiveRequest.model_validate({**payload.model_dump(mode="json"), forbidden_field: True})
    for reservation in ("free", "pending", "consumed", "uncertain"):
        state = LocalOperationState(operation_id=UUID(int=700), state="ready", reservation=reservation)
        assert state.send_authorized is False
    with pytest.raises(ValidationError):
        LocalOperationState(operation_id=UUID(int=700), state="ready", reservation="free", send_authorized=True)


@pytest.mark.parametrize("change", ["many", "fallback", "origin", "production", "hash"])
def test_invalid_preparation_documents_are_rejected(change):
    plan = preparation().model_dump(mode="json")
    if change == "many":
        plan["selection"] = selection(selected_item(count=2)).model_dump(mode="json")
    elif change == "fallback":
        plan["selection"] = selection(selected_item(origin="offline_fallback")).model_dump(mode="json")
    elif change == "origin":
        plan["public_origin"] = "https://other.example.com"
    elif change == "production":
        plan["environment"] = "production"
    with pytest.raises(ValidationError):
        if change == "hash":
            PrepareLiveRequest(**request_fields(), plan=plan, plan_hash="0" * 64, confirmation="PREPARAR SIN ENVIAR")
        else:
            PreparationPlan.model_validate(plan)


def test_real_send_requires_separate_literal_confirmation_and_one_delivery():
    recipient = selected_item().recipients.recipients[0]
    data = {**request_fields(), "preparation_id": UUID(int=500), "preparation_hash": "a" * 64,
            "selection_hash": "b" * 64, "preview_hash": "c" * 64, "recipient": recipient,
            "confirmation": f"ENVIAR 1 CORREO REAL A {recipient.address}"}
    assert SendLiveRequest(**data).delivery_count == 1
    for override in ({"confirmation": "PREPARAR SIN ENVIAR"}, {"confirmation": "ENVIAR 1 CORREO REAL A other@example.com"},
                     {"delivery_count": 2}, {"delivery_count": True}, {"confirmation": True}):
        with pytest.raises(ValidationError):
            SendLiveRequest(**{**data, **override})
    with pytest.raises(ValidationError):
        AuthorizeRecipientRequest(**request_fields(), recipient=recipient, confirmation="CREAR")


def test_command_payloads_keep_approval_generation_and_mode_separate():
    review = {**request_fields(), "email_id": UUID(int=1), "revision_id": UUID(int=101), "revision_hash": "a" * 64}
    assert ApproveRevisionRequest(**review).decision == "approved"
    with pytest.raises(ValidationError):
        ApproveRevisionRequest(**review, decision="rejected")
    generation = {**request_fields(), "email_id": UUID(int=1), "parent_revision_id": None, "parent_revision_hash": None}
    assert GenerateRevisionRequest(**generation).intent == "generate"
    with pytest.raises(ValidationError):
        GenerateRevisionRequest(**generation, intent="edit")
    with pytest.raises(ValidationError):
        EditRevisionRequest(**generation, replacement_artifacts=selected_item().revision.artifacts)
    with pytest.raises(ValidationError):
        SafeRequest(**request_fields(), reason="Motivo sintético", configuration_hash="a" * 64,
                    tracking_policy="keep_authorized_tracking", target_mode="production")


def test_role_catalog_is_real_and_prospective_capabilities_are_disabled():
    assert set(get_args(Role)) == auth.ALLOWED_ROLES
    for role in ("org_admin", "client", "jurado"):
        with pytest.raises(ValidationError):
            TypeAdapter(Role).validate_python(role)
    assert ContractAvailability().runtime_enabled is False
    with pytest.raises(ValidationError):
        ContractAvailability(runtime_enabled=True)
    errors = set(get_args(CommandError.model_fields["code"].annotation))
    for command in COMMANDS.values():
        assert command.roles <= auth.ALLOWED_ROLES
        assert command.runtime_enabled is False
        assert command.preconditions and command.effect and command.idempotency and command.dependency
        assert set(command.errors) <= errors
        assert command.request_schema.model_json_schema()["additionalProperties"] is False
    assert COMMANDS["prepare_live"].transitions == (("preparation", ("absent", "expired", "requires_action"), "requested"),)
    assert COMMANDS["approve_revision"].transitions == (("review", ("unreviewed",), "approved"),)
    assert COMMANDS["send_live"].transitions == (("reservation", ("free",), "pending"),)


@pytest.mark.parametrize("role", sorted(auth.ALLOWED_ROLES))
@pytest.mark.parametrize("dependency,commands,allowed", [
    (auth.require_operator_manage_access, ("create_email", "generate_revision", "replace_recipients", "select_execution", "confirm_schedule"), {"platform_admin", "campaign_manager"}),
    (auth.require_operator_approval_access, ("approve_revision", "activate_campaign", "close_campaign"), {"platform_admin", "approver"}),
    (auth.require_platform_admin_access, ("prepare_live", "send_live", "return_safe"), {"platform_admin"}),
])
def test_declared_matrix_matches_existing_backend_role_boundaries(monkeypatch, role, dependency, commands, allowed):
    principal = auth.AuthPrincipal(user_id="user", email="actor@example.com", organization_id=str(ORG),
                                   organization_name="Synthetic", role=role, analysis_enabled=False)
    monkeypatch.setattr(auth, "require_authenticated_user", lambda authorization: principal)
    if role in allowed:
        assert dependency("synthetic") is principal
    else:
        with pytest.raises(HTTPException) as denied:
            dependency("synthetic")
        assert denied.value.status_code == 403
    for name in commands:
        assert COMMANDS[name].roles == allowed


def test_report_denominators_and_shared_mailbox_are_not_people():
    shared = Recipient(participant_id=UUID(int=20), address="team@example.com",
                       recipient_type="shared_mailbox", shared_mailbox_label="Mesa de ayuda")
    assert shared.recipient_type == "shared_mailbox"
    fields = {"organization_id": ORG, "campaign_id": CAMPAIGN, "attribution": "legacy_unattributed",
              "population": "accepted", "metric": "opened_unique", "unit": "shared_mailboxes", "denominator": 1, "numerator": 1,
              "period_start": NOW, "period_end": NOW}
    assert ReportPopulation(**fields).unit == "shared_mailboxes"
    for changes in ({"numerator": 2}, {"email_id": UUID(int=1)}, {"unit": "estimated_people"}):
        with pytest.raises(ValidationError):
            ReportPopulation(**{**fields, **changes})


@pytest.mark.parametrize("origin", ["https://user:password@example.com", "https://example.com:bad", "https://example.com/path", "https://example.com?token=x"])
def test_content_origin_rejects_credentials_path_query_and_invalid_port(origin):
    with pytest.raises(ValidationError):
        content(public_origin=origin)


def test_workflow_payload_keeps_delivery_identity_and_version():
    attribution = DeliveryAttribution(organization_id=ORG, campaign_id=CAMPAIGN, delivery_id=UUID(int=30),
                                      participant_id=UUID(int=1000), draft_id=UUID(int=31), email_id=UUID(int=1),
                                      revision_id=UUID(int=101), artifact_id=UUID(int=10000), selection_id=UUID(int=400),
                                      selection_version=1, content_hash="a" * 64)
    envelope = WorkflowDeliveryEnvelope(attribution=attribution, configuration_hash="b" * 64, idempotency_key=UUID(int=30))
    assert envelope.attribution.delivery_id == UUID(int=30)
    assert WorkflowDeliveryEnvelope.model_validate_json(envelope.model_dump_json()) == envelope
    with pytest.raises(ValidationError):
        WorkflowDeliveryEnvelope(**{**envelope.model_dump(mode="json"), "payload_version": "v1"})
    with pytest.raises(ValidationError):
        DeliveryAttribution.model_validate({**attribution.model_dump(mode="json"), "draft_id": None})


def test_current_serialization_and_live_authorization_are_unchanged():
    assert OperatorScheduleRequest().model_dump() == {
        "local_quick_demo": False, "emails_per_participant": 4,
        "randomization_seed": "hooklight-operator-v1",
    }
    assert OperatorCampaignActivationRequest(confirmation="ACTIVAR").model_dump() == {"confirmation": "ACTIVAR", "notes": None}
    review = OperatorDraftBatchReviewRequest(draft_ids=[UUID(int=1)], action="approved")
    assert json.loads(review.model_dump_json()) == {"draft_ids": [str(UUID(int=1))], "action": "approved", "notes": None}
    old_live = LiveTestAuthorizationRequest(recipient_email="person@example.com", confirmation="AUTORIZO UN ENVIO REAL A person@example.com")
    assert old_live.confirmation == "AUTORIZO UN ENVIO REAL A person@example.com"
    with pytest.raises(ValidationError):
        CampaignContext(variant_number=33)
    generated = GeneratedCampaign(scenario="legacy", subject="s", sender_name="n", sender_email="s@example.com",
                                  html_body="<p>x</p>", landing_html="<p>y</p>", risk_signals=[], ethical_notes=[])
    assert generated.model_dump() == {
        "scenario": "legacy", "subject": "s", "sender_name": "n", "sender_email": "s@example.com",
        "html_body": "<p>x</p>", "landing_html": "<p>y</p>", "risk_signals": [], "ethical_notes": [],
        "requires_human_approval": True, "generation_mode": "offline_fallback", "validation_warnings": [],
    }

