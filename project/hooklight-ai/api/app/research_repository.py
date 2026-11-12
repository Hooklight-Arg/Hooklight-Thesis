"""Existing tenant transactions plus explicit public-research actor authority."""
from contextlib import contextmanager
from uuid import UUID
from .operator_repository import _organization_cursor, OperatorRepositoryError
from .research_contracts import PhishingReference, RevisionResearchEvidence, evidence_hash
from .research_v2 import parse_reference,parse_evidence,eligible,POLICY


@contextmanager
def research_cursor(principal, *, read_only=False):
    with _organization_cursor(principal, read_only=read_only) as cursor:
        set_research_actor(cursor, principal)
        yield cursor


def set_research_actor(cursor, principal):
    cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)",
        (principal.user_id,))


def save_reference(cursor, principal, reference):
    reference=parse_reference(reference)
    if reference.policy_version!=POLICY:
        raise OperatorRepositoryError('Las referencias nuevas requieren paráfrasis v2.',status_code=409)
    digest=evidence_hash(reference)
    set_research_actor(cursor, principal)
    if reference.verification!='human_reviewed':
        cursor.execute("SELECT document,content_hash FROM brand_phishing_references WHERE brand_id=%s AND document->>'case_fingerprint'=%s AND document->>'verification'<>'human_reviewed'",(reference.brand_id,reference.case_fingerprint))
        previous=cursor.fetchone()
        if previous:return previous
    cursor.execute('''INSERT INTO brand_phishing_references(id,brand_id,content_hash,document,created_by)
        VALUES(%s,%s,%s,%s::jsonb,%s) ON CONFLICT DO NOTHING''',
        (reference.reference_id,reference.brand_id,digest,reference.model_dump_json(),principal.user_id))
    cursor.execute('''SELECT document,content_hash FROM brand_phishing_references WHERE brand_id=%s AND
        (content_hash=%s OR (document->>'case_fingerprint'=%s AND document->>'verification'<>'human_reviewed'))
        ORDER BY (content_hash=%s) DESC LIMIT 1''',
        (reference.brand_id,digest,reference.case_fingerprint if reference.verification!='human_reviewed' else None,digest))
    return cursor.fetchone()


def read_reference(cursor, principal, reference_id, brand_id, digest=None):
    set_research_actor(cursor, principal)
    cursor.execute('SELECT document,content_hash FROM brand_phishing_references WHERE id=%s AND brand_id=%s',
        (reference_id,brand_id))
    row=cursor.fetchone()
    if row is None:
        raise OperatorRepositoryError('La referencia no corresponde a la marca.',status_code=404)
    reference=parse_reference(row['document'])
    if evidence_hash(reference)!=row['content_hash'] or (digest and digest!=row['content_hash']):
        raise OperatorRepositoryError('La evidencia de referencia cambió.',status_code=409)
    return reference


def bind_research(cursor, evidence):
    evidence=parse_evidence(evidence)
    cursor.execute('''INSERT INTO campaign_revision_reference_bindings
        (organization_id,campaign_id,email_id,revision_id,artifact_id,brand_id,reference_id,reference_hash,evidence_hash,document)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
        (evidence.organization_id,evidence.campaign_id,evidence.email_id,evidence.revision_id,evidence.artifact_id,
         evidence.brand_id,evidence.reference_id,evidence.reference_hash,evidence_hash(evidence),evidence.model_dump_json()))


def selected_catalog_brand(request):
    """Use the persisted system FK, never a fuzzy lookup or a newly invented brand."""
    from .generation_context import identity
    selected=identity(request)['system']
    matches=[s for s in request.organization.declared_system_contexts if s.get('name')==selected and s.get('brand_id')]
    ids={s['brand_id'] for s in matches}
    if len(ids)!=1:
        return None
    try:return UUID(next(iter(ids)))
    except ValueError:return None


def validate_revision_evidence(cursor, revision):
    info=revision['generation_info']
    if info.get('research_policy') not in {'hooklight.documented-phishing.v1',POLICY}:return
    cursor.execute('SELECT artifact_id::text,document,evidence_hash FROM campaign_revision_reference_bindings WHERE revision_id=%s',
        (revision['revision_id'],))
    bindings={row['artifact_id']:row for row in cursor.fetchall()}
    artifacts=revision['document']['artifacts']
    if set(bindings)!={a['artifact_id'] for a in artifacts}:
        raise OperatorRepositoryError('Evidencia de investigación incompleta.',status_code=409)
    for artifact in artifacts:
        aid=artifact['artifact_id'];metadata=info.get('artifacts',{}).get(aid,{})
        evidence=parse_evidence(metadata.get('research_evidence'))
        if (evidence_hash(evidence)!=metadata.get('research_evidence_hash') or bindings[aid]['document']!=evidence.model_dump(mode='json')
                or bindings[aid]['evidence_hash']!=evidence_hash(evidence)):
            raise OperatorRepositoryError('La evidencia histórica de investigación no coincide.',status_code=409)


def reference_is_current(cursor,reference_id):
    cursor.execute('''SELECT e.decision,e.approved_reference_id::text FROM brand_reference_reviews e
        WHERE e.reference_id=(SELECT reference_id FROM brand_reference_reviews WHERE approved_reference_id=%s LIMIT 1)
        ORDER BY e.number DESC LIMIT 1''',(reference_id,))
    row=cursor.fetchone()
    return bool(row and row['decision']=='approved' and row['approved_reference_id']==str(reference_id))


def select_reference(cursor,principal,brand,request,reference_id=None,digest=None):
    """Tenant authority was checked by authorized_brand; approved public cases only."""
    from .research_catalog import brand_policy,selection_rank
    policy=brand_policy(brand)
    if reference_id:
        reference=read_reference(cursor,principal,reference_id,brand['id'],digest)
        if not eligible(reference,brand['canonical_name'],policy) or not reference_is_current(cursor,reference.reference_id):
            raise OperatorRepositoryError('El caso requiere aprobación humana vigente, país y canal compatibles.',status_code=409)
        return reference
    cursor.execute('''SELECT r.document,r.content_hash FROM brand_phishing_references r
        JOIN brand_reference_reviews e ON e.approved_reference_id=r.id
        WHERE r.brand_id=%s AND e.decision='approved'
        AND NOT EXISTS(SELECT 1 FROM brand_reference_reviews newer WHERE newer.reference_id=e.reference_id AND newer.number>e.number)
        ORDER BY r.id''',(brand['id'],))
    context=' '.join(filter(None,[request.organization.industry,request.participant.area,request.participant.role,request.campaign.scenario_hint]))
    candidates=[]
    for row in cursor.fetchall():
        ref=parse_reference(row['document'])
        if evidence_hash(ref)!=row['content_hash']:raise OperatorRepositoryError('Referencia con huella inválida.',status_code=409)
        if eligible(ref,brand['canonical_name'],policy):
            candidates.append(ref)
    return max(candidates,key=lambda ref:selection_rank(ref,context)) if candidates else None
