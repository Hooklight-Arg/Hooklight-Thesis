"""Human review of imported assertions; never treat dataset assertions as verified evidence."""
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4, uuid5

import psycopg
from psycopg.rows import dict_row
from pydantic import Field, field_validator, model_validator
from . import auth
from .domain_contracts import Contract
from .operator_repository import OperatorRepositoryError
from .research_contracts import evidence_hash
from .research_catalog import coverage, brand_policy
from .research_repository import save_reference
from .research_v2 import CuratedReference, PublicSource, PatternFeature, eligible, normalized


def require_admin(principal):
    member = auth.resolve_session_membership(principal)
    if principal.token_kind != 'user' or member is None or member.role != 'platform_admin' or principal.role != 'platform_admin':
        raise OperatorRepositoryError('Solo platform_admin puede gestionar el catálogo.', status_code=403)


def catalog_audit(cur,principal,action,resource_type,resource_id,details=None):
    cur.execute('''INSERT INTO brand_catalog_events(id,actor_user_id,actor_email,action,resource_type,resource_id,details)
      VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb)''',(uuid4(),principal.user_id,principal.email,action,resource_type,resource_id,json.dumps(details or {})))


@contextmanager
def catalog_cursor(principal, *, read_only=False):
    require_admin(principal)
    try:
        with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
            c.read_only = read_only
            with c.cursor() as cur:
                cur.execute('SET LOCAL ROLE hooklight_rls_runtime')
                cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true),set_config('hooklight.organization_id',%s,true),set_config('hooklight.read_scope','global',true)", (principal.user_id, principal.organization_id or ''))
                yield cur
    except (psycopg.IntegrityError, psycopg.errors.SerializationFailure) as exc:
        raise OperatorRepositoryError('La operación perdió vigencia o incumple la política. Actualizá la referencia.',status_code=409) from exc
    except psycopg.errors.InsufficientPrivilege as exc:
        raise OperatorRepositoryError('La operación no está autorizada.',status_code=403) from exc


class BrandInput(Contract):
    name: str = Field(min_length=2, max_length=240)
    origin: Literal['Argentina','Mendoza','Internacional']
    sector: str = Field(min_length=2, max_length=160)

    @field_validator('name','sector')
    @classmethod
    def clean(cls, value):
        value = value.strip()
        if len(value)<2 or any(c in value for c in '<>\r\n'):
            raise ValueError('Usá un nombre o sector válido.')
        return value


class ProposedFeature(Contract):
    kind: str = Field(min_length=1,max_length=80)
    description: str = Field(max_length=800)


class SubmissionReview(Contract):
    item_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    decision: Literal['approved','rejected']
    notes: str = Field(default='', max_length=2000)
    idempotency_key: UUID
    evidence_confirmed: bool = False
    source_index: int = Field(default=0, ge=0, le=4)
    scenario: str = Field(default='', max_length=800)
    technique: str = Field(default='', max_length=800)
    warning: str = Field(default='', max_length=800)
    manual_verification: bool = False
    manual_reason: str = Field(default='',max_length=2000)
    proposed_features: list[ProposedFeature] = Field(default_factory=list,max_length=40)

    @field_validator('notes')
    @classmethod
    def nonblank(cls, value):
        return value.strip()

    @model_validator(mode='after')
    def manual_motive(self):
        if self.manual_verification and len(self.notes)<10:
            raise ValueError('La verificación manual requiere un motivo de al menos 10 caracteres.')
        return self


def add_brand(principal, payload):
    from .brand_matching import normalize_brand_name
    bid = uuid4()
    with catalog_cursor(principal) as cur:
        cur.execute('INSERT INTO brand_catalog(id,canonical_name,normalized_name,origin,sector,scope) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(normalized_name) DO NOTHING RETURNING id',
                    (bid,payload.name,normalize_brand_name(payload.name),payload.origin,payload.sector,'Internacional' if payload.origin=='Internacional' else 'Nacional'))
        if not cur.fetchone(): raise OperatorRepositoryError('La marca ya existe.',status_code=409)
        catalog_audit(cur,principal,'brand_catalog_added','brand_catalog',str(bid),{'name':payload.name})
    return {'id':str(bid),'state':'no_case','basis':'generic_educational'}


def load_catalog(principal):
    from .brand_catalog_sectors import catalog_group
    with catalog_cursor(principal,read_only=True) as cur:
        data = coverage(cur)
        cur.execute('''SELECT brand_id::text, array_agg(alias ORDER BY alias) AS aliases
            FROM brand_aliases GROUP BY brand_id''')
        aliases = {row['brand_id']: row['aliases'] for row in cur.fetchall()}
        cur.execute('''SELECT s.id::text,s.brand_id::text,s.document,s.item_hash,s.created_at,
            coalesce(r.decision,'pending_human_review') AS decision,r.reviewed_by::text,r.reviewed_at,r.notes,r.manual_verification,
            coalesce(u.email,'') AS reviewer_email
            FROM brand_reference_submissions s LEFT JOIN brand_submission_reviews r ON r.submission_id=s.id
            LEFT JOIN app_users u ON u.id=r.reviewed_by ORDER BY s.created_at,s.id''')
        submissions = list(cur.fetchall())
        cur.execute('''SELECT DISTINCT ON(submission_id,source_index) submission_id::text,source_index,metadata
          FROM (SELECT submission_id,source_index,metadata,'epoch'::timestamptz AS checked_at FROM brand_submission_sources
            UNION ALL SELECT submission_id,source_index,metadata,checked_at FROM brand_submission_source_checks) checks
          ORDER BY submission_id,source_index,checked_at DESC''')
        sources = list(cur.fetchall())
        # Candidate legacy references stay visible and retain their original review protocol.
        cur.execute('''SELECT r.id::text,coalesce(e.number,0) AS review_number,e.reviewed_by::text,e.reviewed_at,e.notes
          FROM brand_phishing_references r LEFT JOIN LATERAL
          (SELECT number,reviewed_by,reviewed_at,notes FROM brand_reference_reviews WHERE reference_id=r.id ORDER BY number DESC LIMIT 1) e ON true''')
        legacy = {r['id']:r for r in cur.fetchall()}
    manifest=json.loads((Path(__file__).parent/'static/brand-logos/manifest.json').read_text())
    pending=[]
    for b in data['brands']:
        b['group'] = catalog_group(b['sector'], b['id'])
        b['aliases'] = aliases.get(b['id'], [])
        items=[s for s in submissions if s['brand_id']==b['id']]
        for s in items:
            s['source_checks']=[x for x in sources if x['submission_id']==s['id']]
            s['kind']='submission'
            if s['decision']=='pending_human_review':pending.append({**s,'brand_name':b['canonical_name']})
        for r in b['references']:
            r.update(legacy.get(r['reference_id'],{}))
            if r['decision']=='pending_human_review':pending.append({**r,'id':r['reference_id'],'item_hash':r['hash'],'kind':'reference','brand_name':b['canonical_name'],'document':{'title':r['title'],'summary':r.get('summary',''),'features':r.get('features',[]),'case_type':r['case_type'],'channel':r['channel'],'country':r['country'],'sources':r['sources']}})
        b['submissions']=items
        b['status']='with_case' if b['approved_eligible'] else 'pending' if any(s['decision']=='pending_human_review' and s['document']['case_type']=='documented_case' for s in items) or any(r['decision']=='pending_human_review' and r['case_type']=='documented_case' and r['channel']=='email' for r in b['references']) else 'no_case'
        logo=manifest.get(normalized(b['canonical_name']))
        b['logo_url']='/intake/brand-logos/'+logo['file']+'?v='+logo['sha256'][:12] if logo else None
        b['logo_background']=logo.get('background') if logo else None
    return {'brands':data['brands'],'pending':pending,'totals':{'catalog':len(data['brands']),'pending_human_review':len(pending),**{key:sum(b['status']==key for b in data['brands']) for key in ('with_case','pending','no_case')}},'basis_policy':'Sin aprobación humana vigente se usa generic_educational.'}


def decide_submission(principal, sid, payload):
    from pydantic import ValidationError
    request_hash=evidence_hash({'id':str(sid),**payload.model_dump(mode='json')})
    with catalog_cursor(principal) as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'catalog-submission:{sid}',))
        cur.execute('SELECT *,reviewed_by::text AS actor FROM brand_submission_reviews WHERE idempotency_key=%s',(payload.idempotency_key,))
        old=cur.fetchone()
        if old:
            if old['request_hash']!=request_hash or old['actor']!=principal.user_id:raise OperatorRepositoryError('La clave ya se usó con otros datos.',status_code=409)
            return {'decision':old['decision'],'replayed':True}
        cur.execute('SELECT 1 FROM brand_submission_reviews WHERE submission_id=%s',(sid,))
        if cur.fetchone():raise OperatorRepositoryError('Esta referencia ya fue decidida. Actualizá la lista.',status_code=409)
        cur.execute('SELECT * FROM brand_reference_submissions WHERE id=%s',(sid,))
        row=cur.fetchone()
        if not row:raise OperatorRepositoryError('Referencia inexistente.',status_code=404)
        if row['item_hash']!=payload.item_hash or evidence_hash(row['document'])!=row['item_hash']:
            raise OperatorRepositoryError('La referencia cambió; volvé a abrirla.',status_code=409)
        approved=None
        if payload.decision=='approved':
            doc=row['document']
            if doc['case_type']!='documented_case' or doc['channel']!='email':
                raise OperatorRepositoryError('Solo documented_case del canal email se puede aprobar.',status_code=409)
            if not payload.evidence_confirmed or not all(v.strip() for v in (payload.scenario,payload.technique,payload.warning)):
                raise OperatorRepositoryError('Confirmá la evidencia y describí escenario, técnica y señal.',status_code=422)
            cur.execute('''SELECT metadata FROM (
              SELECT metadata,'epoch'::timestamptz AS checked_at FROM brand_submission_sources WHERE submission_id=%s AND source_index=%s
              UNION ALL SELECT metadata,checked_at FROM brand_submission_source_checks WHERE submission_id=%s AND source_index=%s
              ) checks ORDER BY checked_at DESC LIMIT 1''',(sid,payload.source_index,sid,payload.source_index))
            source=cur.fetchone()
            if payload.manual_verification:
                if payload.source_index>=len(doc['sources']):
                    raise OperatorRepositoryError('Elegí una fuente de esta referencia.',status_code=422)
                proposed=doc['sources'][payload.source_index]
                from hashlib import sha256
                attestation={'manual_verification':True,'user':principal.user_id,'reason':payload.notes,'source':proposed,'item_hash':payload.item_hash}
                public=PublicSource(title=proposed.get('title') or doc['title'],publisher=proposed.get('publisher') or 'Fuente revisada manualmente',
                    url=proposed['url'],final_url=proposed['url'],published_on=None,date_status='not_stated',
                    content_sha256=sha256(json.dumps(attestation,sort_keys=True,default=str).encode()).hexdigest(),
                    hash_basis='human_attestation_sha256',paraphrase=payload.scenario,locator='Atestación de revisión humana; sin recuperación HTTP',
                    manual_verification=True,verified_by=principal.user_id,verified_at=datetime.now(timezone.utc),manual_reason=payload.notes)
                meta={'source':public.model_dump(mode='json')}
            else:
                if not source or source['metadata'].get('status')!='retrieved':raise OperatorRepositoryError('Volvé a comprobar la fuente o registrá una verificación manual.',status_code=409)
                meta=source['metadata']
            try:
                public=PublicSource(**meta['source'])
            except ValidationError as exc:
                raise OperatorRepositoryError('La fuente necesita completar sus metadatos verificados.',status_code=422) from exc
            features=[PatternFeature(key=kind,kind=kind,description=value.strip(),source_index=0,locator='Revisión humana de la publicación',witness_sha256=public.content_sha256) for kind,value in [('scenario',payload.scenario),('technique',payload.technique),('warning',payload.warning)]]
            aliases={'logo':'visual','urgencia':'urgency','dominio':'sender'}
            kinds=set(PatternFeature.model_fields['kind'].annotation.__args__)
            for index,feature in enumerate(payload.proposed_features):
                kind=aliases.get(feature.kind,feature.kind)
                if feature.description.strip() and kind in kinds and kind not in {'scenario','technique','warning'}:
                    features.append(PatternFeature(key=f'proposed_{index}',kind=kind,description=feature.description.strip(),source_index=0,
                        locator='Rasgo propuesto revisado por la persona',witness_sha256=public.content_sha256))
            try:
                candidate=CuratedReference(reference_id=uuid5(sid,'human-curation'),brand_id=row['brand_id'],documented_brand=doc['documented_brand'],country=doc['country'],country_code=doc['country'],channel='email',case_type='documented_case',title=doc['title'],summary=payload.scenario,verification='documented',analysis_method='curated_paraphrase',sources=(public,),features=features)
            except ValidationError as exc:
                raise OperatorRepositoryError('Describí la evidencia como paráfrasis, sin HTML, URLs ni direcciones de correo.',status_code=422) from exc
            saved=save_reference(cur,principal,candidate)
            from .research_v2 import parse_reference
            candidate=parse_reference(saved['document'])
            # Do not supersede a separately reviewed copy of the same evidence.
            cur.execute('SELECT 1 FROM brand_reference_reviews WHERE reference_id=%s',(candidate.reference_id,))
            if cur.fetchone():raise OperatorRepositoryError('Esta evidencia ya tiene una decisión; revisá la referencia original.',status_code=409)
            approved=CuratedReference.model_validate({**candidate.model_dump(mode='json'),'reference_id':str(uuid5(sid,str(payload.idempotency_key))),'verification':'human_reviewed','reviewed_by':principal.user_id,'reviewed_at':datetime.now(timezone.utc),'review_notes':payload.notes,'supersedes':str(candidate.reference_id)})
            cur.execute('SELECT canonical_name,origin,scope FROM brand_catalog WHERE id=%s',(row['brand_id'],))
            b=cur.fetchone()
            if not eligible(approved,b['canonical_name'],brand_policy(b)):raise OperatorRepositoryError('El país de la evidencia no es compatible con esta marca.',status_code=409)
            save_reference(cur,principal,approved)
            cur.execute('''INSERT INTO brand_reference_reviews(id,reference_id,reference_hash,approved_reference_id,number,decision,reviewed_by,notes,idempotency_key,request_hash)
                VALUES(%s,%s,%s,%s,1,'approved',%s,%s,%s,%s)''',(uuid4(),candidate.reference_id,evidence_hash(candidate),approved.reference_id,principal.user_id,payload.notes,payload.idempotency_key,request_hash))
        manual=payload.manual_verification
        cur.execute('''INSERT INTO brand_submission_reviews(id,submission_id,decision,reviewed_by,notes,reference_id,idempotency_key,request_hash,manual_verification,manual_reason)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(uuid4(),sid,payload.decision,principal.user_id,payload.notes,approved.reference_id if approved else None,payload.idempotency_key,request_hash,manual,payload.notes if manual else None))
        catalog_audit(cur,principal,'brand_submission_reviewed','brand_reference_submission',str(sid),{'decision':payload.decision,'item_hash':payload.item_hash,'notes':payload.notes,'manual_verification':manual,'manual_reason':payload.notes if manual else None,'reviewed_by':principal.user_id,'reviewed_at':datetime.now(timezone.utc).isoformat(),'proposed_features':[feature.model_dump() for feature in payload.proposed_features]})
    return {'decision':payload.decision,'replayed':False}


def recheck_source(principal,sid,source_index):
    """Retry only this stored publication URL, using the existing safe retriever."""
    from hashlib import sha256
    from .phishing_research import retrieve_publication,PUBLISHERS
    from .research_v2 import fingerprints
    with catalog_cursor(principal) as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'catalog-submission:{sid}',))
        cur.execute('SELECT document FROM brand_reference_submissions WHERE id=%s',(sid,))
        row=cur.fetchone()
        if not row or source_index<0 or source_index>=len(row['document']['sources']):
            raise OperatorRepositoryError('Fuente inexistente.',status_code=404)
        cur.execute('SELECT 1 FROM brand_submission_reviews WHERE submission_id=%s',(sid,))
        if cur.fetchone():raise OperatorRepositoryError('La referencia ya fue decidida.',status_code=409)
        doc=row['document'];url=doc['sources'][source_index]['url']
        try:
            publication=retrieve_publication(url,PUBLISHERS)
            text=publication.pop('text')
            public=PublicSource(**publication,paraphrase=doc.get('summary') or 'Publicación pendiente de revisión humana.',
                locator='article/main; normalized-text',date_status='published' if publication['published_on'] else 'not_stated',
                text_sha256=sha256(normalized(text).encode()).hexdigest(),text_fingerprints=fingerprints(text))
            metadata={'status':'retrieved','source':public.model_dump(mode='json')}
        except (ValueError,RuntimeError,OSError) as exc:
            metadata={'status':'unavailable','reason':'No se pudo recuperar la publicación. Podés verificarla manualmente.'}
        cur.execute('''INSERT INTO brand_submission_source_checks(id,submission_id,source_index,metadata,checked_by)
          VALUES(%s,%s,%s,%s::jsonb,%s)''',(uuid4(),sid,source_index,json.dumps(metadata),principal.user_id))
        catalog_audit(cur,principal,'brand_source_rechecked','brand_reference_submission',str(sid),{'source_index':source_index,'status':metadata['status']})
    return metadata
