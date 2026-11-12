from .auth import AuthPrincipal
from .brand_catalog_repository import load_brand_context, select_live_catalog_brand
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
    _organization_cursor,
    load_generation_rows,
    load_operator_schedule_scope,
    persist_generated_variants,
)


def generate_operator_campaign_drafts(principal: AuthPrincipal, campaign_id: str) -> dict[str, object]:
    with _organization_cursor(principal) as cursor:
        cursor.execute('SELECT 1 FROM live_test_runs WHERE campaign_id=%s', (campaign_id,))
        is_live = cursor.fetchone() is not None
    rows = load_generation_rows(principal, campaign_id)
    catalog_brands, system_names = load_brand_context(principal)
    live_brand = select_live_catalog_brand(campaign_id, catalog_brands) if is_live else None
    generated = []
    for row in rows:
        participant_id = row["participant_id"]
        model_values = {key: value for key, value in row.items() if key != "participant_id"}
        if catalog_brands:
            names = [name.strip() for name in (model_values.get("authorized_brand_names") or "").split(",") if name.strip()]
            names.extend(brand["name"] for brand in catalog_brands)
            model_values["authorized_brand_names"] = ", ".join(dict.fromkeys(names))
            model_values["brand_contexts"] = catalog_brands
            model_values["system_names"] = system_names
            model_values["preferred_brand_name"] = live_brand
        model_values['campaign_goal'] = model_values.get('campaign_goal') or 'Concientizacion preventiva sobre phishing.'
        variant_set = generate_campaign_variants_from_row(
            InstitutionalParticipantRow(**model_values),
            variant_count=1 if is_live else 4,
            force_offline=False,
        )
        generated.append((participant_id, variant_set))
    result = persist_generated_variants(principal, campaign_id, generated)
    generation_modes = sorted(
        {
            variant.campaign.generation_mode
            for _, variant_set in generated
            for variant in variant_set.variants
        }
    )
    return {
        "campaign_id": campaign_id,
        "recipients": len(rows),
        "generated_variants": sum(item.generated_variants for _, item in generated),
        **result,
        "execution_enabled": False,
        "generation_mode": "groq_primary_with_local_fallback",
        "generation_modes_used": generation_modes,
        "fallback_used": any(mode != "ai_provider" for mode in generation_modes),
        "catalog_brand_context": live_brand,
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
    from .campaign_manifest_schedule import require_legacy_schedule
    with _organization_cursor(principal) as cursor:
        require_legacy_schedule(cursor, campaign_id)
    scope = load_operator_schedule_scope(principal, campaign_id)
    campaign = scope["campaign"]
    return CampaignSchedulePreviewRequest(
        campaign_id=campaign_id,
        participants=[ScheduleParticipant(**participant) for participant in scope["participants"]],
        allowed_start_date=campaign["allowed_start_date"],
        allowed_end_date=campaign["allowed_end_date"],
        emails_per_participant=request.emails_per_participant,
        randomization_seed=request.randomization_seed,
        local_quick_demo=request.local_quick_demo,
    )
