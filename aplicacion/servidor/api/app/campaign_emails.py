"""B04 identities, durable commands and read-only legacy evidence adapters.

Legacy correspondence means one known draft, never a reconstructed revision or
the text actually sent. B05 owns generation/revisions of explicitly created emails.
"""
import json
import os
import re
import unicodedata
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import Field, field_validator

from .domain_commands import COMMANDS, CreateEmailRequest
from .domain_contracts import Contract, EmailDocument, document_hash
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor


def human_text(value):
    if not isinstance(value, str):
        raise ValueError('Escribí un texto humano visible.')
    value = value.strip()
    if not value or any(unicodedata.category(c).startswith('C') for c in value):
        raise ValueError('Escribí un texto visible sin caracteres de control.')
    return value


class EmailCreateInput(Contract):
    name: str = Field(min_length=1, max_length=240, strict=True)
    scenario: str = Field(min_length=1, max_length=1000, strict=True)
    idempotency_key: UUID
    expected_version: int = Field(default=1, ge=1, le=1, strict=True)

    _text = field_validator('name', 'scenario', mode='before')(human_text)


class EmailRenameInput(Contract):
    name: str = Field(min_length=1, max_length=240, strict=True)
    expected_version: int = Field(ge=1, strict=True)
    idempotency_key: UUID

    _text = field_validator('name', mode='before')(human_text)


def _access(principal, *, write=False):
    roles = COMMANDS['create_email'].roles if write else {'platform_admin', 'campaign_manager', 'approver'}
    if principal.role not in roles:
        raise OperatorRepositoryError('No tenés permiso para gestionar estos correos.', status_code=403)
    if write and os.getenv('HOOKLIGHT_EMAIL_IDENTITY_WRITES_ENABLED', 'true').strip().lower() not in {'1', 'true', 'yes'}:
        raise OperatorRepositoryError('Las altas y cambios de correos están deshabilitados.', status_code=404)


def email_changes_allowed(cursor, campaign):
    """The same capability for recipient reads and email mutation guards."""
    if (os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED', 'false').lower() in {'true', '1', 'yes'}
            and campaign['status'] in {'draft', 'approved', 'scheduled', 'running'}
            and campaign['results_closed_at'] is None and campaign['execution_mode'] == 'local_safe'):
        return True
    cursor.execute('SELECT EXISTS(SELECT 1 FROM campaign_deliveries WHERE campaign_id=%s)', (campaign['id'],))
    return (campaign['status'] == 'draft' and not campaign['is_active']
            and campaign['execution_mode'] in {'local_safe', 'local_live_test'}
            and campaign['results_closed_at'] is None and not cursor.fetchone()['exists'])


def _campaign(cursor, campaign_id, *, editable=False):
    cursor.execute('''SELECT id,name,organization_id::text,status,is_active,execution_mode,
        results_closed_at FROM campaigns WHERE id=%s FOR SHARE''', (campaign_id,))
    campaign = cursor.fetchone()
    if campaign is None:
        raise OperatorRepositoryError('La campaña no existe en esta organización.', status_code=404)
    if editable and not email_changes_allowed(cursor, campaign):
        raise OperatorRepositoryError('La campaña no admite cambios de correos; conserva su lectura compatible.', status_code=409)
    return campaign


EMAIL_COLUMNS = 'id::text AS email_id,organization_id::text,campaign_id,name,scenario,origin,version,created_at,updated_at,generation_variant'


def _email(cursor, campaign_id, email_id):
    cursor.execute(f'SELECT {EMAIL_COLUMNS} FROM campaign_emails WHERE campaign_id=%s AND id=%s::uuid',
                   (campaign_id, str(email_id)))
    email = cursor.fetchone()
    if email is None:
        raise OperatorRepositoryError('El correo no pertenece a esta campaña.', status_code=404)
    return email


def _request(cursor, principal, campaign_id, command, key, digest):
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                   (f'b04:{principal.organization_id}:{campaign_id}:{command}:{key}',))
    cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_email_requests
        WHERE organization_id=%s::uuid AND campaign_id=%s AND command=%s AND idempotency_key=%s::uuid''',
                   (principal.organization_id, campaign_id, command, str(key)))
    previous = cursor.fetchone()
    if previous:
        if previous['actor_user_id'] != principal.user_id or previous['request_hash'] != digest:
            raise OperatorRepositoryError('Este intento ya se usó con otros datos.', status_code=409)
        return {'email': previous['result'], 'replayed': True}


def _receipt(cursor, principal, campaign_id, command, key, digest, email):
    # Stable JSON operation result survives later renames and response loss.
    result = json.loads(json.dumps(email, default=str, ensure_ascii=False))
    cursor.execute('''INSERT INTO campaign_email_requests
        (organization_id,campaign_id,command,idempotency_key,actor_user_id,request_hash,email_id,result)
        VALUES(%s::uuid,%s,%s,%s::uuid,%s::uuid,%s,%s::uuid,%s::jsonb)''',
                   (principal.organization_id, campaign_id, command, str(key), principal.user_id,
                    digest, email['email_id'], json.dumps(result, ensure_ascii=False)))
    _audit(cursor, principal, command, 'campaign_email', email['email_id'], {'campaign_id': campaign_id})
    return {'email': result, 'replayed': False}


def create_campaign_email(principal, campaign_id, payload: EmailCreateInput):
    _access(principal, write=True)
    command = CreateEmailRequest(organization_id=principal.organization_id, campaign_id=campaign_id,
                                 **payload.model_dump())
    digest = document_hash('create_email', command)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        previous = _request(cursor, principal, campaign_id, 'create_email', payload.idempotency_key, digest)
        if previous:
            return previous
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b04:bridge:{campaign_id}',))
        _campaign(cursor, campaign_id, editable=True)
        email_id = uuid5(UUID(principal.organization_id), f'email:{campaign_id}:{payload.idempotency_key}')
        EmailDocument(email_id=email_id, organization_id=principal.organization_id, campaign_id=campaign_id,
                      name=payload.name, scenario=payload.scenario)
        cursor.execute('''INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin)
            VALUES(%s,%s::uuid,%s,%s,%s,'explicit')''',
                       (email_id, principal.organization_id, campaign_id, payload.name, payload.scenario))
        return _receipt(cursor, principal, campaign_id, 'create_email', payload.idempotency_key, digest,
                        _email(cursor, campaign_id, email_id))


def rename_campaign_email(principal, campaign_id, email_id, payload: EmailRenameInput):
    _access(principal, write=True)
    # Include resource/context in the hash; a retry cannot target another email.
    class RenameCommand(EmailRenameInput):
        organization_id: UUID
        campaign_id: str
        email_id: UUID
    command = RenameCommand(organization_id=principal.organization_id, campaign_id=campaign_id,
                            email_id=email_id, **payload.model_dump())
    digest = document_hash('rename_email', command)
    with _organization_cursor(principal) as cursor:
        _campaign(cursor, campaign_id)
        previous = _request(cursor, principal, campaign_id, 'rename_email', payload.idempotency_key, digest)
        if previous:
            return previous
        _campaign(cursor, campaign_id, editable=True)
        # A visible title is metadata even for historical/live campaigns. This
        # operation cannot modify revision documents, selections or execution.
        _email(cursor, campaign_id, email_id)
        cursor.execute('''UPDATE campaign_emails SET name=%s,version=version+1,updated_at=NOW()
            WHERE id=%s::uuid AND campaign_id=%s AND version=%s RETURNING id''',
                       (payload.name, str(email_id), campaign_id, payload.expected_version))
        if cursor.fetchone() is None:
            raise OperatorRepositoryError('El título cambió; recuperá la versión vigente.', status_code=409)
        return _receipt(cursor, principal, campaign_id, 'rename_email', payload.idempotency_key, digest,
                        _email(cursor, campaign_id, email_id))


def list_campaign_emails(principal, campaign_id, *, limit=50, offset=0):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        campaign = _campaign(cursor, campaign_id)
        cursor.execute(f'''SELECT {EMAIL_COLUMNS} FROM campaign_emails WHERE campaign_id=%s
            ORDER BY created_at,id LIMIT %s OFFSET %s''', (campaign_id, limit + 1, offset))
        items = list(cursor.fetchall())
        cursor.execute('''SELECT count(*) AS count FROM ai_campaign_drafts d
            WHERE d.campaign_id=%s AND NOT EXISTS(SELECT 1 FROM campaign_legacy_draft_links l
              WHERE l.legacy_draft_id=d.id AND l.organization_id=d.organization_id AND l.campaign_id=d.campaign_id)''',
                       (campaign_id,))
        unknown = cursor.fetchone()['count']
    return {'campaign': campaign, 'items': items[:limit], 'limit': limit, 'offset': offset,
            'has_more': len(items) > limit, 'legacy_unmapped_drafts': unknown, 'revisions_enabled': True}


def load_campaign_email(principal, campaign_id, email_id):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        campaign = _campaign(cursor, campaign_id)
        email = _email(cursor, campaign_id, email_id)
        cursor.execute('''SELECT d.id::text AS draft_id,d.participant_id::text,d.variant_number,d.scenario,
            d.subject,d.sender_name,d.sender_email,d.html_body,d.landing_html,d.generation_mode,
            d.approval_status,d.approved_by,d.approved_at,l.provenance,l.captured_at
            FROM campaign_legacy_draft_links l JOIN ai_campaign_drafts d
              ON (d.organization_id,d.campaign_id,d.id)=(l.organization_id,l.campaign_id,l.legacy_draft_id)
            WHERE l.campaign_id=%s AND l.email_id=%s::uuid''', (campaign_id, str(email_id)))
        content = cursor.fetchone()
        cursor.execute('SELECT id::text FROM campaign_email_revisions WHERE email_id=%s ORDER BY number DESC LIMIT 1',
                       (str(email_id),))
        latest = cursor.fetchone()
    return {'campaign': campaign, 'email': email, 'legacy_content': content,
            'content_semantics': 'current_legacy_draft_not_sent_snapshot' if content else 'empty',
            'revision_id': latest['id'] if latest else None, 'revisions_enabled': True, 'execution_selection': None}


def legacy_email_id(draft_id):
    return uuid5(NAMESPACE_URL, f'hooklight:email:legacy:v1:{UUID(str(draft_id))}')


def legacy_label(value, maximum, fallback):
    try:
        value = human_text(value)
    except ValueError:
        return fallback
    if re.fullmatch(r'(?:scenario-|draft-|email-)?[0-9a-fA-F-]{32,36}', value):
        return fallback
    return value[:maximum]


def bridge_legacy_drafts(cursor, campaign_id):
    """Only explicit, consistent parents; serialize/reuse mapping by original ID.

    Runs in the caller's tenant transaction. No original draft/evidence is updated.
    Campaigns may be closed/live: adding a correspondence never promotes execution.
    """
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b04:bridge:{campaign_id}',))
    cursor.execute('''SELECT d.id,d.organization_id,d.subject,d.scenario FROM ai_campaign_drafts d
        JOIN campaigns c ON c.id=d.campaign_id AND c.organization_id=d.organization_id
        WHERE d.campaign_id=%s AND d.model_kind='legacy' AND d.organization_id=hooklight_current_organization_id()
          AND (d.participant_id IS NULL OR EXISTS(SELECT 1 FROM participants p
              WHERE p.id=d.participant_id AND p.organization_id=d.organization_id))
          AND NOT EXISTS(SELECT 1 FROM campaign_legacy_draft_links l WHERE l.legacy_draft_id=d.id)
        ORDER BY d.id FOR SHARE OF d,c''', (campaign_id,))
    rows = list(cursor.fetchall())
    for row in rows:
        email_id = legacy_email_id(row['id'])
        cursor.execute('''INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin)
            VALUES(%s,%s,%s,%s,%s,'legacy_draft')''',
                       (email_id, row['organization_id'], campaign_id,
                        legacy_label(row['subject'], 240, 'Correo histórico'),
                        legacy_label(row['scenario'], 1000, 'Escenario histórico sin título')))
        cursor.execute('''INSERT INTO campaign_legacy_draft_links
            (legacy_draft_id,organization_id,campaign_id,email_id) VALUES(%s,%s,%s,%s)''',
                       (row['id'], row['organization_id'], campaign_id, email_id))
    return len(rows)


def require_legacy_generation(cursor, campaign_id):
    # The old writer has no explicit email target. Do not silently attach its
    # variants to new identities before B05 supplies generation by email.
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b04:bridge:{campaign_id}',))
    cursor.execute("SELECT EXISTS(SELECT 1 FROM campaign_emails WHERE campaign_id=%s AND origin='explicit')",
                   (campaign_id,))
    if cursor.fetchone()['exists']:
        raise OperatorRepositoryError('Esta campaña contiene correos explícitos; generá una revisión desde el correo elegido.', status_code=409)


def load_legacy_email_attributions(principal, campaign_id):
    _access(principal)
    with _organization_cursor(principal) as cursor:
        campaign = _campaign(cursor, campaign_id)
        cursor.execute('''SELECT d.id::text AS delivery_id,d.draft_id::text,l.email_id::text,
            CASE WHEN l.email_id IS NULL THEN 'legacy_unattributed' ELSE 'legacy_draft_link' END AS attribution
            FROM campaign_deliveries d LEFT JOIN ai_campaign_drafts source
              ON (source.organization_id,source.campaign_id,source.id,source.participant_id)=
                 (d.organization_id,d.campaign_id,d.draft_id,d.participant_id)
            LEFT JOIN campaign_legacy_draft_links l
              ON (l.organization_id,l.campaign_id,l.legacy_draft_id)=(source.organization_id,source.campaign_id,source.id)
            WHERE d.campaign_id=%s ORDER BY d.id''', (campaign_id,))
        deliveries = list(cursor.fetchall())
        cursor.execute('''SELECT e.id::text AS event_id,e.delivery_id::text,l.email_id::text,
            CASE WHEN l.email_id IS NULL THEN 'legacy_unattributed' ELSE 'legacy_draft_link' END AS attribution
            FROM events e LEFT JOIN campaign_deliveries d
              ON d.id=e.delivery_id AND d.campaign_id=e.campaign_id AND d.participant_id=e.user_id
            LEFT JOIN ai_campaign_drafts source
              ON (source.organization_id,source.campaign_id,source.id,source.participant_id)=
                 (d.organization_id,d.campaign_id,d.draft_id,d.participant_id)
            LEFT JOIN campaign_legacy_draft_links l
              ON (l.organization_id,l.campaign_id,l.legacy_draft_id)=(source.organization_id,source.campaign_id,source.id)
            WHERE e.campaign_id=%s ORDER BY e.id''', (campaign_id,))
        events = list(cursor.fetchall())
    return {'campaign': campaign, 'deliveries': deliveries, 'events': events,
            'revision_id': None, 'semantics': 'identity_only_no_reconstructed_sent_content'}
