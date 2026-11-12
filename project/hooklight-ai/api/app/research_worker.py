"""Server-only public research. The DB role cannot approve or send anything."""
import asyncio
from contextlib import contextmanager
import logging
import os
from uuid import NAMESPACE_URL,uuid4,uuid5
from .runtime_config import is_local_environment
from .phishing_research import investigate,PUBLISHERS
from .brand_reference import validate_url
from .research_catalog import brand_policy
from .research_v2 import CuratedReference,normalized
from .research_contracts import evidence_hash

logger=logging.getLogger(__name__)


def enabled():
    return (not is_local_environment() and os.getenv('HOOKLIGHT_SEARCH_PROVIDER','none').strip().lower()=='brave'
            and bool(os.getenv('BRAVE_SEARCH_API_KEY','').strip())
            and os.getenv('HOOKLIGHT_AI_PROVIDER','none').strip().lower()=='groq'
            and bool(os.getenv('GROQ_API_KEY','').strip()))


@contextmanager
def worker_cursor():
    if not enabled():raise RuntimeError('catalog_research_disabled')
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row,connect_timeout=5) as c:
        with c.cursor() as cur:
            cur.execute('SET LOCAL ROLE hooklight_research_runtime')
            cur.execute("SELECT set_config('hooklight.token_kind','catalog_research',true)")
            yield cur


def claim():
    with worker_cursor() as cur:
        cur.execute('''SELECT b.id::text,b.canonical_name,b.origin,b.scope,b.official_website,b.official_source,e.lease_token
          FROM brand_research_enrollment e JOIN brand_catalog b ON b.id=e.brand_id
          WHERE e.next_research_at<=now() AND (e.lease_until IS NULL OR e.lease_until<now())
          ORDER BY e.next_research_at,e.brand_id FOR UPDATE OF e SKIP LOCKED LIMIT 1''')
        brand=cur.fetchone()
        if not brand:return None
        if brand['lease_token']:
            cur.execute("UPDATE brand_catalog_research_runs SET status='lease_expired',finished_at=now(),error_code='lease_expired' WHERE id=%s AND status='researching'",(brand['lease_token'],))
        token=uuid4()
        cur.execute('''UPDATE brand_research_enrollment SET lease_token=%s,lease_until=now()+interval '20 minutes',
          last_research_status='researching',attempts=attempts+1,last_discovered_at=now(),last_error=NULL WHERE brand_id=%s''',(token,brand['id']))
        cur.execute("INSERT INTO brand_catalog_research_runs(id,brand_id,status) VALUES(%s,%s,'researching')",(token,brand['id']))
        cur.execute('SELECT alias FROM brand_aliases WHERE brand_id=%s ORDER BY normalized_alias',(brand['id'],))
        brand['names']=list(dict.fromkeys([brand['canonical_name']]+[r['alias'] for r in cur.fetchall()]))[:3]
        if normalized(brand['canonical_name'])=='arca':brand['names']=['ARCA','AFIP']
        return {**brand,'lease_token':str(token)}


def acceptable(reference,brand):
    if reference is None:return None
    ref=CuratedReference.model_validate(reference.model_dump(mode='json') if isinstance(reference,CuratedReference) else reference)
    if (str(ref.brand_id)!=brand['id'] or ref.verification!='documented' or ref.reviewed_by or ref.reviewed_at
            or ref.case_type!='documented_case' or ref.channel!='email'):
        return None
    if ref.country_code!='AR' and not brand_policy(brand)['international_pattern_allowed']:return None
    # Validate both locations again at the persistence boundary.
    for source in ref.sources:
        validate_url(source.url,list(PUBLISHERS));validate_url(source.final_url,list(PUBLISHERS))
    return ref


def finish(brand,outcome):
    reference=acceptable(outcome.get('reference'),brand)
    failed=outcome.get('status')=='failed'
    status='failed' if failed else 'pending_human_review' if reference else 'generic'
    error='investigation_failed' if failed else None
    with worker_cursor() as cur:
        cur.execute('SELECT lease_token::text FROM brand_research_enrollment WHERE brand_id=%s FOR UPDATE',(brand['id'],))
        current=cur.fetchone()
        if not current or current['lease_token']!=brand['lease_token']:return {'status':'lease_lost','brand_id':brand['id']}
        rid=None
        if reference and not failed:
            cur.execute('''INSERT INTO brand_phishing_references(id,brand_id,content_hash,document,created_by,ingestion_origin)
              VALUES(%s,%s,%s,%s::jsonb,NULL,'catalog_research') ON CONFLICT DO NOTHING''',
              (reference.reference_id,reference.brand_id,evidence_hash(reference),reference.model_dump_json()))
            cur.execute('''SELECT id::text FROM brand_phishing_references WHERE brand_id=%s
              AND document->>'case_fingerprint'=%s AND document->>'verification'<>'human_reviewed' ''',
              (brand['id'],reference.case_fingerprint))
            saved=cur.fetchone()
            if not saved:raise RuntimeError('pending_reference_not_saved')
            rid=saved['id']
        sources={s.url:s for s in reference.sources} if reference else {}
        candidates={c['url']:c for c in outcome.get('candidates',[])}
        for source in sources.values():candidates.setdefault(source.url,{'url':source.url,'publisher':source.publisher})
        for url,candidate in list(candidates.items())[:20]:
            validate_url(url,list(PUBLISHERS))
            source=sources.get(url)
            cur.execute('''INSERT INTO brand_research_candidates(id,brand_id,url,publisher,status,reason,
                final_url,content_sha256,published_on,retrieved_at,date_status)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(brand_id,url) DO UPDATE SET
                status=CASE WHEN EXCLUDED.status='retrieved' THEN 'retrieved' ELSE brand_research_candidates.status END,
                final_url=COALESCE(EXCLUDED.final_url,brand_research_candidates.final_url),
                content_sha256=COALESCE(EXCLUDED.content_sha256,brand_research_candidates.content_sha256),
                published_on=CASE WHEN EXCLUDED.status='retrieved' THEN EXCLUDED.published_on ELSE brand_research_candidates.published_on END,
                retrieved_at=COALESCE(EXCLUDED.retrieved_at,brand_research_candidates.retrieved_at),
                date_status=CASE WHEN EXCLUDED.status='retrieved' THEN EXCLUDED.date_status ELSE brand_research_candidates.date_status END''',
              (uuid5(NAMESPACE_URL,brand['id']+url),brand['id'],url,candidate['publisher'],
               'retrieved' if source else 'pending_verification','Pendiente de revisión humana.' if source else 'Candidata de emisor admitido; no acredita un caso.',
               source.final_url if source else None,source.content_sha256 if source else None,source.published_on if source else None,
               source.retrieved_at if source else None,source.date_status if source else 'not_verified'))
        cur.execute('''UPDATE brand_catalog_research_runs SET finished_at=now(),status=%s,reference_id=%s,queries=%s,error_code=%s
          WHERE id=%s AND status='researching' ''',(status,rid,min(3,max(0,outcome.get('queries',0))),error,brand['lease_token']))
        cur.execute('''UPDATE brand_research_enrollment SET lease_token=NULL,lease_until=NULL,last_research_status=%s,
          last_error=%s,next_research_at=now()+(CASE WHEN %s THEN interval '15 minutes' ELSE interval '24 hours' END)
          WHERE brand_id=%s''',(status,error,failed,brand['id']))
    return {'status':status,'brand_id':brand['id'],'reference_id':rid,'basis':'generic_educational',
            'selection_policy':'latest-approved-case-v1'}


def process_one():
    # Check before any DB or network call, including when invoked directly.
    if not enabled():return {'status':'disabled'}
    brand=claim()
    if not brand:return {'status':'idle'}
    try:return finish(brand,investigate(brand))
    except Exception:
        # Never persist/log provider text, publication bodies, secrets or invented evidence.
        logger.warning('Catalog research attempt failed; brand_id=%s',brand['id'])
        return finish(brand,{'status':'failed','reference':None,'queries':0})


async def run_worker(stop_event):
    while not stop_event.is_set() and enabled():
        try:result=await asyncio.to_thread(process_one)
        except Exception:
            logger.warning('Catalog research storage unavailable; retrying later')
            result={'status':'failed'}
        delay=60 if result['status'] in {'idle','failed'} else 1
        try:await asyncio.wait_for(stop_event.wait(),timeout=delay)
        except asyncio.TimeoutError:pass
