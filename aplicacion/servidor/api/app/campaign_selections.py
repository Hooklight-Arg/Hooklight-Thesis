from contextlib import nullcontext
"""B08: explicit immutable execution intent. No scheduler or transport effects."""
import json
import os
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from . import auth
from .campaign_emails import _access, _campaign, _email
from .campaign_reviews import _effective
from .domain_commands import SelectionRequest
from .domain_contracts import Approval, Contract, Digest, ExecutionItem, ExecutionSelection, RecipientSet, Revision, document_hash
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor


class SelectionPreviewInput(Contract):
    email_ids: tuple[UUID, ...] = Field(min_length=1, max_length=10000)

    @model_validator(mode='after')
    def unique_emails(self):
        if len(set(self.email_ids)) != len(self.email_ids):
            raise ValueError('No se permiten correos duplicados.')
        return self


class SelectionConfirmInput(SelectionPreviewInput):
    selection_id: UUID
    selection_hash: Digest
    preview_hash: Digest
    expected_version: int = Field(ge=1, strict=True)
    idempotency_key: UUID


class SelectionDeselectInput(Contract):
    selection_id: UUID
    selection_hash: Digest
    expected_version: int = Field(ge=1, strict=True)
    idempotency_key: UUID


class SelectionPreviewEvidence(Contract):
    selection: ExecutionSelection
    expected_version: int
    email_versions: dict[str, int]
    excluded_email_ids: tuple[UUID, ...]
    authority: dict


def _access_selection(principal, *, write=False):
    _access(principal)
    if write and principal.role not in {'platform_admin', 'campaign_manager'}:
        raise OperatorRepositoryError('Sólo Admin y gestor pueden seleccionar para ejecución.', status_code=403)
    if write and os.getenv('HOOKLIGHT_EXECUTION_SELECTION_WRITES_ENABLED', 'true').lower() not in {'1', 'true', 'yes'}:
        raise OperatorRepositoryError('La edición del manifiesto está deshabilitada.', status_code=404)


def _json(value):
    return json.loads(json.dumps(value, default=str, ensure_ascii=False))


def _current(cursor, campaign_id):
    cursor.execute('''SELECT id::text AS selection_id,version,state,content_hash,document,excluded_email_ids,
        authority,created_by::text,created_at FROM campaign_execution_selections
        WHERE campaign_id=%s ORDER BY version DESC LIMIT 1''', (campaign_id,))
    return cursor.fetchone()


def _all_emails(cursor, campaign_id, *, lock=False):
    cursor.execute('SELECT id::text FROM campaign_emails WHERE campaign_id=%s ORDER BY id' + (' FOR UPDATE' if lock else ''), (campaign_id,))
    return [row['id'] for row in cursor.fetchall()]


def _authority(cursor, campaign_id):
    # Freeze authorization identity, window and consent policy; B06 validates the
    # precise participant snapshots. Locks prevent changes during confirmation.
    cursor.execute('''SELECT a.id::text,a.authorization_confirmed,a.authorized_scope,a.allowed_start_date,
        a.allowed_end_date,a.accepts_no_real_credentials,a.accepts_educational_use,
        a.accepts_aggregate_reporting,a.accepts_data_minimization,i.operator_review_status
        FROM campaigns c JOIN organization_authorizations a ON a.id=c.authorization_id
        JOIN intake_submissions i ON i.id=a.id WHERE c.id=%s FOR SHARE OF a,i''', (campaign_id,))
    row = cursor.fetchone()
    if row is None:
        raise OperatorRepositoryError('La autorización institucional no existe.', status_code=409)
    return _json(row)


def _item(cursor, campaign_id, email_id):
    email = _email(cursor, campaign_id, email_id)
    effective = _effective(cursor, campaign_id, email, content=True)
    if not effective['usable']:
        raise OperatorRepositoryError(effective['reason'], status_code=409)
    return email, ExecutionItem(revision=Revision.model_validate(effective['revision']['document']),
        approval=Approval.model_validate(effective['approval']['document']),
        recipients=RecipientSet.model_validate(effective['revision']['recipient_set']['document']))


def _unitary(cursor, campaign_id, manifest):
    cursor.execute('SELECT EXISTS(SELECT 1 FROM live_test_runs WHERE campaign_id=%s) AS live', (campaign_id,))
    if cursor.fetchone()['live'] and manifest.planned_deliveries != 1:
        raise OperatorRepositoryError('Live Test requiere exactamente una intención de entrega.', status_code=409)


def _build_preview(cursor, principal, campaign_id, email_ids):
    _campaign(cursor, campaign_id, editable=True)
    current = _current(cursor, campaign_id)
    expected = current['version'] if current else 1  # Empty context is version 1; first persisted version is 2.
    selected = sorted(map(str, email_ids))
    all_ids = _all_emails(cursor, campaign_id)
    items, versions, labels, blocked = [], {}, [], []
    for email_id in selected:
        email = _email(cursor, campaign_id, email_id)  # Ownership failures are never preview blockers.
        try:
            email, item = _item(cursor, campaign_id, email_id)
        except OperatorRepositoryError as exc:
            if exc.status_code != 409:
                raise
            blocked.append({'email_id': email_id, 'name': email['name'], 'reason': str(exc)})
            continue
        items.append(item)
        versions[email_id] = email['version']
        labels.append({'email_id': email_id, 'name': email['name'], 'revision_id': str(item.revision.revision_id),
            'approval_id': str(item.approval.approval_id), 'recipient_count': len(item.recipients.recipients)})
    if blocked:
        return {'can_confirm': False, 'blockers': blocked, 'expected_version': expected, 'execution_enabled': False}
    manifest = ExecutionSelection(organization_id=principal.organization_id, campaign_id=campaign_id,
        selection_id=uuid5(UUID(principal.organization_id), 'execution-selection:' + campaign_id), version=expected + 1, items=tuple(items))
    _unitary(cursor, campaign_id, manifest)
    evidence = SelectionPreviewEvidence(selection=manifest, expected_version=expected, email_versions=versions,
        excluded_email_ids=tuple(UUID(i) for i in all_ids if i not in selected), authority=_authority(cursor, campaign_id))
    return {'can_confirm': True, 'blockers': [], 'selection': manifest.model_dump(mode='json'),
        'selection_hash': document_hash('execution_selection', manifest), 'preview_hash': document_hash('execution_selection_preview', evidence),
        'expected_version': expected, 'excluded_email_ids': list(map(str, evidence.excluded_email_ids)),
        'authority': evidence.authority, 'items': labels, 'counts': _counts(manifest), 'execution_enabled': False}


def _counts(manifest):
    recipients = [r for item in manifest.items for r in item.recipients.recipients]
    return {'selected_emails': len(manifest.items), 'intended_deliveries': manifest.planned_deliveries,
        'unique_recipients': manifest.unique_recipients,
        'unique_addresses': len({str(r.address).casefold() for r in recipients}),
        'shared_mailboxes': len({r.participant_id for r in recipients if r.recipient_type == 'shared_mailbox'}),
        'scheduled_deliveries': 0, 'deliveries_created': 0, 'sent': 0}


def preview_execution_selection(principal, campaign_id, payload):
    _access_selection(principal)
    with _organization_cursor(principal) as cursor:
        return _build_preview(cursor, principal, campaign_id, payload.email_ids)


def _read_selection(cursor, campaign_id, row):
    manifest = ExecutionSelection.model_validate(row['document'])
    if document_hash('execution_selection', manifest) != row['content_hash']:
        raise OperatorRepositoryError('El manifiesto no coincide con su evidencia.', status_code=409)
    blockers = []
    labels = []
    for chosen in manifest.items:
        email = _email(cursor, campaign_id, chosen.revision.email_id)
        reason = None
        if row['state'] == 'selected':
            try:
                _, now = _item(cursor, campaign_id, chosen.revision.email_id)
                if now != chosen:
                    reason = 'Cambió la aprobación o el conjunto de destinatarios; confirmá una selección nueva.'
            except OperatorRepositoryError as exc:
                if exc.status_code != 409:
                    raise
                reason = str(exc)
        if reason:
            blockers.append({'email_id': email['email_id'], 'reason': reason})
        labels.append({'email_id': email['email_id'], 'name': email['name'], 'selected': row['state'] == 'selected',
            'revision_id': str(chosen.revision.revision_id), 'approval_id': str(chosen.approval.approval_id),
            'recipient_count': len(chosen.recipients.recipients), 'block_reason': reason})
    if row['state'] == 'selected' and _authority(cursor, campaign_id) != row['authority']:
        blockers.append({'reason': 'Cambió la autorización institucional; confirmá una selección nueva.'})
    counts = _counts(manifest) if row['state'] == 'selected' else dict.fromkeys(_counts(manifest), 0)
    return {'selection': _json(row), 'items': labels, 'counts': counts, 'blockers': blockers,
        'usable': row['state'] == 'selected' and not blockers, 'execution_enabled': False}


def load_execution_selection(principal, campaign_id, *, version=None):
    _access_selection(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        if version is None:
            row = _current(cursor, campaign_id)
        else:
            cursor.execute('''SELECT id::text AS selection_id,version,state,content_hash,document,excluded_email_ids,
                authority,created_by::text,created_at FROM campaign_execution_selections WHERE campaign_id=%s AND version=%s''', (campaign_id, version))
            row = cursor.fetchone()
            if row is None:
                raise OperatorRepositoryError('La versión del manifiesto no existe.', status_code=404)
        if row is None:
            return {'selection': None, 'expected_version': 1, 'usable': False, 'execution_enabled': False,
                'legacy_schedule': 'Se conserva como evidencia legacy; no acredita selección B08.'}
        result = _read_selection(cursor, campaign_id, row)
        latest = _current(cursor, campaign_id)
        result['expected_version'] = latest['version']
        if row['version'] != latest['version']:
            result['usable'] = False
            result['blockers'].append({'reason': 'Es una versión histórica del manifiesto.'})
        return result


def confirm_execution_selection(principal, campaign_id, payload, *, deselect=False, _cursor=None):
    _access_selection(principal, write=True)
    command_name = 'deselect_execution' if deselect else 'select_execution'
    class SelectionCommand(SelectionRequest):
        email_ids: tuple[UUID, ...] = ()
        preview_hash: Digest | None = None
    command = SelectionCommand(organization_id=principal.organization_id, campaign_id=campaign_id, **payload.model_dump())
    digest = document_hash(command_name, command)
    with (nullcontext(_cursor) if _cursor is not None else _organization_cursor(principal)) as cursor:
        cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true)", (principal.user_id,))
        _campaign(cursor, campaign_id)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b08:{principal.organization_id}:{campaign_id}',))
        cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_selection_requests
            WHERE campaign_id=%s AND command=%s AND idempotency_key=%s''', (campaign_id, command_name, payload.idempotency_key))
        previous = cursor.fetchone()
        if previous:
            if previous['actor_user_id'] != principal.user_id or previous['request_hash'] != digest:
                raise OperatorRepositoryError('Este intento ya se usó con otros datos.', status_code=409)
            return {**previous['result'], 'replayed': True}
        _campaign(cursor, campaign_id, editable=True)  # Includes no deliveries/claims.
        _all_emails(cursor, campaign_id, lock=True)  # Same row locks as B05/B06/B07, stable ordering.
        current = _current(cursor, campaign_id)
        if payload.expected_version != (current['version'] if current else 1):
            raise OperatorRepositoryError('La selección cambió; recuperá el manifiesto vigente.', status_code=409)
        if deselect:
            if current is None or current['state'] != 'selected':
                raise OperatorRepositoryError('No hay selección vigente para deseleccionar.', status_code=409)
            if current['selection_id'] != str(payload.selection_id) or current['content_hash'] != payload.selection_hash:
                raise OperatorRepositoryError('La referencia a deseleccionar cambió.', status_code=409)
            manifest = ExecutionSelection.model_validate({**current['document'], 'version': current['version'] + 1})
            excluded = _all_emails(cursor, campaign_id)
            authority = current['authority']  # Withdrawal never requires still-valid consent/approval.
            state = 'not_selected'
        else:
            preview = _build_preview(cursor, principal, campaign_id, payload.email_ids)
            if not preview['can_confirm']:
                raise OperatorRepositoryError('La selección contiene correos bloqueados; recuperá el preview.', status_code=409)
            if (preview['selection']['selection_id'] != str(payload.selection_id) or preview['selection_hash'] != payload.selection_hash
                    or preview['preview_hash'] != payload.preview_hash):
                raise OperatorRepositoryError('El preview cambió; revisá contenido, destinatarios y consentimiento.', status_code=409)
            manifest = ExecutionSelection.model_validate(preview['selection'])
            excluded, authority, state = preview['excluded_email_ids'], preview['authority'], 'selected'
        membership = auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin', 'campaign_manager'}:
            raise OperatorRepositoryError('La autoridad de la sesión ya no está vigente.', status_code=401)
        cursor.execute('''INSERT INTO campaign_execution_selections
            (id,version,organization_id,campaign_id,state,content_hash,document,excluded_email_ids,authority,created_by)
            VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)''',
            (manifest.selection_id, manifest.version, principal.organization_id, campaign_id, state,
             document_hash('execution_selection', manifest), manifest.model_dump_json(), json.dumps(excluded), json.dumps(authority), principal.user_id))
        for position, item in enumerate(manifest.items, 1):
            cursor.execute('''INSERT INTO campaign_execution_items
                (selection_id,selection_version,organization_id,campaign_id,email_id,position,revision_id,revision_hash,
                 approval_id,set_id,set_version,set_hash,document) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
                (manifest.selection_id, manifest.version, principal.organization_id, campaign_id, item.revision.email_id, position,
                 item.revision.revision_id, item.approval.revision_hash, item.approval.approval_id, item.recipients.recipient_set_id,
                 item.recipients.version, document_hash('recipient_set', item.recipients), item.model_dump_json()))
        result = _json({'selection': _current(cursor, campaign_id), 'counts': _counts(manifest) if not deselect else dict.fromkeys(_counts(manifest), 0),
            'expected_version': manifest.version, 'execution_enabled': False})
        cursor.execute('''INSERT INTO campaign_selection_requests
            (organization_id,campaign_id,command,idempotency_key,actor_user_id,request_hash,selection_id,selection_version,result)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id, campaign_id, command_name, payload.idempotency_key, principal.user_id, digest,
             manifest.selection_id, manifest.version, json.dumps(result)))
        _audit(cursor, principal, command_name, 'campaign_execution_selection', str(manifest.selection_id),
            {'campaign_id': campaign_id, 'version': manifest.version, 'state': state})
        return {**result, 'replayed': False}
