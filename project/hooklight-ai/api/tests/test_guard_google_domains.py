"""Synthetic regression cases; no real message payloads or DB access."""
import pytest

from app.models import EmailAnalysisRequest
from app.risk_signals import brand_reasons
from app.risk_engine import analyze_email_risk


REGIONAL = dict(id='google-region', canonical_name='Google', aliases=[],
                official_website='https://www.google.com.ar/', official_email='avisos@google.com.ar',
                family_domains=['google.com','google.com.ar'], tracking_domains=['c.gle'])
SERVICE = dict(id='google-service', canonical_name='Google Gemini', aliases=[],
               official_website='https://gemini.google.com/', official_email='avisos@gemini.google.com',
               family_domains=['google.com','google.com.ar'], tracking_domains=['c.gle'])
CLOUD = dict(id='google-cloud', canonical_name='Google Cloud', aliases=[],
             official_website='https://cloud.google.com/', official_email='avisos@cloud.google.com',
             family_domains=['google.com','google.com.ar'], tracking_domains=['c.gle'])
MISMATCH = {'brand_sender_mismatch', 'display_brand_mismatch', 'brand_link_mismatch', 'lookalike_domain'}


@pytest.mark.parametrize('catalog', [[REGIONAL], [SERVICE], [CLOUD], [SERVICE, REGIONAL, CLOUD]])
@pytest.mark.parametrize('name', ['Google', 'Google Cloud', 'Google Gemini'])
def test_official_google_sender_and_sibling_service_links(catalog, name):
    payload=EmailAnalysisRequest(sender=f'{name} <avisos@google.com>',
        subject='Información del servicio', body='Resumen informativo disponible.',
        links=['https://cloud.google.com/consulta', 'https://policies.google.com/terms',
               'https://gemini.google.com/', 'https://www.google.com.ar/', 'https://c.gle/synthetic'])
    assert not (MISMATCH & {r.code for r in brand_reasons(payload, payload.links, catalog)})


@pytest.mark.parametrize('domain', ['google-security.com', 'goog1e.com', 'google.com.attacker.test',
                                     'notgoogle.com', 'cloud.google.com.attacker.test'])
@pytest.mark.parametrize('catalog', [[REGIONAL], [SERVICE], [CLOUD]])
def test_google_impostor_keeps_brand_signals(domain, catalog):
    name=catalog[0]['canonical_name']
    payload=EmailAnalysisRequest(sender=f'{name} <avisos@{domain}>', links=[f'https://{domain}/consulta'])
    reasons=brand_reasons(payload, payload.links, catalog)
    codes={r.code for r in reasons}
    assert {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes
    assert sum(r.weight for r in reasons)>0
    if domain=='goog1e.com':
        assert 'lookalike_domain' in codes


def test_official_google_sender_does_not_excuse_foreign_link():
    payload=EmailAnalysisRequest(sender='Google Cloud <avisos@google.com>',
                                links=['https://attacker.test/consulta'])
    reasons=brand_reasons(payload, payload.links, [REGIONAL, CLOUD])
    assert 'brand_link_mismatch' in {r.code for r in reasons}
    assert 'brand_sender_mismatch' not in {r.code for r in reasons}


@pytest.mark.parametrize('domain', ['c.gle','c.gle.attacker.test'])
def test_google_tracking_host_is_not_a_trusted_sender(domain):
    payload=EmailAnalysisRequest(sender=f'Google <avisos@{domain}>',links=['https://c.gle/synthetic'])
    codes={r.code for r in brand_reasons(payload,payload.links,[REGIONAL])}
    assert {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes


def test_google_tracking_does_not_excuse_other_brand_or_foreign_host():
    other=dict(id='other',canonical_name='Empresa QA',official_website='https://empresa.test',official_email='')
    for brand,sender in ((REGIONAL,'Google <avisos@google.com>'),(other,'Empresa QA <avisos@empresa.test>')):
        link='https://c.gle.attacker.test/' if brand is REGIONAL else 'https://c.gle/synthetic'
        payload=EmailAnalysisRequest(sender=sender,links=[link])
        assert 'brand_link_mismatch' in {r.code for r in brand_reasons(payload,payload.links,[brand])}


@pytest.mark.parametrize('brand', [
    dict(id='other',canonical_name='Portal QA',official_website='https://sites.google.com/portal',official_email=''),
    dict(id='wrong',canonical_name='Google',official_website='https://google.com.attacker.test',official_email=''),
    dict(id='regional',canonical_name='Empresa QA',official_website='https://empresa.com.ar',official_email=''),
])
def test_no_automatic_parent_or_regional_domain_inference(brand):
    domain='empresa.com' if brand['id']=='regional' else 'google.com'
    payload=EmailAnalysisRequest(sender=f"{brand['canonical_name']} <avisos@{domain}>")
    assert 'brand_sender_mismatch' in {r.code for r in brand_reasons(payload,[],[brand])}


def test_google_alignment_does_not_suppress_other_risk(monkeypatch):
    monkeypatch.setattr('app.risk_signals.catalog',lambda:([REGIONAL,SERVICE,CLOUD],'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce',lambda result,payload:result)
    result=analyze_email_risk(EmailAnalysisRequest(sender='Google <avisos@google.com>',
        body='Ingrese su contraseña ahora.', attachments=['aviso.pdf.exe']))
    codes={r.code for r in result.reasons}
    assert not (MISMATCH & codes)
    assert {'sensitive_request','dangerous_attachment'} <= codes
    assert result.risk_score>=50
