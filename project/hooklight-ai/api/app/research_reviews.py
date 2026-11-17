"""Human-only, append-only reference decisions. No generation or email approval."""
from datetime import datetime,timezone
from uuid import UUID,uuid4,uuid5
from typing import Literal
from pydantic import Field
from .domain_contracts import Contract
from .research_contracts import evidence_hash
from .research_v2 import CuratedReference,parse_reference,eligible,POLICY
from .research_repository import research_cursor,read_reference,save_reference
from .operator_repository import OperatorRepositoryError,_audit
from . import auth
from .admin_brand_catalog import catalog_cursor,catalog_audit,ProposedFeature


class ReferenceReviewInput(Contract):
    reference_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    decision: Literal['approved','rejected','withdrawn']
    notes: str = Field(default='',max_length=2000)
    idempotency_key: UUID
    expected_review_number: int = Field(default=0,ge=0,strict=True)
    proposed_features: list[ProposedFeature] = Field(default_factory=list,max_length=40)


def require_reviewer(principal):
    member=auth.resolve_session_membership(principal)
    if principal.token_kind!='user' or member is None or member.role != 'platform_admin':
        raise OperatorRepositoryError('Se requiere una sesión humana con rol de revisión.',status_code=403)


def review_reference(principal,reference_id,payload):
    require_reviewer(principal)
    digest=evidence_hash({'reference_id':str(reference_id),**payload.model_dump(mode='json')})
    with catalog_cursor(principal) as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'reference-review:{reference_id}',))
        cursor.execute('SELECT request_hash,reviewed_by::text,approved_reference_id::text,number,decision FROM brand_reference_reviews WHERE idempotency_key=%s',(payload.idempotency_key,))
        old=cursor.fetchone()
        if old:
            if old['request_hash']!=digest or old['reviewed_by']!=principal.user_id:raise OperatorRepositoryError('Intento usado con otros datos.',status_code=409)
            return {**old,'replayed':True}
        cursor.execute('SELECT document,content_hash FROM brand_phishing_references WHERE id=%s',(reference_id,))
        row=cursor.fetchone()
        if not row:raise OperatorRepositoryError('Referencia inexistente.',status_code=404)
        ref=parse_reference(row['document'])
        if not isinstance(ref,CuratedReference) or ref.verification=='human_reviewed':
            raise OperatorRepositoryError('Revisá la referencia candidata v2 original.',status_code=409)
        if evidence_hash(ref)!=row['content_hash'] or payload.reference_hash!=row['content_hash']:
            raise OperatorRepositoryError('La referencia cambió; abrí su ficha nuevamente.',status_code=409)
        cursor.execute('SELECT COALESCE(max(number),0) AS n FROM brand_reference_reviews WHERE reference_id=%s',(reference_id,))
        number=cursor.fetchone()['n']
        if number!=payload.expected_review_number:raise OperatorRepositoryError('Existe una decisión más reciente.',status_code=409)
        approved=None
        if payload.decision=='approved':
            if ref.verification=='insufficient' or ref.case_type!='documented_case' or ref.channel!='email':
                raise OperatorRepositoryError('Una alerta general no acredita un caso. Completá la evidencia primero.',status_code=409)
            cursor.execute('SELECT canonical_name,origin,scope FROM brand_catalog WHERE id=%s',(ref.brand_id,))
            brand=cursor.fetchone()
            data=ref.model_dump(mode='json')
            if payload.proposed_features:
                edits={feature.kind:feature.description.strip() for feature in payload.proposed_features}
                data['features']=[{**feature,'description':edits.get(feature['kind'],feature['description'])} for feature in data['features']]
                data['case_fingerprint']=None
            data.update(reference_id=str(uuid5(ref.reference_id,str(payload.idempotency_key))),supersedes=str(ref.reference_id),
                verification='human_reviewed',reviewed_by=principal.user_id,reviewed_at=datetime.now(timezone.utc).isoformat(),review_notes=payload.notes)
            approved=CuratedReference.model_validate(data)
            from .research_catalog import brand_policy
            if not eligible(approved,brand['canonical_name'],brand_policy(brand)):
                raise OperatorRepositoryError('La marca requiere un caso argentino de correo; internacionales admiten un molde exterior.',status_code=409)
            save_reference(cursor,principal,approved)
        rid=uuid4()
        cursor.execute('''INSERT INTO brand_reference_reviews(id,reference_id,reference_hash,approved_reference_id,number,decision,reviewed_by,notes,idempotency_key,request_hash)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(rid,reference_id,payload.reference_hash,
            approved.reference_id if approved else None,number+1,payload.decision,principal.user_id,payload.notes,payload.idempotency_key,digest))
        catalog_audit(cursor,principal,'phishing_reference_reviewed','brand_phishing_reference',str(reference_id),{'decision':payload.decision,'number':number+1})
    return {'review_id':str(rid),'decision':payload.decision,'number':number+1,
        'approved_reference_id':str(approved.reference_id) if approved else None,'replayed':False}


def list_brand_references(cursor,brand_id):
    cursor.execute('''SELECT r.id::text AS reference_id,r.document,r.content_hash,
        COALESCE(e.number,0) AS review_number,e.decision AS review_decision,e.notes AS review_notes,
        approved.document AS approved_document,approved.content_hash AS approved_hash
        FROM brand_phishing_references r LEFT JOIN LATERAL
        (SELECT number,decision,notes,approved_reference_id FROM brand_reference_reviews WHERE reference_id=r.id ORDER BY number DESC LIMIT 1) e ON true
        LEFT JOIN brand_phishing_references approved ON approved.id=e.approved_reference_id
        WHERE r.brand_id=%s AND r.document->>'policy_version'=%s
        AND r.document->>'verification'<>'human_reviewed' ORDER BY r.captured_at DESC LIMIT 50''',(brand_id,POLICY))
    return list(cursor.fetchall())
