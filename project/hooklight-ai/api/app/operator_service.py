from .auth import AuthPrincipal
from .campaign_generator import generate_campaign_variants_from_row
from .campaign_schedule_repository import persist_campaign_schedule
from .campaign_scheduler import build_campaign_schedule_preview
from .models import (
    CampaignScheduleCommitResponse,
    CampaignSchedulePreviewRequest,
    CampaignSchedulePreviewResponse,
    InstitutionalParticipantRow,
    OperatorScheduleRequest,
    ScheduleParticipant,
)
from .operator_repository import (
    load_generation_rows,
    load_operator_schedule_scope,
    persist_generated_variants,
)


def generate_operator_campaign_drafts(principal: AuthPrincipal, campaign_id: str) -> dict[str, object]:
    rows = load_generation_rows(principal, campaign_id)
    generated = []
    for row in rows:
        participant_id = row["participant_id"]
        model_values = {key: value for key, value in row.items() if key != "participant_id"}
        variant_set = generate_campaign_variants_from_row(
            InstitutionalParticipantRow(**model_values),
            variant_count=4,
            force_offline=True,
        )
        generated.append((participant_id, variant_set))
    result = persist_generated_variants(principal, campaign_id, generated)
    return {
        "campaign_id": campaign_id,
        "recipients": len(rows),
        "generated_variants": sum(item.generated_variants for _, item in generated),
        **result,
        "execution_enabled": False,
        "generation_mode": "local_offline_safe",
    }


def preview_operator_schedule(
    principal: AuthPrincipal,
    campaign_id: str,
    request: OperatorScheduleRequest,
) -> CampaignSchedulePreviewResponse:
    return build_campaign_schedule_preview(_schedule_payload(principal, campaign_id, request))


def commit_operator_schedule(
    principal: AuthPrincipal,
    campaign_id: str,
    request: OperatorScheduleRequest,
) -> CampaignScheduleCommitResponse:
    return persist_campaign_schedule(_schedule_payload(principal, campaign_id, request), principal)


def _schedule_payload(
    principal: AuthPrincipal,
    campaign_id: str,
    request: OperatorScheduleRequest,
) -> CampaignSchedulePreviewRequest:
    scope = load_operator_schedule_scope(principal, campaign_id)
    campaign = scope["campaign"]
    return CampaignSchedulePreviewRequest(
        campaign_id=campaign_id,
        participants=[ScheduleParticipant(**participant) for participant in scope["participants"]],
        allowed_start_date=campaign["allowed_start_date"],
        allowed_end_date=campaign["allowed_end_date"],
        emails_per_participant=request.emails_per_participant,
        randomization_seed=request.randomization_seed,
    )
