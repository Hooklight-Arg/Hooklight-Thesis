"""Catalog-wide rendering, provenance, readability and asset boundaries."""
import pytest
from app import brand_visual_identity as visual
from app.educational_templates import EducationalEmail,render_email,validate_safe_email


def content():
    return EducationalEmail(template_id='notification',subject='Comunicación disponible',greeting='Hola,',
        blocks=[{'kind':'paragraph','text':'Consultá la comunicación de tu equipo.'}],
        cta_label='Consultar',footer='Notificaciones',risk_signals=['Origen inesperado'])


@pytest.mark.parametrize('name',[item['name'] for item in visual.manifest().values()])
def test_every_cached_catalog_brand_renders_a_safe_self_contained_readable_email(name):
    profile=visual.visual_identity(name)
    html=visual.apply_identity(render_email(content(),name),profile)
    validate_safe_email(html)
    assert 'Consultá la comunicación de tu equipo.' in html
    assert html.count('{{TRACKING_LINK}}')==html.count('{{OPEN_PIXEL}}')==1
    assert html.count(profile['logo_data_url'])==1
    assert visual.safe_cached_logo(profile['logo_data_url'])
    assert profile['official_email_template'] is False
    assert 'logo_data_url' not in visual.trace(profile)
    if profile['logo_background']=='#1e293b':assert profile['header_foreground']=='#ffffff'
    rgb=[int(profile['button_background'][i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    luminance=sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))
    ratio=1.05/(luminance+.05) if profile['button_foreground']=='#ffffff' else (luminance+.05)/.05
    assert ratio>=4.5


def test_unknown_brand_does_not_get_an_invented_logo_or_catalog_identity():
    assert visual.visual_identity('Servicio ficticio no catalogado') is None


def test_catalog_profile_cannot_reference_a_different_logo(monkeypatch):
    profiles=dict(visual.catalog_profiles());profiles['amazon']={**profiles['amazon'],'logo_sha256':'0'*64}
    monkeypatch.setattr(visual,'catalog_profiles',lambda:profiles)
    with pytest.raises(ValueError,match='perfil visual verificado'):visual.visual_identity('Amazon')


def test_cached_logo_bytes_are_verified_again_before_embedding(tmp_path,monkeypatch):
    item=visual.manifest()['amazon'];(tmp_path/item['file']).write_bytes(b'not a png')
    monkeypatch.setattr(visual,'ROOT',tmp_path)
    with pytest.raises(ValueError,match='huella'):visual.visual_identity('Amazon')


def test_catalog_brand_outside_original_eight_uses_typed_generation(monkeypatch):
    from app.campaign_generator import generate_campaign
    from test_brand_reference import request
    from app.ai_provider import AIProviderError
    calls=[]
    def generate(req,reference,strategy):
        calls.append(req)
        raise AIProviderError('Provider probe; no fallback transport')
    monkeypatch.setattr('app.research_generation.generate_researched_content',generate)
    with pytest.raises(AIProviderError):generate_campaign(request('Andreani'))
    assert len(calls)==1


def test_delivery_uses_only_the_runtimes_verified_logo_and_signed_tracking(monkeypatch):
    from uuid import UUID
    from app import local_tracking
    monkeypatch.setattr(local_tracking,'campaign_runtime_enabled',lambda:True)
    monkeypatch.setattr(local_tracking,'tracking_base_url',lambda:'https://qa.hooklight.example')
    monkeypatch.setattr(local_tracking,'_signed_url',lambda base,did,event,path:base+'/'+path+'?signature=qa')
    profile=visual.visual_identity('Andreani');original=visual.apply_identity(render_email(content(),'Andreani'),profile)
    rendered=local_tracking.render_local_delivery_html(original,UUID(int=1))
    url='https://qa.hooklight.example/intake/brand-logos/'+profile['logo_file']
    assert 'data:image/' not in rendered and rendered.count(url)==1
    assert 'https://qa.hooklight.example/open.gif?signature=qa' in rendered
    assert '{{TRACKING_LINK}}' not in rendered
    # A stored arbitrary remote image is still rejected before URL conversion.
    from app.local_tracking import LocalTrackingError
    with pytest.raises(LocalTrackingError):
        local_tracking.render_local_delivery_html(original.replace(profile['logo_data_url'],url),UUID(int=1))


@pytest.mark.parametrize('origin',['http://assets.example','https://assets.example/path','https://user:pass@assets.example','https://assets.example/?recipient=person'])
def test_configured_asset_origin_cannot_contain_credentials_paths_or_query(monkeypatch,origin):
    from app.runtime_config import brand_asset_base_url,RuntimeConfigurationError
    monkeypatch.setenv('HOOKLIGHT_BRAND_ASSET_BASE_URL',origin)
    with pytest.raises(RuntimeConfigurationError):brand_asset_base_url('https://qa.example')


def test_explicit_stable_asset_origin_keeps_recipient_tracking_separate(monkeypatch):
    from uuid import UUID
    from app import local_tracking
    monkeypatch.setenv('HOOKLIGHT_BRAND_ASSET_BASE_URL','https://assets.hooklight.example')
    monkeypatch.setattr(local_tracking,'campaign_runtime_enabled',lambda:True)
    monkeypatch.setattr(local_tracking,'tracking_base_url',lambda:'https://temporary.example')
    monkeypatch.setattr(local_tracking,'_signed_url',lambda base,did,event,path:base+'/'+path+'?signature=qa')
    profile=visual.visual_identity('OSDE');original=visual.apply_identity(render_email(content(),'OSDE'),profile)
    rendered=local_tracking.render_local_delivery_html(original,UUID(int=2))
    assert 'https://assets.hooklight.example/intake/brand-logos/'+profile['logo_file'] in rendered
    assert 'https://temporary.example/open.gif?signature=qa' in rendered
