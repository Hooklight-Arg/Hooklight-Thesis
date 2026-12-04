"""F1 synthetic brand-domain regressions; no real messages or database access."""
import json
from pathlib import Path

import pytest

from app.models import EmailAnalysisRequest
from app.risk_signals import brand_reasons, brand_domains

DATA = json.loads((Path(__file__).parent.parent/'fixtures/guard_f1_domains.json').read_text(encoding='utf-8'))
CATALOG = DATA['catalog']
BRAND_SIGNALS = {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch','lookalike_domain'}


def codes(payload, brands=CATALOG):
    return {r.code for r in brand_reasons(payload,payload.links,brands)}


@pytest.mark.parametrize('case', DATA['notices'], ids=lambda r:r['id'])
def test_thirty_legitimate_notices_have_no_brand_signals(case):
    assert not BRAND_SIGNALS & codes(EmailAnalysisRequest(**case['payload']))


@pytest.mark.parametrize('name', DATA['names'])
def test_fifteen_foreign_senders_still_alert(name):
    payload = EmailAnalysisRequest(sender=f'{name} <aviso@suplantacion-qa.example>',
                                  links=['https://suplantacion-qa.example/'])
    assert {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes(payload)


@pytest.mark.parametrize('name,domain', [
    ('Banco Nación','bna-com.ar'),('BBVA Argentina','bbva-ar.com'),
    ('Microsoft','micr0soft.com'),('ARCA','afip-gob.ar.com'),('Google','goog1e.com'),
])
def test_requested_lookalikes_keep_identity_and_similarity_alerts(name,domain):
    payload = EmailAnalysisRequest(sender=f'{name} <aviso@{domain}>',links=[f'https://{domain}/'])
    assert {'lookalike_domain','brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes(payload)


@pytest.mark.parametrize('brand', CATALOG, ids=lambda b:b['canonical_name'])
@pytest.mark.parametrize('prefix', ['', 'avisos.'])
def test_official_domain_of_any_catalog_brand_is_never_a_lookalike(brand,prefix):
    for domain in brand_domains(brand):
        payload = EmailAnalysisRequest(sender=f"{brand['canonical_name']} <aviso@{prefix}{domain}>",
                                      links=[f'https://{prefix}{domain}/'])
        assert 'lookalike_domain' not in codes(payload)


def test_unrelated_official_domain_is_not_an_identity_exception():
    payload = EmailAnalysisRequest(sender='Banco Nación <aviso@bbva.com.ar>',links=['https://bbva.com.ar/'])
    assert {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes(payload)
    assert 'lookalike_domain' not in codes(payload)


def test_relationship_is_data_driven_without_vendor_names():
    brand = dict(id='synthetic',canonical_name='Servicio QA',official_website='https://qa-old.test',
                 family_id='qa-family',family_domains=['qa-old.test','qa-new.test'],
                 tracking_domains=['qa-track.test'])
    payload = EmailAnalysisRequest(sender='Servicio QA <aviso@sub.qa-new.test>',
                                  links=['https://qa-old.test/','https://qa-track.test/'])
    assert not BRAND_SIGNALS & codes(payload,[brand])
    assert 'marketing_tracking' in codes(payload,[brand])
    # A family label or a vendor-looking name alone does not grant any roots.
    del brand['family_domains']
    assert 'brand_sender_mismatch' in codes(payload,[brand])


@pytest.mark.parametrize('domain', ['qa-track.test','sub.qa-track.test','qa-track.test.attacker.test'])
def test_tracking_is_exact_and_never_a_sender_identity(domain):
    brand = dict(id='qa',canonical_name='Servicio QA',official_website='https://qa-old.test',
                 family_domains=['qa-old.test'],tracking_domains=['qa-track.test'])
    payload = EmailAnalysisRequest(sender=f'Servicio QA <aviso@{domain}>',links=['https://qa-track.test/'])
    assert {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'} <= codes(payload,[brand])


@pytest.mark.parametrize('name,official_domain', [('ARCA','afip.gob.ar'),('Microsoft','outlook.com'),('Google','google.com')])
def test_official_name_inside_foreign_suffix_is_not_official(name,official_domain):
    payload = EmailAnalysisRequest(sender=f'{name} <aviso@{official_domain}.attacker.test>',
                                  links=[f'https://{official_domain}.attacker.test/'])
    assert {'brand_sender_mismatch','brand_link_mismatch','lookalike_domain'} <= codes(payload)
