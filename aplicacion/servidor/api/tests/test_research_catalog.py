"""Fictitious evidence only; the catalog suite never approves real references."""
from datetime import date
from unittest.mock import Mock
from uuid import uuid4
import pytest
from app.research_catalog import brand_policy,reference_recency,selection_rank,selection_trace
from app.research_v2 import eligible
from app.research_repository import select_reference
from app.research_contracts import evidence_hash
from test_research_v2 import approved_reference,request


def dated(ref,publication=None,attack=None):
    source=ref.sources[0].model_copy(update={'published_on':publication,'date_status':'published' if publication else 'not_stated'})
    return ref.model_copy(update={'reference_id':uuid4(),'sources':(source,),'attack_date':attack})


def test_newest_beats_context_affinity_and_review_recency():
    old=dated(approved_reference(scenario='Administración Comercio Responsable de pagos'),date(2020,1,1))
    new=dated(approved_reference(scenario='Otro proceso documentado'),date(2026,1,1))
    unknown=approved_reference(scenario='Administración Comercio Responsable de pagos')
    cursor=Mock();cursor.fetchall.return_value=[{'document':r.model_dump(mode='json'),'content_hash':evidence_hash(r)} for r in (old,new,unknown)]
    # Rebuild case fingerprint after fictitious content changes.
    from app.research_v2 import CuratedReference
    for row in cursor.fetchall.return_value:
        row['document']['case_fingerprint']=None
        r=CuratedReference.model_validate(row['document']);row.update(document=r.model_dump(mode='json'),content_hash=evidence_hash(r))
    selected=select_reference(cursor,Mock(),{'id':str(new.brand_id),'canonical_name':'Marca sintética'},request())
    assert selected.reference_id==new.reference_id
    assert 'LIMIT 40' not in cursor.execute.call_args.args[0]


def test_observed_attack_date_precedes_republication_date():
    ref=dated(approved_reference(),date(2026,1,1),date(2020,1,1))
    assert reference_recency(ref)==(date(2020,1,1),'attack_date')
    newer_case=dated(approved_reference(),date(2024,1,1))
    assert selection_rank(newer_case)>selection_rank(ref)


def test_unknown_future_and_retrieval_dates_do_not_claim_recency():
    ref=dated(approved_reference(),date(2099,1,1),date(2098,1,1))
    assert reference_recency(ref)==(None,'not_stated')
    assert selection_trace(ref)['date'] is None


@pytest.mark.parametrize('brand,international',[
    ({'canonical_name':'Nueva SaaS','origin':'Internacional','scope':'Global'},True),
    ({'canonical_name':'Nueva marca'},False),
    ({'canonical_name':'Banco regional','origin':'Mendoza','scope':'Mendoza'},False),
    ({'canonical_name':'BBVA Argentina','origin':'Internacional','scope':'Internacional'},False),
    ({'canonical_name':'ICBC Argentina','origin':'Internacional','scope':'Nacional'},False),
])
def test_catalog_policy_inherits_without_brand_allowlist(brand,international):
    policy=brand_policy(brand)
    ref=approved_reference(country='US')
    assert eligible(ref,brand['canonical_name'],policy) is international
    assert not eligible(ref.model_copy(update={'verification':'documented'}),brand['canonical_name'],policy)
    assert policy['target_country']=='AR' and policy['language']=='es-AR'


def test_automatic_discovery_is_shared_for_brand_without_seed(monkeypatch):
    from app.phishing_research import discover_candidates
    from app.models import EnrichmentSource
    provider=Mock();provider.search.return_value=[EnrichmentSource(url='https://www.fiscales.gob.ar/nueva-alerta/',title='Alerta',description=''),
        EnrichmentSource(url='https://untrusted.example/alert/',title='No admitida',description='')]
    monkeypatch.setattr('app.phishing_research.get_publication_search_provider',lambda:provider)
    result=discover_candidates({'canonical_name':'Marca recién incorporada','names':['Marca recién incorporada']})
    assert [c['url'] for c in result['candidates']]==['https://www.fiscales.gob.ar/nueva-alerta/']
    assert 'Marca recién incorporada' in provider.search.call_args.args[0]


def test_newer_general_alert_does_not_displace_concrete_case(monkeypatch):
    from app import phishing_research as research
    old=dated(approved_reference('Marca sintética'),date(2020,1,1)).model_copy(update={'verification':'documented'})
    new=dated(approved_reference('Marca sintética'),date(2026,1,1)).model_copy(update={'case_type':'general_alert','verification':'insufficient'})
    refs={'https://example.org/old':old,'https://example.org/new':new}
    monkeypatch.setattr(research,'discover_candidates',lambda brand:{'candidates':[{'url':u} for u in refs],'queries':0,'warnings':[]})
    monkeypatch.setattr(research,'retrieve_publication',lambda url,roots:{'url':url,'final_url':url,
        'text':'Marca sintética Argentina phishing campaña detectado.',
        'content_sha256':('a' if url.endswith('old') else 'b')*64,'published_on':refs[url].sources[0].published_on})
    monkeypatch.setattr(research,'analyze_publications',lambda brand,docs:refs[docs[0]['url']])
    result=research.investigate({'canonical_name':'Marca sintética','names':['Marca sintética'],'id':str(old.brand_id)})
    assert result['reference'].reference_id==old.reference_id
