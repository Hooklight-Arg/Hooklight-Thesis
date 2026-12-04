"""LOCAL fictional intake: receive != approve != link != create campaign != send."""
from .admin_audit import system_connect as audited_connect
import hashlib
import json
import os
from contextlib import contextmanager
from typing import Literal
from uuid import UUID, uuid4, uuid5

from fastapi import HTTPException
from pydantic import Field
from .canonical_reads import read_cursor
from .domain_contracts import Contract, document_hash
from .operator_repository import OperatorRepositoryError, _audit
from .runtime_config import is_local_environment, campaign_runtime_enabled


class RequestDecisionInput(Contract):
    action: Literal['approved','rejected','correction_requested']
    expected_version: int = Field(ge=1,strict=True)
    idempotency_key: UUID
    notes: str = Field(default='',max_length=2000)


class RequestResolutionInput(Contract):
    expected_version: int = Field(ge=1,strict=True)
    idempotency_key: UUID
    organization_id: UUID | None = None
    confirmation: Literal['VINCULAR ORGANIZACIÓN','CREAR ORGANIZACIÓN','CREAR ORGANIZACIÓN FICTICIA']


def _admin(principal):
    if principal.role!='platform_admin' or principal.token_kind!='user':
        raise OperatorRepositoryError('La solicitud sin organización requiere un administrador humano.',status_code=403)


@contextmanager
def _command(principal=None, *, serializable=False):
    if not campaign_runtime_enabled():
        raise OperatorRepositoryError('El circuito de solicitudes no está habilitado en este entorno.',status_code=404)
    if principal:_admin(principal)
    try:
        import psycopg
        from psycopg.rows import dict_row
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
            if serializable:c.isolation_level=psycopg.IsolationLevel.SERIALIZABLE
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.command','receive_fictional_request',true),set_config('hooklight.read_scope','global',true)")
            if principal:
                c.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind',%s,true)",(principal.user_id,principal.token_kind))
            yield c
    except (OperatorRepositoryError, HTTPException):raise
    except Exception as exc:
        status={'42501':403,'40001':409,'23505':409,'23514':409,'P0002':404}.get(getattr(exc,'sqlstate',None),503)
        raise OperatorRepositoryError('No se confirmó la operación. Verificá permiso, versión y organización; reintentá la misma operación.',status_code=status) from exc


def invitation_digest(token):
    import re
    if not token or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        raise HTTPException(404, 'Esta invitación no está disponible.')
    return hashlib.sha256(token.encode()).hexdigest()


def load_invitation(token):
    """Datos para precargar el formulario desde una invitación (B2)."""
    digest = invitation_digest(token)
    with _command() as c:
        try:
            data = c.execute('SELECT hooklight_load_company_invitation(%s) AS result', (digest,)).fetchone()['result']
        except Exception as exc:
            if getattr(exc, 'sqlstate', None) == 'P0002':
                raise HTTPException(404, 'Esta invitación venció o ya no está disponible.') from exc
            raise
    return {'company_name': data.get('company_name'), 'contact_email': data.get('contact_email'),
            'partner_name': data.get('partner_name'), 'already_submitted': bool(data.get('request_id'))}


def receive_request(payload,key,consent_token=None,invitation_token=None):
    from .institutional_receipts import finish_receipt, lock_link
    from .pdf_documents import build_authorization_receipt
    # Each real address requires prior LOCAL permission; domain metadata grants none.
    if not all((payload.accepts_no_real_credentials,payload.accepts_educational_use,payload.accepts_aggregate_reporting,payload.accepts_data_minimization)):
        raise OperatorRepositoryError('Las condiciones éticas de la autorización son obligatorias.',status_code=422)
    if consent_token and invitation_token:
        raise OperatorRepositoryError('La solicitud usa un solo enlace.',status_code=422)
    body=payload.model_dump(mode='json')
    terms_version=body.pop('institutional_terms_version',None)
    # Keep hashes of pre-logo submissions stable when the optional field is absent.
    if body.get('organization_logo') is None:body.pop('organization_logo', None)
    if body.get('organization_cuit') is None:body.pop('organization_cuit', None)
    digest=hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    invitation_hash=invitation_digest(invitation_token) if invitation_token else None
    with _command() as c:
        from .local_test_authorizations import authorize_request_addresses
        if is_local_environment():
            authorize_request_addresses(c.cursor(),payload)
        linked = lock_link(c,consent_token,key,payload) if consent_token else None
        if linked:
            body['_partner_consent_org'] = str(linked['organization_id'])
            body['_partner_consent_client'] = str(linked['client_id'])
            digest=hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if invitation_hash:
            try:
                invitation=c.execute('SELECT hooklight_load_company_invitation(%s) AS result',(invitation_hash,)).fetchone()['result']
            except Exception as exc:
                if getattr(exc,'sqlstate',None)=='P0002':
                    raise HTTPException(404,'Esta invitación venció o ya no está disponible.') from exc
                raise
            if invitation.get('request_id') and invitation['request_id']!=str(key):
                raise HTTPException(409,'Esta invitación ya se usó para enviar un formulario.')
            body['_invitation']={'id':invitation['id'],'portfolio_id':invitation.get('portfolio_id')}
            digest=hashlib.sha256(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        # Terms evidence belongs to the original request, including across idempotent retries.
        if terms_version:
            body['institutional_terms_version']=terms_version
        result=c.execute('SELECT hooklight_receive_institutional_request(%s,%s,%s::jsonb) AS result',(key,digest,json.dumps(body))).fetchone()['result']
        if linked and result.get('replayed') and linked['request_id'] != key:
            raise HTTPException(409,'La solicitud ya está registrada con otro enlace.')
        if invitation_hash:
            c.execute('SELECT hooklight_bind_company_invitation(%s,%s)',(invitation_hash,result['id']))
        if not result.get('replayed'):
            c.execute('SELECT hooklight_delete_submitted_draft(%s)',(result['id'],))
        result['receipt'] = finish_receipt(c,result['id'],build_authorization_receipt(payload,result['id'],include_roster=linked is None),linked)
        return result


def list_requests(principal,*,limit=30,offset=0,include_resolved=False,state=None):
    _admin(principal)
    with read_cursor(principal,'global') as cur:
        allowed={'pending','approved','correction_requested','rejected','linked'}
        if state is not None and state not in allowed:raise OperatorRepositoryError('Estado de solicitud inválido.',status_code=422)
        where=(" WHERE state='"+state+"'") if state else "" if include_resolved else " WHERE state IN ('pending','correction_requested')"
        cur.execute('SELECT count(*) AS n FROM institutional_requests'+where);total=cur.fetchone()['n']
        cur.execute("SELECT id::text,payload->>'organization_name' AS name,COALESCE(payload->'_renewal'->>'label',payload->>'campaign_title') AS renewal_label,state,version,organization_id::text,created_at FROM institutional_requests"+where+' ORDER BY created_at DESC,id LIMIT %s OFFSET %s',(limit,offset))
        return {'items':cur.fetchall(),'total':total,'has_more':offset+limit<total,'limit':limit,'offset':offset}


def request_detail(principal,identity):
    _admin(principal)
    from .institutional_receipts import has_receipt
    with read_cursor(principal,'global') as cur:
        cur.execute("SELECT i.id::text,i.payload,i.payload_hash,i.state,i.version,i.organization_id::text,i.created_at,o.name AS organization_name FROM institutional_requests i LEFT JOIN organizations o ON o.id=i.organization_id WHERE i.id=%s",(identity,));row=cur.fetchone()
        if row is None:raise OperatorRepositoryError('Solicitud no disponible.',status_code=404)
        row['receipt_available'] = has_receipt(identity)
        try:
            with _command() as privileged:
                row['reviewed_by_partner']=_partner_reviewer(privileged,identity)
        except Exception:
            row['reviewed_by_partner']=None
        cur.execute('SELECT decision,notes,created_at,actor_user_id::text FROM institutional_request_decisions WHERE request_id=%s ORDER BY created_at,id',(identity,))
        decisions=cur.fetchall()
        cur.execute("SELECT to_regclass('public.administrative_email_notifications') AS available")
        notifications=[]
        if cur.fetchone()['available']:
            cur.execute('''SELECT e.state,e.failure_code,e.created_at,e.completed_at,e.provider_message_id,e.recipient_email,
                EXISTS(SELECT 1 FROM administrative_email_receipts a WHERE a.notification_email_id=e.id AND a.event_type='delivered') AS mailgun_delivered
                FROM administrative_email_notifications e JOIN operator_notifications n ON n.id=e.notification_id
                WHERE n.request_id=%s ORDER BY e.created_at,e.id''',(identity,));notifications=cur.fetchall()
        from .campaign_automation import enabled
        automatic_campaign_id=None
        if enabled() and row.get('organization_id') and not (row['payload'].get('_partner_campaign') or row['payload'].get('_partner_plan')):
            from dataclasses import replace
            from .operator_repository import _organization_cursor
            with _organization_cursor(replace(principal,organization_id=row['organization_id'])) as scoped:
                scoped.execute('SELECT campaign_id FROM campaign_automatic_preparations WHERE authorization_id=%s',(identity,))
                job=scoped.fetchone()
                automatic_campaign_id=job['campaign_id'] if job else None
        return {**row,'decisions':decisions,'finalized':row['state']=='linked','email_notifications':notifications,
            'automatic_campaign_id':automatic_campaign_id,'campaign_automation_enabled':enabled() and not (row['payload'].get('_partner_campaign') or row['payload'].get('_partner_plan'))}


def _partner_reviewer(c,identity):
    """Cartera que revisa esta solicitud (invitación de un partner o renovación de su cliente), si la hay."""
    c.execute('RESET ROLE')
    try:
        row=c.execute('''SELECT o.name FROM hooklight_partner_request_source(%s) s
            JOIN organizations o ON o.id=s.portfolio LIMIT 1''',(identity,)).fetchone()
    finally:
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    return row['name'] if row else None


def review_request(principal,identity,payload):
    with _command(principal,serializable=True) as c:
        partner=_partner_reviewer(c,identity)
        if partner:
            raise OperatorRepositoryError('Esta solicitud la revisa '+partner+' desde su panel. Hooklight la puede consultar y auditar.',status_code=409)
        row=c.execute("SELECT payload ? '_renewal' AS renewal FROM institutional_requests WHERE id=%s",(identity,)).fetchone()
        command='hooklight_review_renewal' if row and row['renewal'] else 'hooklight_review_institutional_request'
        result = c.execute('SELECT '+command+'(%s,%s,%s,%s,%s,%s,%s) AS result',
            (principal.user_id,identity,payload.expected_version,payload.idempotency_key,document_hash('request_review',payload),payload.action,payload.notes)).fetchone()['result']
        if row and row['renewal'] and payload.action=='approved':
            from .campaign_automation import ensure_draft
            from dataclasses import replace
            oid=c.execute('SELECT organization_id::text FROM institutional_requests WHERE id=%s',(identity,)).fetchone()['organization_id']
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(oid,))
            result['organization_id']=oid
            result['automatic_campaign_id']=ensure_draft(c.cursor(),replace(principal,organization_id=oid),identity)
        return result


def admit_payload(c,principal,identity,result,*,new_organization,automatic_draft=True,origin='fictional_form',partner_admission=False):
    """Pasos de datos del alta (logo, CUIT, autorizacion, sistemas, participantes,
    constancia). Los usa el operativo y el alta aprobada por un partner (089)."""
    p=c.execute('SELECT payload FROM institutional_requests WHERE id=%s',(identity,)).fetchone()['payload'];oid=result['organization_id']
    logo_applied = False
    if p.get('organization_logo'):
        if partner_admission:
            # Alta aprobada por el partner (089): el permiso ya se valido en SQL.
            logo_applied = c.execute('UPDATE organizations SET logo_data_url=%s WHERE id=%s AND logo_data_url IS NULL', (p['organization_logo'], oid)).rowcount == 1
        else:
            logo_applied = c.execute('SELECT hooklight_attach_request_logo(%s) AS applied', (identity,)).fetchone()['applied']
    # Chosen tenant is now a real, explicitly admitted organization.
    c.execute("SELECT set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_id',%s,true)",(oid,))
    # Preserve the initializer's unclassified status; LOCAL is no evidence
    # that an institution should be hidden from the organization directory.
    if p.get('organization_cuit'):
        changed = c.execute('UPDATE organizations SET cuit=%s WHERE id=%s AND (cuit IS NULL OR cuit=%s)',
                            (p['organization_cuit'],oid,p['organization_cuit']))
        if not changed.rowcount:
            raise OperatorRepositoryError('El CUIT de la solicitud difiere del CUIT de la organización.',status_code=409)
    parts=p['contact_name'].split(maxsplit=1)
    c.execute('''INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
      authority_role,authority_email,authorization_confirmed,authorized_scope,allowed_start_date,allowed_end_date,
      authorized_brand_names,notes,accepts_no_real_credentials,accepts_educational_use,accepts_aggregate_reporting,
      accepts_data_minimization,anonymized_reporting,individual_detail_allowed,individual_detail_requires_reason)
      VALUES(%s,%s,%s,%s,%s,%s,true,'simulacion_controlada_de_phishing',hooklight_campaign_window_start(%s::date),
      hooklight_campaign_window_end(%s::date),%s,%s,%s,%s,%s,%s,true,false,true)''',
      (identity,oid,parts[0],parts[1] if len(parts)>1 else '',p['contact_role'],p['contact_email'],p['allowed_start_date'],p['allowed_end_date'],
       ', '.join(s['name'] for s in p['systems']),p['campaign_goal'],p['accepts_no_real_credentials'],p['accepts_educational_use'],p['accepts_aggregate_reporting'],p['accepts_data_minimization']))
    c.execute("INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,processed_at,operator_review_status,operator_reviewed_by,operator_reviewed_at) VALUES(%s,%s,%s,%s,%s,%s::jsonb,'completed',NOW(),'approved',%s,NOW())",(identity,oid,p['contact_name'],p['contact_role'],p['contact_email'],json.dumps(p),principal.user_id))
    if p.get('_partner_consent_client'):
        from .institutional_receipts import link_authorization
        link_authorization(c,identity,oid,p)
    from .local_intake_repository import match_catalog_id
    from .brand_matching import normalize_brand_name
    system_ids=[]
    for index,s in enumerate(p['systems']):
        sid=uuid5(UUID(str(identity)),'system:'+str(index));normalized=normalize_brand_name(s['name'])
        existing_system=c.execute('''SELECT id,sector,system_visibility,declared_usage,effective_context,approval_status FROM company_systems
          WHERE organization_id=%s AND normalized_submitted_name=%s FOR UPDATE''',(oid,normalized)).fetchone()
        if existing_system:
            if (existing_system['sector'],existing_system['system_visibility'],existing_system['declared_usage'],existing_system['effective_context'],existing_system['approval_status'])!=(s['sector'],s['visibility'],s['declared_usage'],s['declared_usage'],'approved'):
                raise OperatorRepositoryError('El sistema existente tiene un contexto o revisión diferente. No se sobrescribe: revisá el conflicto antes de vincular.',status_code=409)
            system_ids.append(str(existing_system['id']));continue
        # Existing matcher uses tuple cursors; preserve its semantics here.
        brand=c.execute('''SELECT CASE WHEN count(*)=1 THEN min(id::text)::uuid END AS id FROM
          (SELECT id FROM brand_catalog WHERE normalized_name=%s UNION SELECT brand_id FROM brand_aliases WHERE normalized_alias=%s) b''',(normalized,normalized)).fetchone()['id']
        c.execute("INSERT INTO company_systems(id,organization_id,brand_id,submitted_name,normalized_submitted_name,sector,system_visibility,declared_usage,local_context,effective_context,approval_status,approved_by,approved_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'approved',%s,NOW())",(sid,oid,brand,s['name'],normalized,s['sector'],s['visibility'],s['declared_usage'],s['declared_usage'],s['declared_usage'],principal.email))
        c.execute("INSERT INTO approval_actions(id,company_system_id,action,actor_email,notes) VALUES(%s,%s,'approved',%s,'Sistema declarado revisado junto a la solicitud ficticia.')",(uuid4(),sid,principal.email))
        system_ids.append(str(sid))
    detail_schema=bool(c.execute("SELECT to_regclass('public.campaign_operator_controls') AS available").fetchone()['available'])
    canonical_scope=' AND campaign_scope_id IS NULL' if detail_schema else ''
    for kind,entries in [('individual',p['participants']),('shared_mailbox',p['shared_mailboxes'])]:
        for index,r in enumerate(entries):
            individual=kind=='individual';age=r.get('age');age_range=str(age) if individual else None
            name=(r['first_name']+' '+r['last_name']) if individual else r['label']
            site=c.execute('SELECT hooklight_recipient_site(%s,%s::jsonb) AS id',(oid,json.dumps(r))).fetchone()['id']
            existing=c.execute(f'''SELECT id,name,first_name,last_name,area,role,age_range,site_id,recipient_type,
              shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users,consent FROM participants
              WHERE organization_id=%s AND lower(email)=lower(%s){canonical_scope} FOR UPDATE''',(oid,r['email'])).fetchone()
            fields={'name':name,'first_name':r.get('first_name') if individual else r['label'],'last_name':r.get('last_name'),
              'area':r['area'],'role':r.get('role','Casilla compartida'),'age_range':age_range,'site_id':site,
              'recipient_type':kind,'shared_mailbox_label':r.get('label'),
              'shared_mailbox_usage_scope':r.get('usage_scope'),'shared_mailbox_estimated_users':r.get('estimated_users')}
            if existing:
                if not existing['consent'] or any(existing[k]!=v for k,v in fields.items()):
                    raise OperatorRepositoryError('Una dirección existente tiene datos o consentimiento diferentes. No se sobrescribe su historial; corregí la solicitud antes de vincular.',status_code=409)
                participant_id=existing['id']
            else:
                participant_id=uuid5(UUID(str(identity)),kind+':'+str(index))
                c.execute('''INSERT INTO participants(id,organization_id,intake_submission_id,name,email,consent,first_name,last_name,
              area,role,age_range,site_id,recipient_type,shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users)
              VALUES(%s,%s,%s,%s,%s,true,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                  (participant_id,oid,identity,name,r['email'].lower(),fields['first_name'],fields['last_name'],fields['area'],fields['role'],age_range,
                   fields['site_id'],kind,fields['shared_mailbox_label'],fields['shared_mailbox_usage_scope'],fields['shared_mailbox_estimated_users']))
            c.execute('INSERT INTO institutional_recipient_authorizations(organization_id,authorization_id,participant_id,source_document) VALUES(%s,%s,%s,%s::jsonb)',(oid,identity,participant_id,json.dumps(r)))
    from dataclasses import replace
    scoped=replace(principal,organization_id=oid)
    _audit(c.cursor(),scoped,'institutional_request_linked','intake_submission',str(identity),{'origin':origin,'new_organization':new_organization,'system_ids':system_ids,'logo_applied':logo_applied})
    if automatic_draft:
        from .campaign_automation import ensure_draft
        result['automatic_campaign_id']=ensure_draft(c.cursor(),scoped,identity)
    return result


def resolve_request(principal,identity,payload):
    expected={'VINCULAR ORGANIZACIÓN'} if payload.organization_id else {'CREAR ORGANIZACIÓN','CREAR ORGANIZACIÓN FICTICIA'}
    if payload.confirmation not in expected:raise OperatorRepositoryError('La confirmación no corresponde al destino elegido.',status_code=422)
    with _command(principal) as c:
        source = c.execute("SELECT (payload ? '_partner_campaign' OR payload ? '_partner_plan') AS partner,payload->>'_partner_consent_org' AS partner_org,payload->'_invitation'->>'portfolio_id' AS invited_by FROM institutional_requests WHERE id=%s", (identity,)).fetchone()
        if source and source['invited_by']:
            raise OperatorRepositoryError('Esta solicitud llegó por la invitación de un partner: la revisa y la aprueba ese partner desde su panel.', status_code=409)
        if source and source['partner']:
            raise OperatorRepositoryError('La solicitud Partner ya tiene un cliente asignado.', status_code=409)
        if source and source['partner_org'] and source['partner_org'] != str(payload.organization_id):
            raise OperatorRepositoryError('Vinculá esta autorización a la organización indicada por Partner.',status_code=409)
        result=c.execute('SELECT hooklight_resolve_institutional_request(%s,%s,%s,%s,%s,%s) AS result',
            (principal.user_id,identity,payload.expected_version,payload.idempotency_key,document_hash('request_resolve',payload),payload.organization_id)).fetchone()['result']
        if result['replayed']:return result
        return admit_payload(c,principal,identity,result,new_organization=payload.organization_id is None)
