"""B06: immutable recipient snapshots on an Email, never authority to send."""
import json
import os
from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from . import auth
from .campaign_emails import _access, _campaign, _email, email_changes_allowed
from .domain_contracts import Contract, Recipient, RecipientSet, document_hash
from .operator_repository import OperatorRepositoryError, _audit, _generation_rows, _organization_cursor


class RecipientSelectionInput(Contract):
    idempotency_key: UUID
    expected_version: int = Field(ge=1, strict=True)
    basis: Literal['explicit', 'all_authorized_snapshot'] = 'explicit'
    participant_ids: tuple[UUID, ...] = Field(default=(), max_length=10000)

    @model_validator(mode='after')
    def selection(self):
        if self.basis == 'explicit' and not self.participant_ids:
            raise ValueError('Seleccioná al menos un destinatario.')
        if self.basis == 'all_authorized_snapshot' and self.participant_ids:
            raise ValueError('Todos se resuelve desde el roster autorizado en servidor.')
        if len(set(self.participant_ids)) != len(self.participant_ids):
            raise ValueError('No se permiten destinatarios duplicados.')
        return self


def current_set(cursor, email_id):
    cursor.execute('''SELECT document,content_hash,provenance,captured_at FROM campaign_email_recipient_sets
        WHERE email_id=%s ORDER BY version DESC LIMIT 1''', (email_id,))
    row = cursor.fetchone()
    if row:
        document = RecipientSet.model_validate(row['document'])
        if document_hash('recipient_set', document) != row['content_hash']:
            raise OperatorRepositoryError('El conjunto de destinatarios no coincide con su evidencia.', status_code=409)
    return row


def authorized_rows(cursor, campaign_id):
    # Same authority/roster and locks as B05; no import, people creation or expansion.
    cursor.execute('SELECT id FROM company_systems WHERE organization_id=hooklight_current_organization_id() FOR SHARE')
    rows = _generation_rows(cursor, campaign_id)
    cursor.execute('''SELECT 1 FROM campaigns c JOIN organization_authorizations a ON a.id=c.authorization_id
        WHERE c.id=%s AND a.accepts_no_real_credentials AND a.accepts_educational_use
          AND a.accepts_aggregate_reporting AND a.accepts_data_minimization
          AND a.authorized_scope='simulacion_controlada_de_phishing'
          AND a.allowed_start_date IS NOT NULL AND a.allowed_end_date>=clock_timestamp()
          AND a.allowed_end_date>=a.allowed_start_date''', (campaign_id,))
    if cursor.fetchone() is None:
        raise OperatorRepositoryError('La autorización institucional no está vigente.', status_code=409)
    return rows


def recipient_from_row(row):
    from .organization_sites import site_snapshot
    return Recipient(participant_id=row['participant_id'], address=row['email'],
        recipient_type=row['recipient_type'], shared_mailbox_label=row.get('shared_mailbox_label'), site=site_snapshot(row))


def effective_rows(cursor, campaign_id, email_id):
    snapshot = current_set(cursor, email_id)
    if snapshot is None:
        raise OperatorRepositoryError('Elegí destinatarios explícitos antes de generar contenido.', status_code=409)
    document = RecipientSet.model_validate(snapshot['document'])
    roster = {row['participant_id']: row for row in authorized_rows(cursor, campaign_id)}
    rows = []
    for recipient in document.recipients:
        row = roster.get(str(recipient.participant_id))
        current = recipient_from_row(row) if row else None
        if current and recipient.site is None:
            current = current.model_copy(update={'site':None})
        if row is None or current != recipient:
            raise OperatorRepositoryError('Un destinatario perdió consentimiento o cambió; revisá el conjunto.', status_code=409)
        rows.append(row)
    return snapshot, rows


def selection_counts(document):
    recipients = document['recipients'] if document else []
    return {'assigned_recipients': len(recipients),
        'unique_addresses': len({r['address'].casefold() for r in recipients}),
        'shared_mailboxes': sum(r['recipient_type'] == 'shared_mailbox' for r in recipients),
        'planned_deliveries_if_selected': len(recipients), 'deliveries_created': 0}


def load_email_recipients(principal, campaign_id, email_id, *, version=None):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        campaign = _campaign(cursor, campaign_id)
        campaign_editable = email_changes_allowed(cursor, campaign)
        editable = principal.role in {'platform_admin', 'campaign_manager'} and campaign_editable
        can_review_references = principal.role == 'approver' and campaign_editable
        edit_block_reason = None
        if editable:
            try:
                # Preview also requires the approved institutional roster and systems.
                # A blocked edit must not prevent reading the recorded recipient set.
                authorized_rows(cursor, campaign_id)
            except OperatorRepositoryError as exc:
                if exc.status_code != 409:
                    raise
                editable = False
                edit_block_reason = str(exc)
        email = _email(cursor, campaign_id, email_id)
        if version is None:
            snapshot = current_set(cursor, email_id)
        else:
            cursor.execute('''SELECT document,content_hash,provenance,captured_at FROM campaign_email_recipient_sets
                WHERE email_id=%s AND version=%s''', (email_id, version))
            snapshot = cursor.fetchone()
            if snapshot is None:
                raise OperatorRepositoryError('La versión de destinatarios no existe.', status_code=404)
        if snapshot and document_hash('recipient_set', RecipientSet.model_validate(snapshot['document'])) != snapshot['content_hash']:
            raise OperatorRepositoryError('El conjunto no coincide con su evidencia.', status_code=409)
    return {'email': email, 'recipient_set': snapshot, 'counts': selection_counts(snapshot['document'] if snapshot else None),
        'execution_enabled': False, 'editable': editable, 'edit_block_reason': edit_block_reason,
        'can_review_references': can_review_references}


def preview_email_recipients(principal, campaign_id, email_id):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id, editable=True)
        email = _email(cursor, campaign_id, email_id)
        rows = authorized_rows(cursor, campaign_id)
        current = current_set(cursor, email_id)
        chosen = {r['participant_id'] for r in current['document']['recipients']} if current else set()
        items = [{'participant_id': row['participant_id'], 'name': ' '.join(filter(None, [row['first_name'], row['last_name']])),
            'address': row['email'], 'recipient_type': row['recipient_type'],
            'shared_mailbox_label': row.get('shared_mailbox_label'), 'assigned': row['participant_id'] in chosen} for row in rows]
    return {'email': email, 'items': items, 'recipient_set': current, 'execution_enabled': False}


def insert_set(cursor, document, *, actor=None, legacy_draft=None):
    digest = document_hash('recipient_set', document)
    cursor.execute('''INSERT INTO campaign_email_recipient_sets
        (id,version,organization_id,campaign_id,email_id,basis,content_hash,document,created_by,provenance,legacy_draft_id)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)''',
        (document.recipient_set_id,document.version,document.organization_id,document.campaign_id,document.email_id,
         document.basis,digest,document.model_dump_json(),actor,'legacy_draft_snapshot' if legacy_draft else 'explicit_selection',legacy_draft))
    for position, recipient in enumerate(document.recipients, 1):
        cursor.execute('''INSERT INTO campaign_email_recipient_members
            (set_id,set_version,organization_id,campaign_id,email_id,participant_id,position,address,recipient_type,document)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (document.recipient_set_id,document.version,document.organization_id,document.campaign_id,document.email_id,
             recipient.participant_id,position,str(recipient.address),recipient.recipient_type,recipient.model_dump_json()))
    return digest


def bind_revision(cursor, document, snapshot):
    selected = RecipientSet.model_validate(snapshot['document'])
    cursor.execute('''INSERT INTO campaign_revision_recipient_sets
        (organization_id,campaign_id,email_id,revision_id,set_id,set_version)
        VALUES(%s,%s,%s,%s,%s,%s)''',
        (document.organization_id,document.campaign_id,document.email_id,document.revision_id,selected.recipient_set_id,selected.version))


def replace_email_recipients(principal, campaign_id, email_id, payload):
    _access(principal, write=True)
    if os.getenv('HOOKLIGHT_EMAIL_RECIPIENT_WRITES_ENABLED','true').lower() not in {'1','true','yes'}:
        raise OperatorRepositoryError('La edición de destinatarios está deshabilitada.', status_code=404)
    class Command(RecipientSelectionInput):
        organization_id: UUID
        campaign_id: str
        email_id: UUID
    command = Command(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,**payload.model_dump())
    digest = document_hash('replace_recipients', command)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        _email(cursor, campaign_id, email_id)
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
            (f'b06:{principal.organization_id}:{campaign_id}:{payload.idempotency_key}',))
        cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_recipient_requests
            WHERE campaign_id=%s AND idempotency_key=%s''', (campaign_id,payload.idempotency_key))
        prior = cursor.fetchone()
        if prior:
            if prior['actor_user_id'] != principal.user_id or prior['request_hash'] != digest:
                raise OperatorRepositoryError('Este intento ya se usó con otros datos.',status_code=409)
            return {**prior['result'],'replayed':True}
        _campaign(cursor, campaign_id, editable=True)
        cursor.execute('SELECT id FROM campaign_emails WHERE id=%s FOR UPDATE', (email_id,))
        email = _email(cursor,campaign_id,email_id)
        if email['version'] != payload.expected_version:
            raise OperatorRepositoryError('El correo cambió; recuperá su versión vigente.',status_code=409)
        rows = authorized_rows(cursor,campaign_id)
        ids = {str(pid) for pid in payload.participant_ids}
        selected = rows if payload.basis == 'all_authorized_snapshot' else [r for r in rows if r['participant_id'] in ids]
        if len(selected) != (len(rows) if payload.basis == 'all_authorized_snapshot' else len(ids)):
            raise OperatorRepositoryError('Hay destinatarios fuera del roster autorizado o sin consentimiento.',status_code=409)
        cursor.execute("SELECT EXISTS(SELECT 1 FROM live_test_runs WHERE campaign_id=%s) AS live",(campaign_id,))
        if cursor.fetchone()['live'] and len(selected) != 1:
            raise OperatorRepositoryError('Live Test requiere exactamente un destinatario.',status_code=409)
        previous = current_set(cursor,email_id)
        document = RecipientSet(organization_id=principal.organization_id,campaign_id=campaign_id,email_id=email_id,
            recipient_set_id=uuid5(UUID(str(email_id)),'recipient-set-v1'),version=previous['document']['version']+1 if previous else 1,
            basis=payload.basis,recipients=tuple(recipient_from_row(r) for r in selected))
        membership = auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin','campaign_manager'}:
            raise OperatorRepositoryError('La autorización de la sesión ya no está vigente.',status_code=401)
        insert_set(cursor,document,actor=principal.user_id)
        cursor.execute('UPDATE campaign_emails SET version=version+1,updated_at=NOW() WHERE id=%s RETURNING version',(email_id,))
        version = cursor.fetchone()['version']
        result = {'recipient_set':current_set(cursor,email_id),'email_version':version,'execution_enabled':False,
            'counts':selection_counts(document.model_dump(mode='json'))}
        result = json.loads(json.dumps(result,default=str))
        cursor.execute('''INSERT INTO campaign_recipient_requests
            (organization_id,campaign_id,email_id,idempotency_key,actor_user_id,request_hash,set_id,set_version,result)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id,campaign_id,email_id,payload.idempotency_key,principal.user_id,digest,
             document.recipient_set_id,document.version,json.dumps(result)))
        _audit(cursor,principal,'replace_recipients','campaign_email',str(email_id),
            {'campaign_id':campaign_id,'set_version':document.version,'recipient_count':len(selected),'content_hash':document_hash('recipient_set',document)})
        return {**result,'replayed':False}


def capture_legacy_recipients(cursor, campaign_id):
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(f'b06:legacy:{campaign_id}',))
    cursor.execute('''SELECT l.*,p.id AS participant_id,p.email,p.recipient_type,p.shared_mailbox_label
        FROM campaign_legacy_draft_links l JOIN ai_campaign_drafts d
          ON (d.organization_id,d.campaign_id,d.id)=(l.organization_id,l.campaign_id,l.legacy_draft_id)
        JOIN participants p ON (p.organization_id,p.id)=(d.organization_id,d.participant_id)
        WHERE l.campaign_id=%s AND NOT EXISTS(SELECT 1 FROM campaign_email_recipient_sets s WHERE s.email_id=l.email_id)
        ORDER BY l.email_id FOR SHARE OF d,p''',(campaign_id,))
    rows = list(cursor.fetchall())
    for row in rows:
        document = RecipientSet(organization_id=row['organization_id'],campaign_id=campaign_id,email_id=row['email_id'],
            recipient_set_id=uuid5(row['email_id'],'recipient-set-v1'),version=1,basis='explicit',recipients=(recipient_from_row(row),))
        insert_set(cursor,document,legacy_draft=row['legacy_draft_id'])
        cursor.execute('SELECT document FROM campaign_email_revisions WHERE email_id=%s AND legacy_draft_id=%s',
            (row['email_id'],row['legacy_draft_id']))
        revisions = list(cursor.fetchall())
        from .domain_contracts import Revision
        for revision in revisions:
            bind_revision(cursor,Revision.model_validate(revision['document']),{'document':document.model_dump(mode='json')})
    return {'captured':len(rows)}
