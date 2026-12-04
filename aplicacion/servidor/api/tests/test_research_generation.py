from uuid import uuid4
from unittest.mock import Mock
import pytest
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
from app.research_generation import generate_researched_content
from app.campaign_revisions import RevisionGenerateInput
from test_research_v2 import approved_reference as reference


def request():
    return CampaignGenerationRequest(organization=OrganizationContext(company_name='Institución privada',industry='Educación',
        authorized_brand_names=['Marca sintética'],system_names=['Marca sintética'],preferred_brand_name='Marca sintética'),
        participant=ParticipantContext(first_name='Persona privada',email='private@example.org'),
        campaign=CampaignContext(scenario_hint='Aviso Marca sintética',contextual_generation=True))


def generated(case=False):
    return {'content':{'template_id':'administrative','subject':'Aviso Marca sintética','preheader':'Comunicación',
        'greeting':'Hola {{RECIPIENT_LABEL}},','blocks':[{'kind':'paragraph','text':'Hay un aviso tributario para {{ORGANIZATION_NAME}}.'}],
        'cta_label':'Consultar aviso','footer':'Notificaciones','risk_signals':['Comunicación inesperada']},
        'adaptations':[{'feature_key':'scenario','component':'body','action':'recreated','explanation':'Aviso adaptado',
            'rendered_excerpt':'aviso tributario'}] if case else []}


def test_offline_never_calls_groq_or_web(monkeypatch):
    provider=Mock(side_effect=AssertionError('No external provider'))
    monkeypatch.setattr('app.research_generation.get_ai_provider',provider)
    campaign=generate_researched_content(request(),None,'offline')
    assert campaign.generation_mode=='offline_fallback' and campaign.research_generation['basis']=='generic_educational'
    provider.assert_not_called()


def test_online_uses_structured_case_and_resolves_private_identifiers_locally(monkeypatch):
    provider=Mock();provider.generate_json.return_value=generated(True)
    monkeypatch.setenv('HOOKLIGHT_AI_PROVIDER','groq');monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:provider)
    campaign=generate_researched_content(request(),reference(),'online')
    prompt=provider.generate_json.call_args.args[0]
    assert 'private@example.org' not in prompt and 'Institución privada' not in prompt and 'Persona privada' not in prompt
    assert 'aviso tributario' in campaign.html_body and 'Institución privada' in campaign.html_body
    assert campaign.research_generation['basis']=='documented_case' and campaign.html_body.count('{{TRACKING_LINK}}')==1


@pytest.mark.parametrize('mutation',[lambda d:d.update(adaptations=[]),
    lambda d:d['adaptations'][0].update(rendered_excerpt='inventado'),lambda d:d['adaptations'][0].update(feature_key='no_existe')])
def test_citation_or_false_adaptation_cannot_claim_recreation(monkeypatch,mutation):
    data=generated(True);mutation(data);provider=Mock();provider.generate_json.return_value=data
    monkeypatch.setenv('HOOKLIGHT_AI_PROVIDER','groq');monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:provider)
    with pytest.raises(ValueError):generate_researched_content(request(),reference(),'online')


def test_offline_reference_and_provider_intent_are_rejected():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,generation_strategy='offline',required_provider='groq')
    with pytest.raises(ValidationError):RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,generation_strategy='offline',
        brand_id=uuid4(),reference_id=uuid4(),reference_hash='a'*64)


def test_original_attachment_warning_not_claimed_in_safe_simulation(monkeypatch):
    data=generated(True);data['content']['risk_signals']=['Adjunto inesperado','Comunicación inesperada']
    provider=Mock();provider.generate_json.return_value=data
    monkeypatch.setenv('HOOKLIGHT_AI_PROVIDER','groq');monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:provider)
    campaign=generate_researched_content(request(),reference(),'online')
    assert not any('adjunto' in s.lower() for s in campaign.risk_signals)
    assert any('Hooklight' in s for s in campaign.risk_signals)
    assert not any('portal externo' in s.lower() for s in campaign.risk_signals)


def test_strict_schema_locks_feature_keys_and_requires_all_content_fields():
    from app.research_generation import provider_output_schema
    ref=reference();schema=provider_output_schema(ref)
    assert schema['$defs']['FeatureAdaptation']['properties']['feature_key']['enum']==[f.key for f in ref.features]
    assert 'template_id' in schema['$defs']['EducationalEmail']['required']
    assert schema['additionalProperties'] is False


def test_provider_sends_strict_schema_without_changing_legacy_json_mode(monkeypatch):
    import json
    from app.ai_provider import OpenAICompatibleChatProvider
    bodies=[]
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self):return json.dumps({'choices':[{'message':{'content':'{}'}}]}).encode()
    def send(request,**kwargs):bodies.append(json.loads(request.data));return Response()
    monkeypatch.setattr('urllib.request.urlopen',send)
    provider=OpenAICompatibleChatProvider('synthetic-key','openai/gpt-oss-120b','https://api.groq.com/openai/v1')
    provider.generate_json('JSON',response_schema=provider_output_schema_for_test())
    provider.generate_json('JSON')
    assert bodies[0]['response_format']['json_schema']['strict'] is True
    assert bodies[1]['response_format']=={'type':'json_object'}


def provider_output_schema_for_test():
    from app.research_generation import provider_output_schema
    return provider_output_schema(reference())
