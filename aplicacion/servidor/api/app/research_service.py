"""Research commands are separate from generation, approval and execution."""
import json
from datetime import datetime,timedelta,timezone
from uuid import UUID,uuid4
from pydantic import Field,field_validator
from . import auth
from .campaign_emails import _access,_campaign,_email
from .operator_repository import OperatorRepositoryError,_audit
from .research_contracts import Contract,evidence_hash
from .research_v2 import POLICY
from .research_repository import research_cursor,save_reference
from .phishing_research import investigate
from .brand_matching import normalize_brand_name


class ResearchInput(Contract):
    brand_id: UUID
    idempotency_key: UUID
    refresh: bool = False
    publication_urls: tuple[str,...] = Field(default=(),max_length=5)

    @field_validator('publication_urls')
    @classmethod
    def admitted_only(cls,values):
        from .phishing_research import PUBLISHERS
        from .brand_reference import validate_url,ReferenceError
        for value in values:
            try:validate_url(value,list(PUBLISHERS))
            except (ReferenceError,ValueError) as exc:raise ValueError('La publicación debe pertenecer a un emisor admitido y usar HTTPS público.') from exc
        return values


def authorized_brand(cursor,principal,campaign_id,email_id,brand_id):
    _campaign(cursor,campaign_id)
    _email(cursor,campaign_id,email_id)
    cursor.execute('''SELECT b.* FROM company_systems s JOIN brand_catalog b ON b.id=s.brand_id
        WHERE s.organization_id=%s AND s.brand_id=%s AND s.approval_status='approved' ''',(principal.organization_id,brand_id))
    rows=cursor.fetchall()
    if not rows:raise OperatorRepositoryError('La marca no está vinculada y aprobada en esta organización.',status_code=404)
    brand=dict(rows[0])
    cursor.execute('SELECT alias FROM brand_aliases WHERE brand_id=%s ORDER BY normalized_alias',(brand_id,))
    names=[brand['canonical_name']]+[r['alias'] for r in cursor.fetchall()]
    # Historical AFIP relationship already used by Hooklight catalog normalization;
    # preserve the observed name, NEVER manufacture a new brand/alias record.
    if normalize_brand_name(brand['canonical_name'])=='arca' and 'AFIP' not in names:names.append('AFIP')
    cursor.execute('''SELECT a.authorized_brand_names FROM campaigns c JOIN organization_authorizations a
        ON (a.organization_id, a.id)=(c.organization_id, c.authorization_id)
        WHERE c.id=%s AND c.organization_id=%s AND a.authorization_confirmed''',(campaign_id,principal.organization_id))
    authorization=cursor.fetchone()
    permitted={normalize_brand_name(n) for n in (authorization.get('authorized_brand_names') or '').split(',')} if authorization else set()
    cursor.execute('''SELECT submitted_name FROM company_systems
        WHERE organization_id=%s AND brand_id=%s AND approval_status='approved' ''',
        (principal.organization_id,brand_id))
    if not permitted & {normalize_brand_name(n) for n in names+[r['submitted_name'] for r in cursor.fetchall()]}:
        raise OperatorRepositoryError('La autorización de campaña no incluye esta marca.',status_code=403)
    brand['id']=str(brand['id']);brand['names']=list(dict.fromkeys(names))[:3]
    return brand


def research_email(principal,campaign_id,email_id,payload):
    _access(principal,write=True)
    digest=evidence_hash({'campaign_id':campaign_id,'email_id':str(email_id),**payload.model_dump(mode='json')})
    with research_cursor(principal) as cursor:
        brand=authorized_brand(cursor,principal,campaign_id,email_id,payload.brand_id)
        brand['candidate_urls']=list(payload.publication_urls)
        scenario=normalize_brand_name(_email(cursor,campaign_id,email_id)['scenario'])
        brand['research_topics']=[term for term in ('tributario','deuda','vep','documento','acceso','cuenta','compras') if term in scenario.split()]
        _campaign(cursor,campaign_id,editable=True)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'research:{principal.organization_id}:{payload.idempotency_key}',))
        cursor.execute('''SELECT actor_user_id::text,request_hash,result,status FROM brand_research_runs
            WHERE organization_id=%s AND idempotency_key=%s''',(principal.organization_id,payload.idempotency_key))
        previous=cursor.fetchone()
        if previous:
            if previous['actor_user_id']!=principal.user_id or previous['request_hash']!=digest:
                raise OperatorRepositoryError('La clave de investigación se usó con otros datos.',status_code=409)
            return {**previous['result'],'status':previous['status'],'replayed':True}
        cache=evidence_hash({'brand_id':brand['id'],'names':brand['names'],'topics':brand['research_topics'],'country':'AR','policy':POLICY})
        cursor.execute('''SELECT result FROM brand_research_runs WHERE organization_id=%s AND cache_key=%s
            AND expires_at>NOW() AND status IN ('documented','generic') ORDER BY created_at DESC LIMIT 1''',(principal.organization_id,cache))
        cached=cursor.fetchone()
        cursor.execute("SELECT count(*) AS n FROM brand_research_runs WHERE organization_id=%s AND created_at>NOW()-INTERVAL '1 day'",(principal.organization_id,))
        if cursor.fetchone()['n']>=50:raise OperatorRepositoryError('Se alcanzó el límite diario de investigaciones.',status_code=429)
        run=uuid4();pending={'run_id':str(run),'brand_id':brand['id'],'status':'researching','basis':'generic_educational','reason':'Investigación en curso.'}
        cursor.execute('''INSERT INTO brand_research_runs(id,organization_id,campaign_id,email_id,brand_id,actor_user_id,request_hash,idempotency_key,cache_key,status,result,expires_at)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'researching',%s::jsonb,NOW()+INTERVAL '2 minutes')''',
            (run,principal.organization_id,campaign_id,email_id,payload.brand_id,principal.user_id,digest,payload.idempotency_key,cache,json.dumps(pending)))
    # No tenant transaction/locks stay open during retrieval or Groq analysis.
    if cached and not payload.refresh:
        outcome={**cached['result'],'cached':True,'queries':0};reference=None
    else:
        outcome=investigate(brand);reference=outcome.pop('reference',None)
        outcome.update(cached=False,basis='generic_educational',pending_human_review=bool(reference))
        if reference:outcome['reference']=reference.model_dump(mode='json')
    outcome.update(run_id=str(run),brand_id=brand['id'])
    membership=auth.resolve_session_membership(principal)
    if membership is None or membership.role not in {'platform_admin','campaign_manager'}:
        raise OperatorRepositoryError('La sesión perdió autorización durante la investigación.',status_code=401)
    with research_cursor(principal) as cursor:
        authorized_brand(cursor,principal,campaign_id,email_id,payload.brand_id)
        if reference:
            saved=save_reference(cursor,principal,reference)
            outcome['reference']=saved['document'];outcome['reference_hash']=saved['content_hash']
        rid=outcome.get('reference',{}).get('reference_id')
        ttl=timedelta(days=7) if rid else timedelta(hours=24) if outcome['status']=='generic' else timedelta(minutes=2)
        cursor.execute('''UPDATE brand_research_runs SET status=%s,result=%s::jsonb,reference_id=%s,queries=%s,expires_at=%s WHERE id=%s''',
            (outcome['status'],json.dumps(outcome),rid,outcome.get('queries',0),datetime.now(timezone.utc)+ttl,run))
        _audit(cursor,principal,'phishing_researched','campaign_email',str(email_id),{'campaign_id':campaign_id,'run_id':str(run),'basis':outcome['basis']})
    return {**outcome,'replayed':False}


def load_research(principal,campaign_id,email_id):
    _access(principal)
    with research_cursor(principal,read_only=True) as cursor:
        _email(cursor,campaign_id,email_id)
        cursor.execute('''SELECT id::text,status,result,expires_at,captured_at FROM
            (SELECT id,status,result,expires_at,created_at AS captured_at FROM brand_research_runs WHERE campaign_id=%s AND email_id=%s) r
            ORDER BY captured_at DESC LIMIT 1''',(campaign_id,email_id))
        result=cursor.fetchone()
        cursor.execute('''SELECT DISTINCT b.id::text AS brand_id,b.canonical_name AS name FROM company_systems s
            JOIN brand_catalog b ON b.id=s.brand_id WHERE s.approval_status='approved' ORDER BY name''')
        brands=cursor.fetchall()
        allowed=[];references=[]
        from .research_reviews import list_brand_references
        for b in brands:
            try:authorized_brand(cursor,principal,campaign_id,email_id,b['brand_id'])
            except OperatorRepositoryError:continue
            allowed.append(b)
            references.extend(list_brand_references(cursor,b['brand_id']))
    return {'research':result,'brands':allowed,'references':references}


def load_catalog_coverage(principal):
    _access(principal)
    from .research_catalog import coverage
    with research_cursor(principal,read_only=True) as cursor:
        return coverage(cursor)
