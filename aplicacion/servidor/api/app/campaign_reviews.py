"""B07: human decisions on exact immutable manifests, never execution selection."""
import json
import os
from contextlib import nullcontext
from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field, field_validator

from . import auth
from .campaign_emails import _access, _campaign, _email
from .campaign_recipients import effective_rows
from .campaign_revisions import _revision, _request_for, _validate_content
from .domain_commands import ApproveRevisionRequest, RejectRevisionRequest, RequestCorrectionRequest
from .domain_contracts import Approval, Contract, RecipientSet, Revision, document_hash
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor


class RevisionReviewInput(Contract):
    idempotency_key: UUID
    expected_version: int = Field(ge=1, strict=True)
    revision_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    decision: Literal['approved','rejected','correction_requested']
    notes: str = Field(default='',max_length=2000,strict=True)

    @field_validator('notes')
    @classmethod
    def visible_notes(cls,value):
        if any(ord(c)<32 and c not in '\n\r\t' for c in value):
            raise ValueError('Observaciones con caracteres inválidos.')
        return value.strip()


def _access_review(principal, *, write=False):
    _access(principal)
    if write and principal.role not in {'platform_admin','approver'}:
        raise OperatorRepositoryError('Sólo Admin y aprobador pueden decidir sobre revisiones.',status_code=403)
    if write and os.getenv('HOOKLIGHT_REVISION_REVIEW_WRITES_ENABLED','true').lower() not in {'1','true','yes'}:
        raise OperatorRepositoryError('Las decisiones sobre revisiones están deshabilitadas.',status_code=404)


REVIEW_COLUMNS = 'id::text AS review_id,revision_id::text,number,decision,reviewed_by::text,reviewed_at,notes,document,revision_hash,set_id::text,set_version,set_hash'


def _effective_review(cursor,email_id):
    # Only a recorded approval changes the effective reference. A later decision
    # on that same revision withdraws it; do not silently resurrect an older one.
    cursor.execute(f'''SELECT {REVIEW_COLUMNS} FROM campaign_revision_reviews
        WHERE email_id=%s AND decision='approved' ORDER BY number DESC LIMIT 1''',(email_id,))
    approved = cursor.fetchone()
    if approved:
        cursor.execute('''SELECT id FROM campaign_revision_reviews WHERE email_id=%s AND revision_id=%s
            ORDER BY number DESC LIMIT 1''',(email_id,approved['revision_id']))
        if str(cursor.fetchone()['id']) != approved['review_id']:
            return None
    return approved


def _validated_manifest(cursor,campaign_id,email,revision):
    cursor.execute('SELECT content_review_required_at FROM campaigns WHERE id=%s',(campaign_id,))
    required=cursor.fetchone()['content_review_required_at']
    if required and revision['captured_at']<required:
        raise OperatorRepositoryError('Cambió la dificultad o finalidad: generá y revisá una versión con el contexto actual.',status_code=409)
    document = Revision.model_validate(revision['document'])
    if document.origin == 'legacy_snapshot':
        raise OperatorRepositoryError('El snapshot legacy conserva su evidencia original; generá una revisión nueva para aprobar.',status_code=409)
    snapshot, rows = effective_rows(cursor,campaign_id,email['email_id'])
    bound = revision['recipient_set']
    if bound is None or bound['document'] != snapshot['document'] or bound['content_hash'] != snapshot['content_hash']:
        raise OperatorRepositoryError('La revisión corresponde a otra versión de destinatarios.',status_code=409)
    recipients = RecipientSet.model_validate(snapshot['document'])
    if tuple(a.recipient for a in document.artifacts) != recipients.recipients:
        raise OperatorRepositoryError('Los artefactos no coinciden con los destinatarios.',status_code=409)
    cursor.execute('''SELECT document,content_hash FROM campaign_email_artifacts WHERE revision_id=%s ORDER BY position''',(document.revision_id,))
    artifacts = list(cursor.fetchall())
    if len(artifacts) != len(document.artifacts):
        raise OperatorRepositoryError('El manifiesto está incompleto.',status_code=409)
    for artifact,row,stored in zip(document.artifacts,rows,artifacts):
        if stored['document'] != artifact.model_dump(mode='json') or stored['content_hash'] != document_hash('artifact',artifact):
            raise OperatorRepositoryError('El artefacto no coincide con su evidencia.',status_code=409)
        metadata = revision['generation_info'].get('artifacts',{}).get(str(artifact.artifact_id),{})
        _validate_content(artifact.content,_request_for(row,email),metadata,email['scenario'])
    return document,snapshot


def _effective(cursor,campaign_id,email,*,content=False):
    review = _effective_review(cursor,email['email_id'])
    result = {'approval':None,'revision_id':None,'revision_hash':None,'usable':False,'reason':'Sin revisión aprobada.',
              'execution_selection':None,'execution_enabled':False}
    if review is None:
        return result
    approval = Approval.model_validate(review['document'])
    revision = _revision(cursor,campaign_id,email['email_id'],approval.revision_id)
    if approval.revision_hash != revision['content_hash']:
        raise OperatorRepositoryError('La aprobación no coincide con el contenido acreditado.',status_code=409)
    result.update(approval=review,revision_id=review['revision_id'],revision_hash=review['revision_hash'])
    try:
        _campaign(cursor,campaign_id,editable=True)
        _validated_manifest(cursor,campaign_id,email,revision)
    except OperatorRepositoryError as exc:
        result['reason'] = str(exc)
    else:
        result.update(usable=True,reason=None)
    if content:
        result['revision'] = revision
    return result


def list_revision_reviews(principal,campaign_id,email_id,*,limit=50,offset=0):
    _access_review(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor,campaign_id)
        email = _email(cursor,campaign_id,email_id)
        cursor.execute(f'''SELECT {REVIEW_COLUMNS} FROM campaign_revision_reviews WHERE email_id=%s
            ORDER BY number DESC LIMIT %s OFFSET %s''',(email_id,limit+1,offset))
        rows = list(cursor.fetchall())
        effective = _effective(cursor,campaign_id,email)
    return {'email':email,'items':rows[:limit],'has_more':len(rows)>limit,'limit':limit,'offset':offset,'effective':effective}


def load_effective_content(principal,campaign_id,email_id):
    _access_review(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor,campaign_id)
        email = _email(cursor,campaign_id,email_id)
        return {'email':email,'effective':_effective(cursor,campaign_id,email,content=True)}


def preview_revision_review(principal,campaign_id,email_id,revision_id):
    _access_review(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor,campaign_id)
        email = _email(cursor,campaign_id,email_id)
        revision = _revision(cursor,campaign_id,email_id,revision_id)
        cursor.execute(f'''SELECT {REVIEW_COLUMNS} FROM campaign_revision_reviews
            WHERE revision_id=%s ORDER BY number DESC LIMIT 1''',(revision_id,))
        decision = cursor.fetchone()
        cursor.execute('SELECT id::text,number FROM campaign_email_revisions WHERE email_id=%s ORDER BY number DESC LIMIT 1',(email_id,))
        latest = cursor.fetchone()
        reason = None
        editable = True
        try:
            _campaign(cursor,campaign_id,editable=True)
        except OperatorRepositoryError as exc:
            editable,reason = False,str(exc)
        try:
            if not editable:
                raise OperatorRepositoryError(reason,status_code=409)
            _validated_manifest(cursor,campaign_id,email,revision)
        except OperatorRepositoryError as exc:
            reason = str(exc)
        effective = _effective(cursor,campaign_id,email)
    return {'email':email,'revision':revision,'latest_revision':latest,'decision':decision,'effective':effective,
        'can_approve':reason is None and principal.role in {'platform_admin','approver'},'approval_block_reason':reason,
        'can_review':editable and revision['document']['origin']!='legacy_snapshot' and principal.role in {'platform_admin','approver'},
        'execution_enabled':False}


def review_revision(principal,campaign_id,email_id,revision_id,payload,*,_cursor=None):
    _access_review(principal,write=True)
    schema,command_name = {'approved':(ApproveRevisionRequest,'approve_revision'),
        'rejected':(RejectRevisionRequest,'reject_revision'),'correction_requested':(RequestCorrectionRequest,'request_correction')}[payload.decision]
    class ReviewCommand(schema):
        notes: str
    command = ReviewCommand(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
        revision_id=revision_id,**payload.model_dump())
    digest = document_hash(command_name,command)
    with (nullcontext(_cursor) if _cursor is not None else _organization_cursor(principal)) as cursor:
        cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(principal.user_id,))
        _campaign(cursor,campaign_id)
        _email(cursor,campaign_id,email_id)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
            (f'b07:{principal.organization_id}:{campaign_id}:{command_name}:{payload.idempotency_key}',))
        cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_review_requests
            WHERE campaign_id=%s AND command=%s AND idempotency_key=%s''',(campaign_id,command_name,payload.idempotency_key))
        previous = cursor.fetchone()
        if previous:
            if previous['actor_user_id']!=principal.user_id or previous['request_hash']!=digest:
                raise OperatorRepositoryError('Este intento ya se usó con otros datos.',status_code=409)
            return {**previous['result'],'replayed':True}
        _campaign(cursor,campaign_id,editable=True)
        cursor.execute('SELECT id FROM campaign_emails WHERE id=%s FOR UPDATE',(email_id,))
        email = _email(cursor,campaign_id,email_id)
        if email['version'] != payload.expected_version:
            raise OperatorRepositoryError('El correo cambió; revisá nuevamente la versión y el contenido.',status_code=409)
        revision = _revision(cursor,campaign_id,email_id,revision_id)
        if revision['content_hash'] != payload.revision_hash:
            raise OperatorRepositoryError('El hash del contenido revisado cambió.',status_code=409)
        if revision['document']['origin']=='legacy_snapshot' or revision['recipient_set'] is None:
            raise OperatorRepositoryError('La revisión no admite una decisión nueva; conserva su evidencia legacy.',status_code=409)
        if payload.decision=='approved':
            _validated_manifest(cursor,campaign_id,email,revision)
        membership = auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin','approver'}:
            raise OperatorRepositoryError('La autoridad de la sesión ya no está vigente.',status_code=401)
        cursor.execute('SELECT clock_timestamp() AS reviewed_at')
        timestamp = cursor.fetchone()['reviewed_at']
        review_id = uuid5(UUID(principal.organization_id),f'b07:{campaign_id}:{command_name}:{payload.idempotency_key}')
        approval = Approval(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
            approval_id=review_id,revision_id=revision_id,revision_hash=payload.revision_hash,
            decision=payload.decision,reviewed_by=principal.user_id,reviewed_at=timestamp)
        snapshot = revision['recipient_set']
        cursor.execute('SELECT COALESCE(max(number),0)+1 AS number FROM campaign_revision_reviews WHERE email_id=%s',(email_id,))
        number = cursor.fetchone()['number']
        cursor.execute('''INSERT INTO campaign_revision_reviews
            (id,organization_id,campaign_id,email_id,revision_id,revision_hash,set_id,set_version,set_hash,
             number,email_version_before,decision,reviewed_by,reviewed_at,notes,document)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (review_id,principal.organization_id,campaign_id,email_id,revision_id,payload.revision_hash,
             snapshot['document']['recipient_set_id'],snapshot['document']['version'],snapshot['content_hash'],number,
             email['version'],payload.decision,principal.user_id,timestamp,payload.notes,approval.model_dump_json()))
        email = _email(cursor,campaign_id,email_id)
        result = {'approval':approval.model_dump(mode='json'),'email_version':email['version'],
            'effective':_effective(cursor,campaign_id,email),'execution_selection':None,'execution_enabled':False}
        result = json.loads(json.dumps(result,default=str))
        cursor.execute('''INSERT INTO campaign_review_requests
            (organization_id,campaign_id,command,idempotency_key,actor_user_id,request_hash,email_id,review_id,result)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id,campaign_id,command_name,payload.idempotency_key,principal.user_id,digest,email_id,review_id,json.dumps(result)))
        _audit(cursor,principal,command_name,'campaign_email_revision',str(revision_id),
            {'email_id':str(email_id),'campaign_id':campaign_id,'review_id':str(review_id),'revision_hash':payload.revision_hash,'decision':payload.decision})
        return {**result,'replayed':False}
