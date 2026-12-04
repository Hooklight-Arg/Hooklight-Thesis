import json
from uuid import uuid4
import pytest
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext,GeneratedCampaign
from app.prompt_builder import build_campaign_prompt,build_privacy_safe_prompt_payload
from app.generation_context import identity,resolve_bindings,quality_warnings,trace,natural_context
from app.campaign_generator import generate_revision_content
from app.campaign_validator import validate_campaign


def request():
    return CampaignGenerationRequest(organization=OrganizationContext(company_name='Empresa privada & Asociados',industry='Logística y Transporte',
        authorized_brand_names=['ARCA'],system_names=['ARCA'],known_brand_names=['ARCA','Amazon','Banco Macro'],
        brand_contexts=[{'name':'ARCA','sector':'Tributario','context':'Comunicaciones tributarias y trámites'},
            {'name':'Amazon','sector':'Comercio','context':'Marca del catálogo no declarada'}],
        declared_system_contexts=[{'id':str(uuid4()),'name':'ARCA','usage':'Consulta de obligaciones fiscales','sector':'Tributario'}]),
        participant=ParticipantContext(first_name='Finanzas',email='private@example.com',area='Administración',role='Casilla compartida',recipient_type='shared_mailbox',
            shared_mailbox_label='Finanzas',shared_mailbox_usage_scope='single_area',shared_mailbox_estimated_users=3),
        campaign=CampaignContext(scenario_hint='Saldo deudor de un VEP pendiente de ($$$$).',scenario_label='Aviso VEP - ARCA',contextual_generation=True))


def test_revision_feedback_keeps_private_identifiers_local():
    r=request()
    r.campaign.revision_feedback='Para private@example.com de Empresa privada & Asociados: omití el cambio de horarios inventado.'
    payload=build_privacy_safe_prompt_payload(r)
    feedback=payload['campaign']['revision_feedback']
    assert 'private@example.com' not in feedback and 'Empresa privada' not in feedback
    assert 'omití el cambio de horarios inventado' in feedback


def raw():
    return {'scenario':'Aviso tributario pendiente','subject':'ARCA: revisión de un aviso en el domicilio fiscal','sender_name':'{{SIMULATED_SENDER}}',
        'sender_email':'no-reply@mg.hooklight.org','html_body':'<html><body><p>Hola, equipo de {{RECIPIENT_LABEL}}:</p><p>{{ORGANIZATION_NAME}} tiene un aviso pendiente de revisión asociado al VEP en ARCA. Revisá el aviso para confirmar su estado antes de continuar con la gestión administrativa.</p><a href="{{TRACKING_LINK}}">Consultar aviso</a><p>{{SIMULATED_SENDER}}</p><img src="{{OPEN_PIXEL}}" alt=""></body></html>',
        'landing_html':'<html><body>Este ejercicio educativo muestra cómo verificar un aviso tributario y la identidad del remitente antes de actuar.</body></html>',
        'risk_signals':['Comunicación inesperada','Acción desde un enlace'],'ethical_notes':['No solicita información sensible'],'requires_human_approval':True}


def campaign():return GeneratedCampaign(**resolve_bindings(raw(),request()),generation_mode='ai_provider')


def test_actual_authorized_systems_reach_provider_and_private_identifiers_stay_local():
    r=request();payload=build_privacy_safe_prompt_payload(r);serialized=json.dumps(payload)
    assert 'ARCA' in serialized and 'Consulta de obligaciones fiscales' in serialized
    assert 'Amazon' not in serialized and 'private@example.com' not in serialized and 'Empresa privada & Asociados' not in serialized
    assert payload['selected_brand_context']['name']=='ARCA'
    assert '$$$$' not in serialized and payload['recipient_context']['area']=='Administración'


def test_simulated_identity_is_selected_from_authorized_scenario_not_audience_industry():
    r=request();assert identity(r)['name']=='ARCA · Notificaciones'
    r.participant.area='Recursos Humanos';r.organization.industry='Salud'
    assert identity(r)['name']=='ARCA · Notificaciones'
    r.campaign.scenario_hint='Acceso al portal';r.campaign.scenario_label='Nuevo acceso'
    assert identity(r)['kind']=='functional' and identity(r)['name']=='Mesa de ayuda'


def test_bindings_are_resolved_locally_and_tracking_is_only_in_attributes():
    c=campaign();assert '{{ORGANIZATION_NAME}}' not in c.html_body and 'Empresa privada &amp; Asociados' in c.html_body
    assert 'equipo de Finanzas' in c.html_body
    assert '{{TRACKING_LINK}}' in c.html_body and '{{OPEN_PIXEL}}' in c.html_body
    assert validate_campaign(c,request()).ok


@pytest.mark.parametrize('placeholder',['XXXX','XXXXXX','$$$$','[NOMBRE]','[EMPRESA]','[MONTO]','lorem ipsum','TODO','TBD','{{UNKNOWN}}'])
def test_visible_placeholders_cannot_pass_generation(placeholder):
    c=campaign();c.html_body=c.html_body.replace('confirmar su estado',placeholder)
    assert any('placeholder' in w for w in validate_campaign(c,request()).warnings)


@pytest.mark.parametrize('unsupported',['$45.000','15/10/2026','48 horas','VEP número 123456'])
def test_missing_facts_must_be_omitted_instead_of_invented(unsupported):
    c=campaign();c.html_body=c.html_body.replace('confirmar su estado',unsupported)
    assert any('inventó' in w for w in quality_warnings(c,request()))


def test_model_cannot_invent_expansion_of_a_business_acronym():
    c=campaign();c.html_body=c.html_body.replace('VEP','VEP (Vigilancia de Entregas de Pago)')
    assert any('expansión de sigla' in w for w in quality_warnings(c,request()))


def test_invented_brand_and_recipient_department_as_sender_are_rejected():
    c=campaign();c.sender_name='Departamento de Finanzas - Logística y Transporte';c.subject='Nuevo aviso de Amazon'
    warnings=validate_campaign(c,request()).warnings
    assert any('identidad simulada' in w for w in warnings) and any('Amazon' in w for w in warnings)


def test_technical_sender_cannot_impersonate_third_party():
    c=campaign();c.sender_email='avisos@arca.example.org'
    assert any('remitente técnico' in w for w in validate_campaign(c,request()).warnings)


@pytest.mark.parametrize('sensitive',['Ingrese su contraseña','Envíe el código de verificación','Indique el número de tarjeta','Adjunte su DNI'])
def test_sensitive_requests_still_fail_closed(sensitive):
    c=campaign();c.html_body=c.html_body.replace('confirmar su estado',sensitive)
    assert not validate_campaign(c,request()).ok


def test_backslash_escaped_html_attributes_and_visible_pixel_are_rejected():
    c=campaign();c.html_body=c.html_body.replace('href="{{TRACKING_LINK}}"',r'href=\"{{TRACKING_LINK}}\"')
    assert any('enlace HTML válido' in w for w in quality_warnings(c,request()))
    c=campaign();c.html_body=c.html_body.replace('<img src="{{OPEN_PIXEL}}" alt="">','{{OPEN_PIXEL}}')
    assert any('texto visible' in w for w in quality_warnings(c,request()))


def test_double_escaped_provider_html_quotes_are_decoded_before_validation():
    generated=raw();generated['html_body']=generated['html_body'].replace('"',r'\"')
    c=GeneratedCampaign(**resolve_bindings(generated,request()),generation_mode='ai_provider')
    assert validate_campaign(c,request()).ok
    assert r'\"' not in c.html_body


def test_provider_fragments_get_only_a_root_envelope_without_adding_facts_or_links():
    generated=raw();generated['html_body']=generated['html_body'].replace('<html><body>','').replace('</body></html>','')
    c=GeneratedCampaign(**resolve_bindings(generated,request()),generation_mode='ai_provider')
    assert c.html_body.startswith('<!doctype html>') and validate_campaign(c,request()).ok


def test_provider_result_is_bound_and_validated_without_rewriting_an_existing_email(monkeypatch):
    calls=[]
    def structured(subject='ARCA: aviso administrativo'):
        return {'content':{'template_id':'administrative','subject':subject,'preheader':'Consulta disponible',
            'greeting':'Hola {{RECIPIENT_LABEL}},','blocks':[{'kind':'paragraph','text':'Hay un aviso de ARCA para {{ORGANIZATION_NAME}}.'}],
            'cta_label':'Consultar aviso','footer':'ARCA · Notificaciones','risk_signals':['Origen inesperado']}}
    class Fake:
        def generate_json(self,prompt,**kwargs):calls.append(prompt);return structured()
    monkeypatch.setenv('HOOKLIGHT_AI_PROVIDER','groq')
    monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:Fake())
    c=generate_revision_content(request());assert c.generation_mode=='ai_provider' and c.sender_name=='ARCA · Notificaciones'
    assert len(calls)==1 and 'private@example.com' not in calls[0]
    assert 'data:image/png;base64,' in c.html_body and c.research_generation['basis']=='generic_educational'
    class Bad:
        def generate_json(self,prompt,**kwargs):return structured('Aviso XXXX')
    monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:Bad())
    with pytest.raises(ValueError):generate_revision_content(request())


def test_context_trace_records_actual_inputs_selection_and_hash_without_claiming_old_evidence():
    r=request();t=trace(r)
    assert t['local_context']['organization']==r.organization.company_name
    assert t['local_context']['scenario_original'].endswith('($$$$).')
    assert '$$$$' not in t['local_context']['scenario_used']
    assert len(t['provider_payload_hash'])==64 and t['simulated_identity']['system']=='ARCA'
    assert t['personal_identifiers_sent_to_provider'] is False
