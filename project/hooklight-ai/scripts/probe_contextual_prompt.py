"""Synthetic Groq probe only. No DB, Email/Campaign command or email transport."""
import json,sys
from pathlib import Path
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
from app.campaign_generator import generate_revision_content
from app.ai_provider import get_ai_provider
from app.prompt_builder import build_campaign_prompt
from app.generation_context import resolve_bindings
from app.models import GeneratedCampaign
from app.campaign_validator import validate_campaign
from app.generation_context import trace

request=CampaignGenerationRequest(organization=OrganizationContext(company_name='Transportes Senda',industry='Logística y Transporte',
    authorized_brand_names=['ARCA'],system_names=['ARCA'],brand_contexts=[{'name':'ARCA','sector':'Tributario','context':'Administración tributaria; avisos en el domicilio fiscal electrónico y consulta de obligaciones.'}],
    declared_system_contexts=[{'name':'ARCA','usage':'Consultar obligaciones fiscales y VEP','sector':'Tributario'}]),
    participant=ParticipantContext(first_name='Tesorería',email='synthetic@example.org',area='Administración',role='Casilla compartida',
        recipient_type='shared_mailbox',shared_mailbox_label='Tesorería',shared_mailbox_usage_scope='single_area',shared_mailbox_estimated_users=3),
    campaign=CampaignContext(scenario_hint='Aviso de revisión de VEP pendiente de ($$$$)',scenario_label='Aviso VEP - ARCA',contextual_generation=True))
raw=get_ai_provider().generate_json(build_campaign_prompt(request))
result=GeneratedCampaign(**resolve_bindings(raw,request),generation_mode='ai_provider')
validation=validate_campaign(result,request)
Path(sys.argv[1]).write_text(json.dumps({'raw_synthetic_response':raw,'warnings':validation.warnings},ensure_ascii=False,indent=2))
assert result.generation_mode=='ai_provider' and validation.ok,{'mode':result.generation_mode,'warnings':result.validation_warnings+validation.warnings}
output={'result':'PASS','synthetic_only':True,'persisted_Email_Campaign_commands':0,'real_emails_sent':0,
    'campaign':result.model_dump(),'context_trace':trace(request)}
Path(sys.argv[1]).write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'result':'PASS','subject':result.subject,'simulated_identity':result.sender_name,'technical_sender':result.sender_email,
    'synthetic_only':True,'persisted_commands':0,'emails_sent':0},ensure_ascii=False))
