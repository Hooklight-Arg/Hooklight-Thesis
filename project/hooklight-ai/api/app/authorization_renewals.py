"""Private, versioned institutional renewals. Submission never authorizes sending."""
import hashlib
import json
import secrets
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from pydantic import Field, model_validator

from .auth import require_operator_read_access
from .institutional_requests import _admin, _command
from .institutional_terms import TERMS_COOKIE, acknowledged_version
from .models import IntakeSubmissionRequest, IntakeParticipantInput, IntakeSharedMailboxInput, IntakeSystemInput
from .operator_repository import OperatorRepositoryError
from .rate_limit import limit_intake_submission
from .organization_sites import IntakeSiteInput


class RenewalSiteInput(IntakeSiteInput):
    # Existing migrated sites may have unknown geography. SQL permits this only
    # for a persisted legacy-incomplete site in the same organization.
    country: str | None = Field(default=None,max_length=80)
    province: str | None = Field(default=None,max_length=120)
    department: str | None = Field(default=None,max_length=120)
    locality: str | None = Field(default=None,max_length=120)


class RenewalParticipant(IntakeParticipantInput):
    participant_id: UUID | None = None


class RenewalMailbox(IntakeSharedMailboxInput):
    participant_id: UUID | None = None


class RenewalSystem(IntakeSystemInput):
    system_id: UUID | None = None


SECTIONS = {
    'organization': ('organization_name', 'organization_sector', 'organization_country', 'organization_province', 'organization_department', 'organization_locality', 'organization_logo', 'sites'),
    'addresses': ('email_setup_type', 'organization_domains'),
    'authority': ('contact_name', 'contact_role', 'contact_email', 'contact_phone'),
    'systems': ('systems',),
    'recipient_data': ('recipient_mode', 'participants', 'shared_mailboxes'),
    'purpose': ('campaign_goal','campaign_difficulty'),
}
LABELS = {'organization': 'Organización', 'addresses': 'Direcciones y dominios', 'authority': 'Responsable autorizado',
          'systems': 'Marcas y sistemas', 'recipient_data': 'Datos de destinatarios', 'recipient_count': 'Cantidad de destinatarios', 'purpose': 'Finalidad'}


class RenewalDraft(IntakeSubmissionRequest):
    sites: list[RenewalSiteInput] = Field(default_factory=list,max_length=100)
    organization_country: str | None = None
    organization_province: str | None = None
    organization_department: str | None = None
    submission_key: UUID
    participants: list[RenewalParticipant] = Field(default_factory=list, max_length=1000)
    shared_mailboxes: list[RenewalMailbox] = Field(default_factory=list, max_length=100)
    systems: list[RenewalSystem] = Field(min_length=1, max_length=50)
    confirmations: dict[str, str]

    @model_validator(mode='after')
    def explicit_renewal_decisions(self):
        if set(self.confirmations) != {*SECTIONS, 'recipient_count'} or any(v not in {'same', 'update'} for v in self.confirmations.values()):
            raise ValueError('Respondé todas las confirmaciones de la renovación.')
        if not all((self.accepts_no_real_credentials, self.accepts_educational_use, self.accepts_aggregate_reporting, self.accepts_data_minimization)):
            raise ValueError('Aceptá las condiciones de esta nueva autorización.')
        expected_mode = 'mixed' if self.participants and self.shared_mailboxes else 'individual' if self.participants else 'shared'
        if self.recipient_mode != expected_mode:
            raise ValueError('La forma de uso debe coincidir con las cuentas personales y compartidas incluidas.')
        return self


class RenewalInput(RenewalDraft):
    instrument_reviewed: bool
    final_signature_confirmation: bool

    @model_validator(mode='after')
    def sign_again(self):
        if not self.instrument_reviewed or not self.final_signature_confirmation:
            raise ValueError('Revisá el instrumento y firmá nuevamente esta renovación.')
        return self


def document_from_source(source):
    """Live organization data + previous signed intent; never invent missing people."""
    o, a = source['organization'], source['authorization']
    p = dict(source.get('payload') or {})
    p.setdefault('campaign_difficulty','media')
    if source.get('sites'):
        p['sites'] = [{key:s.get(key) for key in ('id','name','country','province','department','locality')} for s in source['sites']]
        p['organization_locality'] = p['sites'][0].get('locality')
    p.update(organization_name=o['name'], organization_sector=o['industry'], organization_country=o.get('country') or p.get('organization_country'),
             organization_province=o.get('province') or p.get('organization_province'), organization_department=o.get('department') or p.get('organization_department'),
             organization_cuit=o.get('cuit') or p.get('organization_cuit'), organization_logo=o.get('logo_data_url'), contact_name=' '.join(filter(None, [a['authority_first_name'], a['authority_last_name']])),
             contact_role=a['authority_role'], contact_email=a['authority_email'], campaign_goal=a.get('notes'))
    if o.get('organization_domains') is not None:
        p['organization_domains'] = o['organization_domains']
    else:
        p.setdefault('organization_domains', [o['corporate_domain']] if o.get('corporate_domain') else [])
    if o.get('email_setup_type'):
        p['email_setup_type'] = o['email_setup_type']
    else:
        p.setdefault('email_setup_type', 'corporate_domain' if p['organization_domains'] else 'external_service')
    people, shared = [], []
    for r in source['participants']:
        common = dict(participant_id=r['id'], email=r['email'], area=r.get('area'), site_id=r.get('site_id'))
        if not source.get('sites'):
            common['location'] = r.get('department')
        if r['recipient_type'] == 'shared_mailbox':
            shared.append(dict(common, label=r['shared_mailbox_label'] or r['name'], usage_scope=r['shared_mailbox_usage_scope'], estimated_users=r['shared_mailbox_estimated_users']))
        else:
            from .demographics import historical_age_band
            people.append(dict(common, first_name=r.get('first_name'), last_name=r.get('last_name'), role=r.get('role'), age=historical_age_band(r.get('age_range'))))
    p.update(participants=people, shared_mailboxes=shared, recipient_mode='mixed' if people and shared else 'individual' if people else 'shared', participant_source='manual',
             systems=[dict(system_id=s['id'], name=s['submitted_name'], sector=s.get('sector') or p['organization_sector'], declared_usage=s.get('declared_usage') or 'Herramienta declarada como utilizada habitualmente por la organización.', visibility=s['system_visibility']) for s in source['systems']])
    # Previous period is shown as evidence only. Browser always starts new dates empty.
    for field in ('allowed_start_date', 'allowed_end_date'):
        value = a[field]
        p[field] = datetime.fromisoformat(value).astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).date().isoformat() if value and 'T' in value else value
    return p


def section_changes(before, after):
    changes = []
    def add(section, label, old, new):
        if old != new:
            changes.append(dict(section=section, label=label, before=old, after=new, scope=section in {'addresses', 'systems', 'recipient_data', 'recipient_count'} or label in {'sites','site_id'}))
    for section in ('organization', 'addresses', 'authority', 'purpose'):
        for field in SECTIONS[section]:
            add(section, field, before.get(field, [] if field=='sites' else None), after.get(field, [] if field=='sites' else None))
    add('recipient_count', 'recipient_mode', before.get('recipient_mode'), after.get('recipient_mode'))
    for field, identity, section in [('systems', 'system_id', 'systems'), ('participants', 'participant_id', 'recipient_data'), ('shared_mailboxes', 'participant_id', 'recipient_data')]:
        old = {str(x[identity]): x for x in before[field]}
        new = {str(x[identity]): x for x in after[field] if x.get(identity)}
        if len(new) != sum(bool(x.get(identity)) for x in after[field]) or set(new) - set(old):
            raise OperatorRepositoryError('Un elemento no pertenece a esta organización o está repetido.', status_code=422)
        for key, row in old.items():
            if key not in new:
                add('systems' if field == 'systems' else 'recipient_count', 'Dar de baja', row, None)
            else:
                if field == 'systems' and row['name'] != new[key]['name']:
                    raise OperatorRepositoryError('Para cambiar una marca, dala de baja y agregá la nueva.', status_code=422)
                for name in row.keys() | new[key].keys():
                    if name != identity:
                        add(section, name, row.get(name), new[key].get(name))
        for row in after[field]:
            if not row.get(identity):
                add('systems' if field == 'systems' else 'recipient_count', 'Agregar', None, row)
    return changes


def validate_confirmations(before, after, confirmations):
    changes = section_changes(before, after)
    for section, choice in confirmations.items():
        if choice == 'same' and any(c['section'] == section for c in changes):
            raise OperatorRepositoryError('La sección ' + LABELS[section] + ' tiene cambios: elegí actualizar.', status_code=422)
    return changes


def capability(value):
    if not value or not value.startswith('Renewal ') or len(value) > 100:
        raise OperatorRepositoryError('Enlace de renovación no disponible.', status_code=404)
    return hashlib.sha256(value[8:].encode()).hexdigest()


def renewal_availability(campaigns):
    current = [campaign for campaign in campaigns if campaign['status'] != 'archived']
    if any(campaign['status'] == 'running' or campaign['is_active'] for campaign in current):
        return 'running'
    if any(campaign['status'] == 'completed' for campaign in current):
        return 'eligible'
    return 'awaiting_first_completion'


def require_renewal_available(connection, oid):
    connection.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(oid),))
    visible = connection.execute(
        'SELECT hooklight_client_visible(%s,false) AS visible', (oid,),
    ).fetchone()['visible']
    if not visible:
        raise OperatorRepositoryError('Organización no disponible.', status_code=404)
    campaigns = connection.execute(
        'SELECT status,is_active FROM campaigns WHERE organization_id=%s',
        (oid,),
    ).fetchall()
    availability = renewal_availability(campaigns)
    if availability == 'running':
        raise OperatorRepositoryError('La empresa tiene una simulación en curso.', status_code=409)
    if availability == 'awaiting_first_completion':
        raise OperatorRepositoryError('Disponible cuando termine la primera simulación.', status_code=409)


def issue_link(principal, oid):
    _admin(principal)
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _command(principal, serializable=True) as c:
        require_renewal_available(c, oid)
        data = c.execute('SELECT hooklight_issue_renewal_link(%s,%s,%s) AS result', (principal.user_id, oid, digest)).fetchone()['result']
        organization = c.execute('SELECT name FROM organizations WHERE id=%s', (oid,)).fetchone() or {}
        intake = c.execute('SELECT contact_name, contact_email FROM intake_submissions WHERE organization_id=%s ORDER BY created_at DESC, id DESC LIMIT 1', (oid,)).fetchone() or {}
    url = '/intake/intake.html#renewal=' + token
    from .partner_portfolio import _send_simulation_email
    emailed, sent_to = _send_simulation_email({'contact_email': intake.get('contact_email'),
                                               'contact_name': intake.get('contact_name'),
                                               'legal_name': organization.get('name')}, url, data['expires_at'])
    with _command(principal) as c:
        c.execute('SELECT hooklight_mark_renewal_link_sent(%s,%s)', (digest, emailed))
    return {'url': url, 'expires_at': data['expires_at'], 'emailed': emailed, 'sent_to': sent_to}


def load_link(header):
    digest = capability(header)
    with _command() as c:
        source = c.execute('SELECT hooklight_load_renewal_link(%s) AS result', (digest,)).fetchone()['result']
    return {'baseline': document_from_source(source), 'previous_authorization_id': source['authorization']['id'], 'already_submitted': bool(source.get('request_id'))}


def submit_renewal(header, payload):
    digest = capability(header)
    with _command(serializable=True) as c:
        # Used links remain readable only to replay the exact committed request.
        source = c.execute('SELECT hooklight_load_renewal_link(%s) AS result', (digest,)).fetchone()['result']
        before = document_from_source(source)
        body = payload.model_dump(mode='json')
        terms_version = body.pop('institutional_terms_version', None)
        legacy_sites={str(s['id']) for s in source.get('sites',[]) if s.get('legacy_incomplete')}
        for site in body.get('sites',[]):
            if any(not site.get(key) for key in ('country','province','department','locality')) and str(site['id']) not in legacy_sites:
                raise OperatorRepositoryError('Las sedes nuevas requieren país, provincia, departamento y localidad.',status_code=422)
        changes = validate_confirmations(before, body, payload.confirmations)
        from .local_test_authorizations import authorize_request_addresses
        authorize_request_addresses(c.cursor(), payload)
        body['_renewal'] = {'previous_authorization_id': source['authorization']['id'], 'changes': changes,
                            'label': 'Renovación sin cambios' if not changes else 'Renovación con cambios',
                            'scope_changed': any(x['scope'] for x in changes), 'period': period_diff(before, body)}
        from .brand_matching import normalize_brand_name
        for system in body['systems']:
            system['normalized_name'] = normalize_brand_name(system['name'])
        encoded = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        if terms_version:
            body['institutional_terms_version'] = terms_version
        result = c.execute('SELECT hooklight_receive_renewal(%s,%s,%s,%s::jsonb) AS result',
                           (digest, payload.submission_key, hashlib.sha256(encoded.encode()).hexdigest(), json.dumps(body))).fetchone()['result']
        from .institutional_receipts import finish_receipt
        from .pdf_documents import build_authorization_receipt
        archived = finish_receipt(c,result['id'],build_authorization_receipt(payload,result['id']))
    import base64
    return dict(accepted=True, submission_id=result['id'], message='Renovación recibida para revisión del operador.', renewal=body['_renewal'],
                receipt_pdf_base64=base64.b64encode(archived).decode('ascii'))


router = APIRouter()


def result(call):
    try:
        return call()
    except OperatorRepositoryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


def period_diff(before, after):
    return {side: {field: document[field] for field in ('allowed_start_date', 'allowed_end_date')} for side, document in [('before', before), ('after', after)]}


@router.post('/v1/operator/organizations/{oid}/renewal-link')
def create_link(oid: UUID, principal=Depends(require_operator_read_access)):
    return result(lambda: issue_link(principal, oid))


@router.get('/intake/renewal', dependencies=[Depends(limit_intake_submission)])
def prefill(response: Response, authorization: str | None = Header(default=None)):
    response.headers['Cache-Control'] = 'no-store'
    return result(lambda: load_link(authorization))


@router.post('/intake/renewal', dependencies=[Depends(limit_intake_submission)])
def submit(payload: RenewalInput, authorization: str | None = Header(default=None),
           terms_version: str | None = Cookie(default=None, alias=TERMS_COOKIE)):
    payload.institutional_terms_version = acknowledged_version(terms_version)
    return result(lambda: submit_renewal(authorization, payload))


@router.post('/intake/renewal/preview', dependencies=[Depends(limit_intake_submission)])
def preview(payload: RenewalDraft, authorization: str | None = Header(default=None)):
    def load():
        baseline = load_link(authorization)['baseline']
        body = payload.model_dump(mode='json')
        return {'changes': validate_confirmations(baseline, body, payload.confirmations), 'document': body, 'period': period_diff(baseline, body)}
    return result(load)
