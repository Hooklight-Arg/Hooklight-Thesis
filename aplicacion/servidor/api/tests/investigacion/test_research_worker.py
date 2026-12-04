import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from app import research_worker as worker
from app.search_provider import BravePublicationSearch,SearchProviderError,get_publication_search_provider,NoPublicationSearch
from app.research_catalog import brand_policy
from app.research_v2 import normalized
from app.research_seeds import matching_seeds
from app.phishing_research import PUBLISHERS,discover_candidates
from app.brand_reference import validate_url
from test_research_v2 import approved_reference


def configure(monkeypatch,environment='production'):
    for name,value in {'HOOKLIGHT_ENVIRONMENT':environment,'HOOKLIGHT_SEARCH_PROVIDER':'brave','BRAVE_SEARCH_API_KEY':'fixture-only',
                       'HOOKLIGHT_AI_PROVIDER':'groq','GROQ_API_KEY':'fixture-only'}.items():monkeypatch.setenv(name,value)


@pytest.mark.parametrize('environment',['local','LOCAL',' local ',''])
def test_local_blocks_worker_before_database_and_network(monkeypatch,environment):
    configure(monkeypatch,environment)
    claim=Mock();monkeypatch.setattr(worker,'claim',claim)
    assert worker.process_one()=={'status':'disabled'}
    claim.assert_not_called()
    network=Mock();monkeypatch.setattr('urllib.request.urlopen',network)
    with pytest.raises(SearchProviderError):BravePublicationSearch().search('Marca pública')
    assert isinstance(get_publication_search_provider(),NoPublicationSearch)
    network.assert_not_called()


@pytest.mark.parametrize('missing',['BRAVE_SEARCH_API_KEY','GROQ_API_KEY','HOOKLIGHT_SEARCH_PROVIDER','HOOKLIGHT_AI_PROVIDER'])
def test_missing_configuration_cannot_start_worker(monkeypatch,missing):
    configure(monkeypatch);monkeypatch.delenv(missing)
    assert not worker.enabled()


def test_nonlocal_starts_with_only_required_provider_settings(monkeypatch):
    configure(monkeypatch)
    assert worker.enabled()


def test_worker_rejects_approval_foreign_local_brand_and_other_channels():
    ref=approved_reference('BBVA Argentina').model_copy(update={'verification':'documented','reviewed_by':None,'reviewed_at':None})
    brand={'id':str(ref.brand_id),'canonical_name':'BBVA Argentina','origin':'Argentina','scope':'Nacional'}
    # Fixtures use an unadmitted example.org source; approval still rejected before URL handling.
    assert worker.acceptable(approved_reference(),brand) is None
    assert worker.acceptable(ref.model_copy(update={'country_code':'ES','case_fingerprint':None}),brand) is None
    assert worker.acceptable(ref.model_copy(update={'channel':'sms','case_fingerprint':None}),brand) is None
    assert worker.acceptable(ref.model_copy(update={'case_type':'general_alert'}),brand) is None


def test_worker_accepts_foreign_pattern_only_for_global_catalog_brand():
    ref=approved_reference('Adobe',country='US')
    source=ref.sources[0].model_copy(update={'url':'https://www.fiscales.gob.ar/fixture/','final_url':'https://www.fiscales.gob.ar/fixture/'})
    ref=ref.model_copy(update={'verification':'documented','reviewed_by':None,'reviewed_at':None,'sources':(source,),'case_fingerprint':None})
    brand={'id':str(ref.brand_id),'canonical_name':'Adobe','origin':'Internacional','scope':'Internacional'}
    assert worker.acceptable(ref,brand).country_code=='US'
    assert worker.acceptable(ref,{**brand,'scope':'Nacional'}) is None


def test_curated_catalog_same_shape_all_issuers_admitted():
    root=Path(__file__).parents[2]/'app'
    entries=json.loads((root/'research_discovery_catalog.json').read_text(encoding='utf-8'))
    assert len(entries)>20
    for row in entries:
        assert set(row)=={'names','url'} and row['names']
        validate_url(row['url'],list(PUBLISHERS))
    for brand in ['ARCA','Banco Galicia','BBVA Argentina','Mercado Pago','Ualá','Personal','Movistar Argentina','Claro Argentina',
                  'Aguas Mendocinas (AYSAM)','Carrefour Argentina','Jumbo Argentina','Disco Argentina']:
        assert any(normalized(brand) in {normalized(n) for n in r['names']} for r in entries)


def test_admitted_issuer_clause_fits_brave_without_truncation(monkeypatch):
    provider=Mock();provider.search.return_value=[]
    monkeypatch.setattr('app.phishing_research.get_publication_search_provider',lambda:provider)
    discover_candidates({'canonical_name':'Banco de prueba','names':['Banco de prueba'],'official_website':'https://www.uala.com.ar'})
    query=provider.search.call_args.args[0]
    assert len(query)<600 and query.endswith(')') and 'site:uala.com.ar' in query


def test_application_lifespan_starts_server_worker_from_environment(monkeypatch):
    import asyncio
    from app import main
    configure(monkeypatch)
    monkeypatch.setattr(main,'validate_startup_configuration',lambda:None)
    monkeypatch.setattr(main,'is_local_environment',lambda:False)
    monkeypatch.setattr(main,'local_delivery_worker_enabled',lambda:False)
    monkeypatch.setattr(main,'workbook_path',lambda:None)
    monkeypatch.setattr('app.authority_notifications.enabled',lambda:False)
    async def exercise():
        started=asyncio.Event();finished=asyncio.Event()
        async def fake_worker(stop):
            started.set();await stop.wait();finished.set()
        monkeypatch.setattr(worker,'run_worker',fake_worker)
        async with main.lifespan(main.app):await asyncio.wait_for(started.wait(),timeout=1)
        assert finished.is_set()
    asyncio.run(exercise())
