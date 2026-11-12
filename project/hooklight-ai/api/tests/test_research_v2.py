"""Fictitious unit evidence; no real reference is approved by these tests."""
from datetime import datetime,timezone
from uuid import uuid4
from unittest.mock import Mock
import json
import pytest
from pydantic import ValidationError
from app.research_v2 import CuratedReference,PublicSource,PatternFeature,eligible,similarity,fingerprints,validate_argentina,parse_reference
from app.research_v2 import validate_generated_prose
from app.research_contracts import evidence_hash
from app.research_generation import generate_researched_content
from app.brand_visual_identity import visual_identity,apply_identity,safe_cached_logo
from app.educational_templates import validate_safe_email,EducationalEmail,render_email
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext


def approved_reference(name='Marca sintética',scenario='Aviso tributario para revisar documentación.',country='AR'):
    now=datetime.now(timezone.utc)
    source=PublicSource(title='Publicación ficticia de prueba',publisher='Fixture',url='https://example.org/publication',final_url='https://example.org/publication',
        retrieved_at=now,published_on=None,date_status='not_stated',content_sha256='a'*64,paraphrase='Escenario ficticio exclusivo para pruebas.',locator='normalized-text:0:20',
        text_fingerprints=fingerprints('Esta oración de prueba tiene suficientes palabras únicas para detectar reproducción literal de una publicación.'))
    return CuratedReference(reference_id=uuid4(),brand_id=uuid4(),documented_brand=name,country='Argentina' if country=='AR' else 'Exterior',country_code=country,
        channel='email',case_type='documented_case',title='Caso ficticio',summary=scenario,verification='human_reviewed',reviewed_by=uuid4(),reviewed_at=now,
        review_notes='Fixture aislada, no aprobación de una referencia real.',analysis_method='curated_paraphrase',sources=(source,),
        features=tuple(PatternFeature(key=kind,kind=kind,description=description,source_index=0,locator='normalized-text:0:20',witness_sha256='b'*64)
            for kind,description in [('scenario',scenario),('technique','Suplantación de identidad.'),('warning','Origen inesperado.')]))


def request(name='BBVA Argentina',area='Administración',role='Responsable de pagos'):
    return CampaignGenerationRequest(organization=OrganizationContext(company_name='Empresa ficticia Mendoza',industry='Comercio',authorized_brand_names=[name],
        system_names=[name],preferred_brand_name=name),participant=ParticipantContext(first_name='Persona ficticia',email='prueba@example.invalid',area=area,role=role),
        campaign=CampaignContext(contextual_generation=True,scenario_hint='Consulta operativa de '+name))


def test_reference_gate_country_channel_and_pending():
    ref=approved_reference('BBVA Argentina')
    assert eligible(ref,'BBVA Argentina')
    assert not eligible(ref.model_copy(update={'verification':'documented'}),'BBVA Argentina')
    assert not eligible(ref.model_copy(update={'country_code':'ES'}),'BBVA Argentina')
    assert not eligible(ref.model_copy(update={'channel':'sms'}),'BBVA Argentina')
    assert eligible(ref.model_copy(update={'country_code':'US'}),'Microsoft 365')
    provider=Mock()
    with pytest.MonkeyPatch.context() as p:
        p.setattr('app.research_generation.get_ai_provider',provider)
        with pytest.raises(ValueError):generate_researched_content(request(),ref.model_copy(update={'verification':'documented'}),'online')
        provider.assert_not_called()


def test_no_literal_store_and_hashes_are_stable():
    ref=approved_reference();value=ref.model_dump(mode='json')
    assert 'excerpt' not in value['sources'][0] and 'evidence' not in value['features'][0]
    assert evidence_hash(parse_reference(value))==evidence_hash(ref)
    value['sources'][0]['excerpt']='copied'
    with pytest.raises(ValidationError):CuratedReference.model_validate(value)


@pytest.mark.parametrize('text',['Consultá EUR 20','El trámite requiere un IBAN','Validación ante SUNAT','Pago en Madrid'])
def test_argentina_rejects_foreign_context(text):
    with pytest.raises(ValueError):validate_argentina(text)


def test_similarity_detects_copy_without_retaining_source():
    ref=approved_reference()
    assert similarity('Esta oración de prueba tiene suficientes palabras únicas para detectar reproducción literal de una publicación.',ref)['blocked']
    assert not similarity('Consultá la novedad operativa de tu equipo.',ref)['blocked']


@pytest.mark.parametrize('text',['Acceder al portal con sus credenciales habituales.','Verificar CUIT y datos bancarios.','Revise la lista adjunta.','Disponible únicamente dentro de la red corporativa.','El martes 15 de noviembre habrá una inspección.'])
def test_generated_prose_rejects_sensitive_actions_and_invented_mechanisms(text):
    with pytest.raises(ValueError):validate_generated_prose(text)


def test_keyless_discovery_only_reads_admitted_feeds_and_returns_candidates(monkeypatch):
    from app import research_feed_discovery as feeds
    feeds._cache.clear();calls=[]
    def fetch(url,roots,*args,**kwargs):
        calls.append(url)
        return {'url':url,'text':'<rss><item><title>BBVA phishing</title><link>https://www.fiscales.gob.ar/alerta-bbva/</link></item></rss>'}
    monkeypatch.setattr(feeds,'fetch_public',fetch)
    found=feeds.AdmittedFeedSearch().search('"BBVA" phishing Argentina')
    assert len(calls)==3 and all(url in feeds.FEEDS for url in calls)
    assert all(r.url=='https://www.fiscales.gob.ar/alerta-bbva/' for r in found)
    assert all(r.description=='' for r in found)


def test_verbatim_is_explicit_verified_and_never_calls_provider(monkeypatch):
    provider=Mock(side_effect=AssertionError('Verbatim aportado no llama IA'))
    monkeypatch.setattr('app.research_generation.get_ai_provider',provider)
    ref=approved_reference('BBVA Argentina')
    text='Esta oración de prueba tiene suficientes palabras únicas para detectar reproducción literal de una publicación.'
    campaign=generate_researched_content(request(),ref,'online',verbatim={'text':text,'subject':'BBVA Argentina · Consulta','cta':'Consultar'})
    assert campaign.generation_mode=='manual_verbatim' and campaign.requires_human_approval
    assert campaign.research_generation['composition_mode']=='verbatim'
    assert campaign.research_generation['provider_trace']['provider_payload'] is None
    assert campaign.research_generation['similarity_check']['intentional_verbatim']
    provider.assert_not_called()
    with pytest.raises(ValueError):generate_researched_content(request(),ref,'online',verbatim={'text':'Un texto distinto que no coincide con ninguna huella de la publicación.','subject':'BBVA Argentina','cta':'Consultar'})


@pytest.mark.parametrize('name',['ARCA','Banco Galicia','BBVA Argentina','Microsoft 365','Mercado Pago','EDEMSA','Personal','Movistar Argentina'])
def test_real_cached_logo_allowed_and_remote_or_forged_asset_rejected(name):
    profile=visual_identity(name)
    assert safe_cached_logo(profile['logo_data_url'])
    content=EducationalEmail(template_id='notification',subject='Consulta de '+name,greeting='Hola,',blocks=[{'kind':'paragraph','text':'Consultá la comunicación.'}],cta_label='Consultar',footer='Notificaciones',risk_signals=['Origen inesperado'])
    html=apply_identity(render_email(content,name),profile)
    validate_safe_email(html)
    assert name in html and profile['logo_data_url'] in html
    with pytest.raises(ValueError):validate_safe_email(html.replace(profile['logo_data_url'],'https://example.org/logo.png'))
    with pytest.raises(ValueError):validate_safe_email(html.replace(profile['logo_data_url'],'data:image/png;base64,YXR0YWNr'))


def test_case_changes_pattern_and_work_context_changes_adaptation(monkeypatch):
    seen=[]
    class Provider:
        def generate_json(self,prompt,**kwargs):
            payload=json.loads(prompt);seen.append(payload)
            ref=payload['documented_case'];area=payload['context']['recipient_context']['area'];role=payload['context']['recipient_context']['role']
            scenario=next(f['description'] for f in ref['features'] if f['kind']=='scenario')
            text=scenario+' Consulta para '+area+' y el rol '+role+'.'
            return {'content':{'template_id':'administrative','subject':'BBVA Argentina · Consulta operativa','preheader':'Novedad para tu equipo',
                'greeting':'Hola {{RECIPIENT_LABEL}},','blocks':[{'kind':'paragraph','text':text}],'cta_label':'Consultar comunicación','footer':'BBVA Argentina · Notificaciones','risk_signals':['Comunicación inesperada']},
                'adaptations':[{'feature_key':'scenario','component':'body','action':'recreated','explanation':'Contexto laboral argentino.', 'rendered_excerpt':scenario}]}
    monkeypatch.setenv('HOOKLIGHT_AI_PROVIDER','groq');monkeypatch.setattr('app.research_generation.get_ai_provider',lambda:Provider())
    first=approved_reference('BBVA Argentina',scenario='Revisión de seguridad pendiente.')
    second=approved_reference('BBVA Argentina',scenario='Comunicación documental disponible.')
    a=generate_researched_content(request(),first,'online')
    b=generate_researched_content(request(),second,'online')
    c=generate_researched_content(request(area='Compras',role='Analista de compras'),first,'online')
    assert 'Revisión de seguridad' in a.html_body and 'Comunicación documental' in b.html_body
    assert a.subject==b.subject and a.html_body!=b.html_body
    assert 'Compras' in c.html_body and 'Analista de compras' in c.html_body
    assert 'Revisión de seguridad' in c.html_body
    assert len(a.research_generation['adaptations'])==len(first.features)
    assert 'prueba@example.invalid' not in json.dumps(seen)
