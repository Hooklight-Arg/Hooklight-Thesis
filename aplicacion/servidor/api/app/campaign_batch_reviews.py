"""Atomic human batch approval of current validated revisions. Exceptions stay individual."""
import json
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends
from pydantic import Field

from .auth import AuthPrincipal, require_operator_approval_access, require_operator_internal_access
from .campaign_emails import _campaign, _email
from .campaign_revisions import _revision
from .campaign_reviews import _access_review, _validated_manifest, _effective_review, review_revision, RevisionReviewInput
from .domain_contracts import Contract, document_hash
from .operator_repository import OperatorRepositoryError, _organization_cursor


class BatchSnapshot(Contract):
    snapshot: dict


def classification(info):
    artifacts=list(info.get('artifacts',{}).values())
    if not artifacts:
        return 'needs_review'
    for item in artifacts:
        if item.get('generation_mode')=='validated_fallback' or any(
            not warning.startswith('Proveedor IA no configurado') for warning in item.get('validation_warnings',[])):
            return 'needs_review'
    return 'ready_for_batch_approval'


def _preview(cursor,principal,cid):
    _campaign(cursor,cid,editable=True)
    cursor.execute("SELECT id FROM campaign_emails WHERE campaign_id=%s AND origin='explicit' ORDER BY id FOR UPDATE",(cid,))
    ids=[r['id'] for r in cursor.fetchall()]
    eligible=[];exceptions=[];approved=[];samples=[]
    for eid in ids:
        email=_email(cursor,cid,eid)
        cursor.execute('SELECT id FROM campaign_email_revisions WHERE email_id=%s ORDER BY number DESC LIMIT 1',(eid,))
        latest=cursor.fetchone()
        if not latest:
            exceptions.append({'email_id':str(eid),'name':email['name'],'reason':'Sin contenido generado.','approval_status':'needs_review'})
            continue
        revision=_revision(cursor,cid,eid,latest['id'])
        reference={'email_id':str(eid),'name':email['name'],'expected_version':email['version'],
            'revision_id':revision['revision_id'],'revision_hash':revision['content_hash']}
        reason=None
        try:
            _validated_manifest(cursor,cid,email,revision)
        except OperatorRepositoryError as exc:
            reason=str(exc)
        effective=_effective_review(cursor,eid)
        if not reason and effective and effective['revision_id']==revision['revision_id']:
            approved.append(reference)
            continue
        state=classification(revision['generation_info'])
        if reason or state=='needs_review':
            exceptions.append({**reference,'approval_status':'needs_review','reason':reason or 'Requiere revisión individual del contenido y sus advertencias.'})
        else:
            eligible.append({**reference,'approval_status':'ready_for_batch_approval'})
            if len(samples)<3:
                samples.append({**reference,'artifacts':revision['document']['artifacts'][:3]})
    snapshot={'campaign_id':cid,'eligible':eligible,'exceptions':exceptions,'approved':approved}
    return {**snapshot,'preview_hash':document_hash('batch_review_preview',BatchSnapshot(snapshot=snapshot)),'samples':samples,
        'execution_enabled':False,'requires_human_approval':True}


def preview_batch(principal,cid):
    _access_review(principal)
    with _organization_cursor(principal) as cursor:
        return _preview(cursor,principal,cid)


class BatchReviewInput(Contract):
    idempotency_key: UUID
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    confirmation: str = Field(pattern=r'^APROBAR VALIDADOS$')
    notes: str = Field(default='',max_length=2000)


def approve_batch(principal,cid,payload):
    _access_review(principal,write=True)
    digest=document_hash('batch_review',payload)
    with _organization_cursor(principal) as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'batch-review:{cid}',))
        cur.execute('SELECT * FROM campaign_batch_review_requests WHERE campaign_id=%s AND idempotency_key=%s',(cid,payload.idempotency_key))
        prior=cur.fetchone()
        if prior:
            if str(prior['actor_user_id'])!=principal.user_id or prior['request_hash']!=digest:
                raise OperatorRepositoryError('El intento ya tiene otros datos.',status_code=409)
            return {**prior['result'],'replayed':True}
        preview=_preview(cur,principal,cid)
        if preview['preview_hash']!=payload.preview_hash:
            raise OperatorRepositoryError('Cambió el lote. Revisá nuevamente la muestra y las excepciones.',status_code=409)
        if not preview['eligible']:
            raise OperatorRepositoryError('No hay correos validados pendientes para aprobar en lote.',status_code=409)
        for item in preview['eligible']:
            review_revision(principal,cid,item['email_id'],item['revision_id'],RevisionReviewInput(
                idempotency_key=uuid5(payload.idempotency_key,item['email_id']),expected_version=item['expected_version'],
                revision_hash=item['revision_hash'],decision='approved',notes=payload.notes),_cursor=cur)
        result={'approved':len(preview['eligible']),'needs_review':len(preview['exceptions']),'execution_enabled':False}
        cur.execute('''INSERT INTO campaign_batch_review_requests(organization_id,campaign_id,idempotency_key,actor_user_id,request_hash,result)
            VALUES(%s,%s,%s,%s,%s,%s::jsonb)''',(principal.organization_id,cid,payload.idempotency_key,principal.user_id,digest,json.dumps(result)))
        return {**result,'replayed':False}


router=APIRouter(prefix='/v1/operator/campaigns')


@router.get('/{cid}/batch-review/preview')
def get_preview(cid:str,principal:AuthPrincipal=Depends(require_operator_internal_access)):
    from .main import _operator_result
    return _operator_result(lambda:preview_batch(principal,cid))


@router.post('/{cid}/batch-review')
def post_review(cid:str,payload:BatchReviewInput,principal:AuthPrincipal=Depends(require_operator_approval_access)):
    from .main import _operator_result
    return _operator_result(lambda:approve_batch(principal,cid,payload))
