from .platform_settings import runtime_value
"""B05: explicit content commands, immutable manifests and legacy captures.

Generation consumes B06's frozen recipient scope. No approval, execution
selection, delivery or provider availability assertion is created.
"""
import json
import os
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from pydantic import Field, ValidationError, model_validator

from . import auth
from .campaign_emails import _access, _campaign, _email
from .campaign_generator import _request_from_row, generate_revision_content as generate_campaign
from .campaign_validator import validate_campaign
from .domain_commands import EditRevisionRequest, GenerateRevisionRequest
from .domain_contracts import Artifact, Content, Contract, Recipient, Revision, document_hash
from .models import GeneratedCampaign, InstitutionalParticipantRow
from .operator_repository import OperatorRepositoryError, _audit, _generation_rows, _organization_cursor
from .runtime_config import tracking_base_url, is_local_environment
from .campaign_recipients import effective_rows, bind_revision


class RevisionGenerateInput(Contract):
    idempotency_key: UUID
    expected_version: int = Field(ge=1, strict=True)
    parent_revision_id: UUID | None = None
    parent_revision_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    recipient_set_id: UUID | None = None
    recipient_set_version: int | None = Field(default=None, ge=1, strict=True)
    recipient_set_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    required_provider: Literal['groq'] | None = None
    generation_strategy: Literal['online','offline'] | None = 'online'
    brand_id: UUID | None = None
    reference_id: UUID | None = None
    reference_hash: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
    composition_mode: Literal['original','verbatim'] = 'original'
    verbatim_text: str | None = Field(default=None,min_length=20,max_length=3600)
    verbatim_subject: str | None = Field(default=None,min_length=1,max_length=240)
    verbatim_cta: str | None = Field(default=None,min_length=1,max_length=120)

    @model_validator(mode='after')
    def parent_pair(self):
        if (self.parent_revision_id is None) != (self.parent_revision_hash is None):
            raise ValueError('La revisión padre y su hash deben informarse juntos.')
        scope = (self.recipient_set_id, self.recipient_set_version, self.recipient_set_hash)
        if any(v is not None for v in scope) and not all(v is not None for v in scope):
            raise ValueError('La referencia al conjunto requiere ID, versión y hash.')
        if (self.reference_id is None)!=(self.reference_hash is None):raise ValueError('Referencia y hash requeridos juntos.')
        if self.reference_id and (self.generation_strategy!='online' or not self.brand_id):raise ValueError('El caso requiere ONLINE y brand_id.')
        if self.generation_strategy=='offline' and self.required_provider:raise ValueError('OFFLINE no llama proveedores.')
        if self.generation_strategy is None and self.brand_id:raise ValueError('La marca requiere modo de generación explícito.')
        if self.composition_mode=='verbatim':
            if self.generation_strategy!='online' or not (self.reference_id and self.verbatim_text and self.verbatim_subject and self.verbatim_cta):
                raise ValueError('Verbatim requiere un caso aprobado explícito y texto, asunto y CTA aportados.')
            if self.required_provider:raise ValueError('Verbatim aportado no declara generación por IA.')
        elif any(v is not None for v in (self.verbatim_text,self.verbatim_subject,self.verbatim_cta)):
            raise ValueError('El texto literal sólo corresponde al modo verbatim explícito.')
        return self


class RevisionEditInput(RevisionGenerateInput):
    generation_strategy: Literal['online','offline'] | None = None
    replacement_artifacts: tuple[Artifact, ...] = Field(min_length=1, max_length=10000)

    @model_validator(mode='after')
    def edit_parent(self):
        if self.parent_revision_id is None:
            raise ValueError('La edición requiere una revisión padre.')
        if self.generation_strategy or self.reference_id or self.brand_id:raise ValueError('La edición manual no selecciona un caso nuevo.')
        return self


def _enabled():
    if os.getenv('HOOKLIGHT_EMAIL_REVISION_WRITES_ENABLED', 'true').lower() not in {'1', 'true', 'yes'}:
        raise OperatorRepositoryError('La generación y edición de revisiones están deshabilitadas.', status_code=404)


def _revision(cursor, campaign_id, email_id, revision_id):
    cursor.execute('''SELECT id::text AS revision_id,document,content_hash,generation_info,captured_at,
        created_by::text,parent_revision_id::text,parent_revision_hash,legacy_draft_id::text
        FROM campaign_email_revisions WHERE campaign_id=%s AND email_id=%s::uuid AND id=%s::uuid''',
                   (campaign_id, str(email_id), str(revision_id)))
    row = cursor.fetchone()
    if row is None:
        raise OperatorRepositoryError('La revisión no pertenece a este correo.', status_code=404)
    document = Revision.model_validate(row['document'])
    if document_hash('revision', document) != row['content_hash']:
        raise OperatorRepositoryError('La evidencia de contenido no coincide; la operación está bloqueada.', status_code=409)
    from .research_repository import validate_revision_evidence
    validate_revision_evidence(cursor,row)
    cursor.execute('''SELECT s.document,s.content_hash FROM campaign_revision_recipient_sets b
        JOIN campaign_email_recipient_sets s ON (s.id,s.version)=(b.set_id,b.set_version)
        WHERE b.revision_id=%s''', (str(revision_id),))
    row['recipient_set'] = cursor.fetchone()
    return row


def list_email_revisions(principal, campaign_id, email_id, *, limit=50, offset=0):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        email = _email(cursor, campaign_id, email_id)
        cursor.execute('''SELECT id::text AS revision_id,number,origin,provider,model,content_hash,captured_at,
            legacy_draft_id::text FROM campaign_email_revisions WHERE campaign_id=%s AND email_id=%s::uuid
            ORDER BY number LIMIT %s OFFSET %s''', (campaign_id, str(email_id), limit+1, offset))
        rows = list(cursor.fetchall())
    return {'email': email, 'items': rows[:limit], 'has_more': len(rows)>limit, 'limit': limit, 'offset': offset}


def load_email_revision(principal, campaign_id, email_id, revision_id):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        _email(cursor, campaign_id, email_id)
        return _revision(cursor, campaign_id, email_id, revision_id)


def _origin():
    parsed = urlsplit(tracking_base_url())
    return f'{parsed.scheme}://{parsed.netloc}'


def _review_feedback(cursor,email_id,parent):
    if not parent:return None
    cursor.execute('SELECT decision,notes FROM campaign_revision_reviews WHERE email_id=%s AND revision_id=%s ORDER BY number DESC LIMIT 1',(email_id,parent['revision_id']))
    review=cursor.fetchone()
    return ((review['notes'] or '')[:1200] or None) if review and review['decision'] in {'rejected','correction_requested'} else None


def _request_for(row, email):
    values = {k: v for k, v in row.items() if k != 'participant_id'}
    values['campaign_goal'] = values.get('campaign_goal') or 'Concientización preventiva sobre phishing.'
    values['difficulty'] = values.get('difficulty') or 'media'
    request = _request_from_row(InstitutionalParticipantRow(**values))
    # The logical scenario is independent from legacy variant slots.
    return request.model_copy(update={'campaign': request.campaign.model_copy(update={
        'scenario_hint': email['scenario'][:240],
        'campaign_goal': request.campaign.campaign_goal + ' Escenario: ' + email['scenario'],
        'scenario_label':email.get('name'),
        'contextual_generation':True,
        'variant_number':email.get('generation_variant',1),
    })})


def _validate_content(content, request, metadata, scenario, *, enforce_context=False):
    campaign = GeneratedCampaign(**content.model_dump(exclude={'public_origin'}), scenario=scenario,
        risk_signals=metadata.get('risk_signals', []), ethical_notes=metadata.get('ethical_notes', []),
        requires_human_approval=metadata.get('requires_human_approval',True))
    from .generation_context import PROMPT_VERSION
    policy=metadata.get('context_trace',{}).get('policy_version')
    checked=request if enforce_context or policy==PROMPT_VERSION else request.model_copy(update={'campaign':request.campaign.model_copy(update={'contextual_generation':False})})
    result = validate_campaign(campaign, checked)
    if not result.ok:
        raise OperatorRepositoryError('El contenido no pasó la validación: ' + '; '.join(result.warnings), status_code=422)
    if content.public_origin != _origin():
        raise OperatorRepositoryError('El origen de tracking cambió; recuperá el contexto vigente.', status_code=409)
    evidence=metadata.get('research_evidence')
    if evidence:
        from .educational_templates import validate_safe_email
        try:validate_safe_email(content.html_body)
        except ValueError as exc:raise OperatorRepositoryError('HTML de investigación inseguro: '+str(exc),status_code=422) from exc
        if evidence.get('policy_version')=='hooklight.documented-phishing.v2':
            from .research_v2 import validate_generated_prose
            from .generation_context import visible_text
            supplied=' '.join([request.campaign.scenario_hint or '',*[str(s.get('usage') or '') for s in request.organization.declared_system_contexts],
                *[str(b.get('context') or '') for b in request.organization.brand_contexts]])
            try:validate_generated_prose(content.subject+' '+visible_text(content.html_body),authorized_facts=supplied)
            except ValueError as exc:raise OperatorRepositoryError(str(exc),status_code=422) from exc


def _insert_revision(cursor, document, *, info, actor=None, parent=None, legacy_draft=None, project=True):
    digest = document_hash('revision', document)
    cursor.execute('''INSERT INTO campaign_email_revisions
        (id,organization_id,campaign_id,email_id,number,content_hash,document,origin,provider,model,
         generation_info,created_by,parent_revision_id,parent_revision_hash,legacy_draft_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s::jsonb,%s,%s,%s,%s)''',
        (document.revision_id,document.organization_id,document.campaign_id,document.email_id,document.number,
         digest,document.model_dump_json(),document.origin,document.provider,document.model,json.dumps(info),
         actor, parent['revision_id'] if parent else None, parent['content_hash'] if parent else None,legacy_draft))
    for position, artifact in enumerate(document.artifacts, 1):
        cursor.execute('''INSERT INTO campaign_email_artifacts
            (id,organization_id,campaign_id,email_id,revision_id,participant_id,position,content_hash,document)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (artifact.artifact_id,document.organization_id,document.campaign_id,document.email_id,document.revision_id,
             artifact.recipient.participant_id,position,document_hash('artifact',artifact),artifact.model_dump_json()))
        if project:
            content = artifact.content
            metadata = info['artifacts'][str(artifact.artifact_id)]
            cursor.execute('''INSERT INTO ai_campaign_drafts
                (id,organization_id,campaign_id,participant_id,model_kind,artifact_id,variant_number,scenario,
                 subject,sender_name,sender_email,html_body,landing_html,risk_signals,ethical_notes,
                 generation_mode,generation_provider,generation_model,validation_warnings,approval_status)
                VALUES(%s,%s,%s,%s,'domain_v1',%s,NULL,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s::jsonb,'draft')''',
                (uuid5(artifact.artifact_id,'compatible-draft'),document.organization_id,document.campaign_id,
                 artifact.recipient.participant_id,artifact.artifact_id,metadata.get('scenario','Edición manual'),
                 content.subject,content.sender_name,str(content.sender_email),content.html_body,content.landing_html,
                 json.dumps(metadata.get('risk_signals',[])),json.dumps(metadata.get('ethical_notes',[])),
                 metadata.get('generation_mode',document.origin),document.provider,document.model,
                 json.dumps(metadata.get('validation_warnings',[]))))
    return digest


def append_email_revision(principal, campaign_id, email_id, payload, *, edit=False, prepared=None):
    _access(principal, write=True)
    _enabled()
    schema = EditRevisionRequest if edit else GenerateRevisionRequest
    command = schema(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
                     **payload.model_dump(exclude={'recipient_set_id','recipient_set_version','recipient_set_hash','required_provider','generation_strategy','brand_id','reference_id','reference_hash','composition_mode','verbatim_text','verbatim_subject','verbatim_cta'}))
    # B01 command plus an optional pinned B06 scope, covered by the request digest.
    class ScopedCommand(type(command)):
        recipient_set_id: UUID | None = None
        recipient_set_version: int | None = None
        recipient_set_hash: str | None = None
        required_provider: Literal['groq'] | None = None
    command = ScopedCommand(**command.model_dump(),recipient_set_id=payload.recipient_set_id,
        recipient_set_version=payload.recipient_set_version,recipient_set_hash=payload.recipient_set_hash,required_provider=payload.required_provider)
    if payload.generation_strategy:
        class ResearchScopedCommand(ScopedCommand):
            generation_strategy: Literal['online','offline']
            brand_id: UUID | None = None
            reference_id: UUID | None = None
            reference_hash: str | None = None
            composition_mode: Literal['original','verbatim'] = 'original'
            verbatim_text: str | None = None
            verbatim_subject: str | None = None
            verbatim_cta: str | None = None
        command=ResearchScopedCommand(**command.model_dump(),generation_strategy=payload.generation_strategy,
            brand_id=payload.brand_id,reference_id=payload.reference_id,reference_hash=payload.reference_hash,
            composition_mode=payload.composition_mode,verbatim_text=payload.verbatim_text,verbatim_subject=payload.verbatim_subject,verbatim_cta=payload.verbatim_cta)
    digest = document_hash('edit_revision' if edit else 'generate_revision',command)
    if payload.generation_strategy and not edit and prepared is None:
        from .research_generation import prepare_researched_revision
        prepared=prepare_researched_revision(principal,campaign_id,email_id,payload,digest)
        if 'replayed_result' in prepared:return prepared['replayed_result']
        return append_email_revision(principal,campaign_id,email_id,payload,prepared=prepared)
    command_name = 'edit_revision' if edit else 'generate_revision'
    with _organization_cursor(principal) as cursor:
        _campaign(cursor,campaign_id)
        _email(cursor,campaign_id,email_id)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
            (f'b05:request:{principal.organization_id}:{campaign_id}:{command_name}:{payload.idempotency_key}',))
        cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_revision_requests
            WHERE campaign_id=%s AND command=%s AND idempotency_key=%s''',
            (campaign_id,command_name,payload.idempotency_key))
        previous = cursor.fetchone()
        if previous:
            if previous['actor_user_id']!=principal.user_id or previous['request_hash']!=digest:
                raise OperatorRepositoryError('Este intento ya se usó con otros datos.',status_code=409)
            return {**previous['result'],'replayed':True}
        _campaign(cursor,campaign_id,editable=True)
        cursor.execute('SELECT id FROM campaign_emails WHERE id=%s FOR UPDATE',(email_id,))
        email = _email(cursor,campaign_id,email_id)
        if email['version'] != payload.expected_version:
            raise OperatorRepositoryError('El correo cambió; recuperá su versión vigente.',status_code=409)
        cursor.execute('SELECT id FROM campaign_email_revisions WHERE email_id=%s ORDER BY number DESC LIMIT 1',(email_id,))
        latest = cursor.fetchone()
        parent = _revision(cursor,campaign_id,email_id,latest['id']) if latest else None
        if ((str(payload.parent_revision_id) if payload.parent_revision_id else None),payload.parent_revision_hash) != (
            parent['revision_id'] if parent else None,parent['content_hash'] if parent else None):
            raise OperatorRepositoryError('La revisión padre cambió; recuperá el historial.',status_code=409)
        # Lock authority and roster through persistence; reads never run a provider.
        cursor.execute('SELECT id FROM company_systems WHERE organization_id=%s FOR SHARE',(principal.organization_id,))
        snapshot, rows = effective_rows(cursor,campaign_id,email_id)
        if payload.recipient_set_id is not None and (
            str(payload.recipient_set_id),payload.recipient_set_version,payload.recipient_set_hash) != (
            snapshot['document']['recipient_set_id'],snapshot['document']['version'],snapshot['content_hash']):
            raise OperatorRepositoryError('El conjunto cambió; recuperá su versión vigente.',status_code=409)
        requests = {row['participant_id']:_request_for(row,email) for row in rows}
        if prepared:
            feedback=_review_feedback(cursor,email_id,parent)
            for request in requests.values():request.campaign.revision_feedback=feedback
            if (prepared['recipient_set_hash']!=snapshot['content_hash'] or set(prepared['generated'])!=set(requests)):
                raise OperatorRepositoryError('Los destinatarios cambiaron durante la generación.',status_code=409)
            from .research_service import authorized_brand
            if payload.brand_id:authorized_brand(cursor,principal,campaign_id,email_id,payload.brand_id)
            if prepared.get('brand'):authorized_brand(cursor,principal,campaign_id,email_id,prepared['brand']['id'])
            if prepared.get('reference'):
                from .research_repository import reference_is_current,set_research_actor
                set_research_actor(cursor,principal)
                if not reference_is_current(cursor,prepared['reference'].reference_id):
                    raise OperatorRepositoryError('La aprobación del caso cambió durante la generación.',status_code=409)
            for pid,current_request in requests.items():
                old_request=prepared['generated'][pid]['request']
                current_request=current_request.model_copy(update={'organization':current_request.organization.model_copy(update={
                    'preferred_brand_name':old_request.organization.preferred_brand_name})})
                if document_hash('generation_request',current_request)!=document_hash('generation_request',old_request):
                    raise OperatorRepositoryError('El contexto permitido cambió durante la generación.',status_code=409)
            requests={pid:value['request'] for pid,value in prepared['generated'].items()}
        revision_id = uuid5(UUID(principal.organization_id),f'b05:{campaign_id}:{command_name}:{payload.idempotency_key}')
        artifacts, metadata = [], {}
        if edit:
            old = Revision.model_validate(parent['document'])
            old_recipients = tuple(a.recipient for a in old.artifacts)
            from .domain_contracts import RecipientSet
            if old_recipients != RecipientSet.model_validate(snapshot['document']).recipients:
                raise OperatorRepositoryError('El alcance cambió; generá una revisión para el nuevo conjunto.',status_code=409)
            if tuple(a.recipient for a in payload.replacement_artifacts) != old_recipients:
                raise OperatorRepositoryError('La edición conserva los destinatarios de la revisión padre; B06 gestiona el alcance.',status_code=409)
            for replacement, original in zip(payload.replacement_artifacts,old.artifacts):
                pid = str(replacement.recipient.participant_id)
                if pid not in requests or replacement.recipient.address != requests[pid].participant.email:
                    raise OperatorRepositoryError('El destinatario ya no está autorizado.',status_code=409)
                source = parent['generation_info'].get('artifacts',{}).get(str(original.artifact_id),{})
                _validate_content(replacement.content,requests[pid],source,email['scenario'],enforce_context=True)
                artifact = Artifact(artifact_id=uuid5(revision_id,pid),recipient=replacement.recipient,content=replacement.content)
                artifacts.append(artifact)
                metadata[str(artifact.artifact_id)]={**source,'scenario':email['scenario'],'generation_mode':'manual',
                    'provider':None,'model':None,'source_artifact_id':str(original.artifact_id),'validation_warnings':[]}
                if source.get('research_evidence'):
                    from .research_contracts import RevisionResearchEvidence,evidence_hash
                    from .research_v2 import CuratedRevisionEvidence
                    old_evidence=source['research_evidence']
                    evidence_type=CuratedRevisionEvidence if old_evidence.get('policy_version')=='hooklight.documented-phishing.v2' else RevisionResearchEvidence
                    evidence=evidence_type(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
                        revision_id=revision_id,artifact_id=artifact.artifact_id,generation_mode=old_evidence['generation_mode'],basis='generic_educational',
                        brand_id=old_evidence.get('brand_id'),template_id='manual_safe',template_version=1,
                        template_hash=evidence_hash({'html':replacement.content.html_body}),reason='Edición manual: atribución al caso no heredada automáticamente.')
                    metadata[str(artifact.artifact_id)].update(research_evidence=evidence.model_dump(mode='json'),research_evidence_hash=evidence_hash(evidence),research_generation=None)
        else:
            if payload.required_provider and runtime_value('HOOKLIGHT_AI_PROVIDER')!=payload.required_provider:
                raise OperatorRepositoryError('Groq no está configurado; no se generó una versión.',status_code=409)
            if not prepared:
                from .brand_reference import get_reference
                for pid,request in list(requests.items()):
                    reference=get_reference(request)
                    requests[pid]=request.model_copy(update={'organization':request.organization.model_copy(update={'brand_reference':reference})})
                    requests[pid].organization._brand_reference_prepared=True
            for row in rows:
                pid = row['participant_id']
                request = requests[pid]
                campaign = prepared['generated'][pid]['campaign'] if prepared else generate_campaign(request)
                if payload.required_provider and campaign.generation_mode!='ai_provider':
                    reason='; '.join(campaign.validation_warnings)
                    raise OperatorRepositoryError('Groq no produjo contenido válido. No se guardó una versión ni se sustituyó por fallback. '+reason,status_code=502)
                content = Content(**campaign.model_dump(include={'subject','sender_name','sender_email','html_body','landing_html'}),public_origin=_origin())
                _validate_content(content,request,campaign.model_dump(),campaign.scenario,enforce_context=True)
                frozen_recipient=next(r for r in snapshot['document']['recipients'] if str(r['participant_id'])==str(pid))
                artifact = Artifact(artifact_id=uuid5(revision_id,pid),recipient=Recipient.model_validate(frozen_recipient),content=content)
                artifacts.append(artifact)
                metadata[str(artifact.artifact_id)]={**campaign.model_dump(),
                    'request_hash':document_hash('generation_request',request),
                    'provider':runtime_value('HOOKLIGHT_AI_PROVIDER','none') if campaign.generation_mode=='ai_provider' else None,
                    'model':os.getenv('HOOKLIGHT_AI_MODEL','openai/gpt-oss-120b' if is_local_environment() else 'llama-3.3-70b-versatile') if campaign.generation_mode=='ai_provider' else None}
                from .generation_context import trace
                metadata[str(artifact.artifact_id)]['context_trace']=trace(request)
                if prepared:
                    provider_trace=campaign.research_generation.get('provider_trace')
                    metadata[str(artifact.artifact_id)]['context_trace'].update(provider_trace or {
                        'provider_used':False,'provider_payload':None,'provider_payload_hash':None,'prompt_sha256':None})
                metadata[str(artifact.artifact_id)]['context_trace']['source_refs']={
                    'organization_id':principal.organization_id,'campaign_id':campaign_id,'email_id':str(email_id),
                    'participant_id':pid,'authorization_id':row.get('authorization_id'),'recipient_set_hash':snapshot['content_hash']}
                if prepared:
                    from .research_generation import make_evidence
                    from .research_contracts import evidence_hash
                    evidence=make_evidence(principal,campaign_id,email_id,revision_id,artifact.artifact_id,payload,campaign,prepared['reference'],
                        prepared['brand']['canonical_name'] if prepared['brand'] else None)
                    metadata[str(artifact.artifact_id)].update(research_evidence=evidence.model_dump(mode='json'),research_evidence_hash=evidence_hash(evidence))
        # Long generation does not preserve a revoked membership or stale scope.
        membership = auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin','campaign_manager'}:
            raise OperatorRepositoryError('La autorización de la sesión ya no está vigente.',status_code=401)
        effective_rows(cursor,campaign_id,email_id)
        modes = {m['generation_mode'] for m in metadata.values()}
        origin = 'manual' if edit or modes=={'manual_verbatim'} else ('ai_provider' if modes=={'ai_provider'} else 'offline_fallback')
        provider = next((m.get('provider') for m in metadata.values() if m.get('provider')),None) if not edit else None
        model = next((m.get('model') for m in metadata.values() if m.get('model')),None) if not edit else None
        document = Revision(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
            revision_id=revision_id,number=parent['document']['number']+1 if parent else 1,
            origin=origin,provider=provider,model=model,artifacts=tuple(artifacts))
        has_research=any(m.get('research_evidence') for m in metadata.values())
        _insert_revision(cursor,document,info={'artifacts':metadata,'requires_human_approval':True,
            **({'research_policy':next(m['research_evidence']['policy_version'] for m in metadata.values() if m.get('research_evidence'))} if has_research else {}),
            'recipient_set_id':snapshot['document']['recipient_set_id'],'recipient_set_version':snapshot['document']['version'],
            'recipient_set_hash':snapshot['content_hash']},actor=principal.user_id,parent=parent)
        bind_revision(cursor,document,snapshot)
        if has_research:
            from .research_repository import bind_research,set_research_actor
            set_research_actor(cursor,principal)
            for value in metadata.values():bind_research(cursor,value['research_evidence'])
        cursor.execute('UPDATE campaign_emails SET version=version+1,updated_at=NOW() WHERE id=%s RETURNING version',(email_id,))
        version = cursor.fetchone()['version']
        result = _revision(cursor,campaign_id,email_id,revision_id)
        result = json.loads(json.dumps({**result,'email_version':version,'review':'unreviewed',
            'execution_selection':None,'execution_enabled':False},default=str))
        cursor.execute('''INSERT INTO campaign_revision_requests
            (organization_id,campaign_id,command,idempotency_key,actor_user_id,request_hash,email_id,revision_id,result)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id,campaign_id,command_name,payload.idempotency_key,principal.user_id,digest,email_id,revision_id,json.dumps(result)))
        _audit(cursor,principal,command_name,'campaign_email_revision',str(revision_id),
               {'email_id':str(email_id),'campaign_id':campaign_id,'content_hash':result['content_hash']})
        return {**result,'replayed':False}


def capture_legacy_revisions(cursor,campaign_id):
    """Capture once, only B04-accredited draft/participant parents. No reconstruction."""
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b05:capture:{campaign_id}',))
    cursor.execute('''SELECT d.*,l.email_id,p.email AS recipient_address,p.recipient_type,p.shared_mailbox_label
        FROM campaign_legacy_draft_links l JOIN ai_campaign_drafts d
          ON (d.organization_id,d.campaign_id,d.id)=(l.organization_id,l.campaign_id,l.legacy_draft_id)
        JOIN participants p ON (p.organization_id,p.id)=(d.organization_id,d.participant_id)
        WHERE l.campaign_id=%s AND d.model_kind='legacy'
          AND NOT EXISTS(SELECT 1 FROM campaign_email_revisions r WHERE r.email_id=l.email_id)
        ORDER BY d.id FOR SHARE OF d,p''',(campaign_id,))
    rows = list(cursor.fetchall())
    skipped = []
    count = 0
    for row in rows:
        revision_id = uuid5(row['email_id'],'legacy-content-snapshot-v1')
        try:
            artifact = Artifact(artifact_id=uuid5(revision_id,str(row['participant_id'])),
                recipient=Recipient(participant_id=row['participant_id'],address=row['recipient_address'],
                    recipient_type=row['recipient_type'],shared_mailbox_label=row['shared_mailbox_label']),
                content=Content(subject=row['subject'],sender_name=row['sender_name'],sender_email=row['sender_email'],
                    html_body=row['html_body'],landing_html=row['landing_html'],public_origin=_origin()))
            document = Revision(organization_id=row['organization_id'],campaign_id=campaign_id,email_id=row['email_id'],
                revision_id=revision_id,number=1,origin='legacy_snapshot',provider=row['generation_provider'],
                model=row['generation_model'],artifacts=(artifact,))
        except ValidationError as exc:
            skipped.append({'draft_id':str(row['id']),'errors':[
                {'field':'.'.join(map(str,e['loc'])),'type':e['type'],
                 'reason':str(e.get('ctx',{}).get('error',e['type']))[:120]} for e in exc.errors()]})
            continue
        info={'semantics':'available_legacy_content_not_sent_evidence','original_generation_mode':row['generation_mode'],
            'source_updated_at':str(row['updated_at']),'public_origin_semantics':'capture_configuration_not_historical_origin',
            'legacy_review_is_not_revision_approval':True,'artifacts':{str(artifact.artifact_id):{
                key:row[key] for key in ('risk_signals','ethical_notes','validation_warnings','scenario','generation_mode')}}}
        _insert_revision(cursor,document,info=info,legacy_draft=row['id'],project=False)
        count+=1
    return {'captured':count,'invalid_content_skipped':skipped}
