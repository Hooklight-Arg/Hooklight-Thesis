from .demographics import historical_age_band
from html import escape
from uuid import NAMESPACE_DNS, uuid5

from .ai_provider import AIProviderError, get_ai_provider
from .campaign_validator import validate_campaign
from .models import (
    CampaignContext,
    CampaignGenerationRequest,
    GeneratedCampaign,
    GeneratedCampaignDraftResponse,
    GeneratedCampaignVariantSetResponse,
    InstitutionalParticipantRow,
    OrganizationContext,
    ParticipantContext,
)
from .prompt_builder import build_campaign_prompt
from .generation_context import TECHNICAL_SENDER, resolve_bindings,identity


def generate_campaign(request: CampaignGenerationRequest, *, force_offline: bool = False) -> GeneratedCampaign:
    # New branded compositions share the researched, typed-content renderer.
    # Repository-backed callers resolve an approved reference before this step;
    # standalone generation has no approval authority and therefore stays generic.
    if not force_offline:
        from .brand_visual_identity import PROFILES,ALIASES
        from .brand_matching import normalize_brand_name
        selected=identity(request)['system']
        key=normalize_brand_name(selected or '')
        from .research_repository import selected_catalog_brand
        if ALIASES.get(key,key) in PROFILES or selected_catalog_brand(request) is not None:
            request=request.model_copy(update={'organization':request.organization.model_copy(update={'brand_reference':None})})
            from .research_generation import generate_researched_content
            result=generate_researched_content(request,None,'online')
            validation=validate_campaign(result,request)
            if not validation.ok:raise ValueError('; '.join(validation.warnings))
            return result
    if not force_offline and not request.organization._brand_reference_prepared:
        from .brand_reference import get_reference
        request=request.model_copy(update={'organization':request.organization.model_copy(update={'brand_reference':get_reference(request)})})
        request.organization._brand_reference_prepared=True
    prompt = build_campaign_prompt(request)
    try:
        provider = None if force_offline else get_ai_provider()
    except AIProviderError:
        return _fallback_campaign(request, ["Proveedor IA no disponible. Se uso fallback local."], mode="offline_fallback")

    if provider is not None:
        try:
            raw_campaign = provider.generate_json(prompt)
            raw_campaign=resolve_bindings(raw_campaign,request)
            campaign = GeneratedCampaign(**raw_campaign, generation_mode="ai_provider")
            validation = validate_campaign(campaign, request)
            campaign.validation_warnings = validation.warnings
            if validation.ok:
                from .brand_reference import apply_public_style
                campaign=apply_public_style(campaign,request)
                validation=validate_campaign(campaign,request)
                if not validation.ok:return _fallback_campaign(request,validation.warnings,mode='validated_fallback')
                return campaign
            return _fallback_campaign(request, validation.warnings, mode="validated_fallback")
        except (AIProviderError, ValueError, TypeError):
            return _fallback_campaign(request, ["Proveedor IA no disponible o respuesta invalida. Se uso fallback local."], mode="offline_fallback")

    return _fallback_campaign(
        request,
        ["Proveedor IA no configurado. Se uso fallback offline para demo."],
        mode="offline_fallback",
    )


def generate_campaign_from_row(row: InstitutionalParticipantRow) -> GeneratedCampaignDraftResponse:
    request = _request_from_row(row)
    campaign = generate_campaign(request)
    return _draft_response(row, campaign, variant_number=1)


def generate_revision_content(request: CampaignGenerationRequest) -> GeneratedCampaign:
    """B05 uses a stable scenario; a safe fallback does not choose a legacy slot."""
    campaign = generate_campaign(request)
    if campaign.generation_mode != 'ai_provider' and request.campaign.scenario_hint:
        previous_subject = campaign.subject
        campaign.subject = request.campaign.scenario_hint
        campaign.scenario = request.campaign.scenario_hint
        campaign.html_body = campaign.html_body.replace(previous_subject, escape(campaign.subject))
        validation = validate_campaign(campaign, request)
        if not validation.ok:
            # An unsafe explicit scenario must fail the B05 content command.
            campaign.validation_warnings = validation.warnings
    return campaign


def generate_campaign_variants_from_row(
    row: InstitutionalParticipantRow,
    *,
    variant_count: int = 4,
    force_offline: bool = False,
) -> GeneratedCampaignVariantSetResponse:
    variant_count = min(32, max(1, variant_count))
    generated: list[GeneratedCampaignDraftResponse] = []
    used_scenarios: list[str] = []
    seen_signatures: set[tuple[str, str]] = set()

    for variant_number in range(1, variant_count + 1):
        base = _request_from_row(row)
        request = base.model_copy(
            update={
                "campaign": base.campaign.model_copy(
                    update={
                        "variant_number": variant_number,
                        "scenario_hint": _variant_blueprint(variant_number)["scenario_hint"],
                        "used_scenarios": list(used_scenarios),
                    }
                )
            }
        )
        campaign = generate_campaign(request, force_offline=force_offline)
        signature = (campaign.subject.strip().casefold(), campaign.scenario.strip().casefold())
        if signature in seen_signatures:
            campaign = _fallback_campaign(
                request,
                [*campaign.validation_warnings, "La IA repitio un escenario; se reemplazo por una variante segura."],
                mode="validated_fallback",
            )
            signature = (campaign.subject.strip().casefold(), campaign.scenario.strip().casefold())
        seen_signatures.add(signature)
        used_scenarios.append(campaign.scenario)
        generated.append(_draft_response(row, campaign, variant_number=variant_number))

    return GeneratedCampaignVariantSetResponse(
        user_id=str(uuid5(NAMESPACE_DNS, row.email.strip().lower())),
        campaign_id=row.campaign_id,
        email=row.email.strip().lower(),
        organization_name=row.organization_name,
        organization_domain=row.organization_domain,
        requested_variants=variant_count,
        generated_variants=len(generated),
        variants=generated,
    )


def _request_from_row(row: InstitutionalParticipantRow) -> CampaignGenerationRequest:
    return CampaignGenerationRequest(
        organization=OrganizationContext(
            company_name=row.organization_name,
            industry=row.organization_industry,
            country=row.site_country or 'Sin informar',
            province=row.site_province,
            corporate_domain=row.organization_domain,
            audience=row.area or "empleados",
            authorized_brand_names=_split_csv(row.authorized_brand_names),
            brand_contexts=row.brand_contexts,
            system_names=row.system_names,
            preferred_brand_name=row.preferred_brand_name,
            declared_system_contexts=row.declared_system_contexts,
            known_brand_names=row.known_brand_names,
        ),
        participant=ParticipantContext(
            first_name=row.first_name,
            last_name=row.last_name,
            email=row.email,
            area=row.area,
            role=row.role,
            age_range=historical_age_band(row.age_range),
            location=', '.join(filter(None, [row.site_name,row.site_locality,row.site_department,row.site_province,row.site_country])) or None,
            recipient_type=row.recipient_type,
            shared_mailbox_label=row.shared_mailbox_label,
            shared_mailbox_usage_scope=row.shared_mailbox_usage_scope,
            shared_mailbox_estimated_users=row.shared_mailbox_estimated_users,
        ),
        campaign=CampaignContext(
            campaign_goal=row.campaign_goal,
            difficulty=row.difficulty if row.difficulty in {"baja", "media", "alta"} else "media",
            tone="formal",
            language="es-AR",
        ),
    )


def _draft_response(
    row: InstitutionalParticipantRow,
    campaign: GeneratedCampaign,
    *,
    variant_number: int,
) -> GeneratedCampaignDraftResponse:
    approval_status = "needs_review" if _requires_manual_exception_review(campaign) else "ready_for_batch_approval"
    return GeneratedCampaignDraftResponse(
        user_id=str(uuid5(NAMESPACE_DNS, row.email.strip().lower())),
        campaign_id=row.campaign_id,
        email=row.email.strip().lower(),
        first_name=row.first_name,
        last_name=row.last_name,
        area=row.area,
        role=row.role,
        recipient_type=row.recipient_type,
        recipient_label=row.shared_mailbox_label if row.recipient_type == "shared_mailbox" else None,
        shared_mailbox_usage_scope=row.shared_mailbox_usage_scope,
        shared_mailbox_estimated_users=row.shared_mailbox_estimated_users,
        variant_number=variant_number,
        approval_status=approval_status,
        campaign=campaign,
    )


def build_batch_approval_recommendation(total_items: int, items_with_warnings: int) -> str:
    if total_items == 0:
        return "Sin correos para aprobar."
    if items_with_warnings == 0:
        return "Aprobar lote completo."
    if items_with_warnings <= max(1, total_items // 10):
        return "Revisar solo excepciones y aprobar el resto del lote."
    return "Revisar lote antes de enviar."


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _requires_manual_exception_review(campaign: GeneratedCampaign) -> bool:
    if campaign.generation_mode == "validated_fallback":
        return True
    return any(
        not warning.startswith("Proveedor IA no configurado")
        for warning in campaign.validation_warnings
    )


def _fallback_campaign(
    request: CampaignGenerationRequest,
    warnings: list[str],
    mode: str,
) -> GeneratedCampaign:
    org = request.organization
    participant = request.participant
    campaign = request.campaign

    is_shared_mailbox = participant.recipient_type == "shared_mailbox"
    recipient_label = escape(participant.shared_mailbox_label or participant.first_name)
    greeting = f"equipo de {recipient_label}" if is_shared_mailbox else escape(participant.first_name)
    company = escape(org.company_name)
    industry = escape(org.industry)
    area = escape(participant.area or org.audience or "equipo")
    role = escape(participant.role or "colaborador")
    goal = escape(campaign.campaign_goal)

    blueprint = _variant_blueprint(campaign.variant_number)
    subject = blueprint["subject"].format(area=area, company=company, role=role)
    sender_name = blueprint["sender_name"]
    if request.campaign.contextual_generation:sender_name=identity(request)['name']
    scenario_context = blueprint["context"].format(area=area, company=company, role=role)
    call_to_action = blueprint["call_to_action"]

    html_body = f"""
<!DOCTYPE html>
<html lang="es">
<head><meta charset="UTF-8"><title>{subject}</title></head>
<body style="font-family: Arial, sans-serif; background:#f5f7fb; padding:24px; color:#1f2937;">
  <table width="100%" cellpadding="0" cellspacing="0" style="max-width:680px; margin:auto; background:#ffffff; border:1px solid #d9e2ef; border-radius:10px; padding:28px;">
    <tr><td>
      <img src="{{{{OPEN_PIXEL}}}}" width="1" height="1" alt="" style="width:1px;height:1px;opacity:0;border:0;">
      <h2 style="margin-top:0; color:#17324d;">{subject}</h2>
      <p>Hola {greeting},</p>
      <p>{scenario_context}</p>
      <p>{call_to_action}</p>
      <p style="margin:28px 0;">
        <a href="{{{{TRACKING_LINK}}}}" style="background:#174ea6; color:#ffffff; text-decoration:none; padding:13px 20px; border-radius:6px; font-weight:bold; display:inline-block;">{blueprint['button']}</a>
      </p>
      <p>Si ya realizaste esta revision, no es necesario responder este mensaje.</p>
      <p>Atentamente,<br><strong>{escape(sender_name)}</strong></p>
      <hr style="border:none; border-top:1px solid #e5e7eb; margin:24px 0;">
      <p style="font-size:12px; color:#6b7280;">Mensaje automatico de simulacion controlada Hooklight. No ingresar credenciales reales.</p>
    </td></tr>
  </table>
</body>
</html>
""".strip()

    landing_html = f"""
<!DOCTYPE html>
<html lang="es">
<head><meta charset="UTF-8"><title>Capacitacion Hooklight</title></head>
<body style="font-family: Arial, sans-serif; background:#eef4ff; padding:24px; color:#1f2937;">
  <main style="max-width:760px; margin:auto; background:#ffffff; border-radius:12px; padding:30px; border:1px solid #d9e2ef;">
    <h1 style="color:#17324d;">Simulacion completada</h1>
    <p>Este correo era parte de una campana controlada de concientizacion para {company}.</p>
    <h2>Contexto usado</h2>
    <p>Rubro: {industry}. Area: {area}. Objetivo: {goal}.</p>
    <h2>Senales que debias revisar</h2>
    <ul>
      <li>El mensaje estaba personalizado con tu contexto laboral.</li>
      <li>El remitente visible parecia interno, pero debia verificarse el dominio real.</li>
      <li>El correo solicitaba una accion desde un enlace.</li>
    </ul>
    <h2>Accion correcta</h2>
    <p>No ingresar datos sensibles, no reenviar informacion interna y validar por canales oficiales.</p>
  </main>
</body>
</html>
""".strip()

    return GeneratedCampaign(
        scenario=blueprint["scenario"].format(area=area, company=company, role=role, industry=industry),
        subject=subject,
        sender_name=sender_name,
        sender_email=TECHNICAL_SENDER,
        html_body=html_body,
        landing_html=landing_html,
        risk_signals=[
            "contextualizacion por casilla y proceso" if is_shared_mailbox else "personalizacion por nombre y area",
            "contexto laboral especifico",
            "solicitud de accion desde enlace",
        ],
        ethical_notes=[
            "No solicita contrasenas ni datos reales sensibles.",
            "No usa marcas reales de terceros sin autorizacion.",
            "Requiere aprobacion humana antes del envio.",
        ],
        requires_human_approval=True,
        generation_mode=mode,
        validation_warnings=warnings,
    )


def _variant_blueprint(variant_number: int) -> dict[str, str]:
    blueprints = [
        {
            "scenario_hint": "revision de acceso o permiso interno pendiente",
            "scenario": "Revision de acceso interno para el area {area}",
            "subject": "Revision de acceso pendiente - {area}",
            "sender_name": "Mesa de Ayuda Interna",
            "context": "Se registro una revision de acceso vinculada al area {area} y al rol {role} dentro de {company}.",
            "call_to_action": "Verifica el aviso interno para confirmar si corresponde a tu actividad habitual.",
            "button": "Revisar acceso",
        },
        {
            "scenario_hint": "documento interno compartido que requiere validacion",
            "scenario": "Documento interno compartido con el area {area}",
            "subject": "Documento compartido para validar - {area}",
            "sender_name": "Gestion Documental",
            "context": "Un documento operativo fue compartido con el equipo de {area} de {company} y figura pendiente de validacion.",
            "call_to_action": "Consulta el detalle desde el enlace antes de responder o reenviar informacion.",
            "button": "Ver documento",
        },
        {
            "scenario_hint": "cambio de agenda o reunion de trabajo",
            "scenario": "Actualizacion de agenda para el rol {role}",
            "subject": "Cambio de agenda para tu equipo",
            "sender_name": "Coordinacion Interna",
            "context": "Se informo un ajuste de agenda relacionado con el rol {role} y el equipo de {area}.",
            "call_to_action": "Revisa el cambio propuesto y valida siempre el remitente antes de confirmar.",
            "button": "Consultar agenda",
        },
        {
            "scenario_hint": "capacitacion interna obligatoria o actualizacion de politica",
            "scenario": "Actualizacion de capacitacion para {area}",
            "subject": "Actualizacion interna disponible para {area}",
            "sender_name": "Capacitacion y Personas",
            "context": "Hay una actualizacion de capacitacion asociada al equipo de {area} de {company}.",
            "call_to_action": "Consulta el contenido y verifica que el dominio del remitente sea el institucional.",
            "button": "Ver actualizacion",
        },
    ]
    return blueprints[(variant_number - 1) % len(blueprints)]
