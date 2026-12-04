"""B2: invitaciones con enlace y solicitudes que revisa el partner.

Todo dentro del circuito LOCAL de solicitudes (institutional_requests). El
partner solo ve y decide sobre las solicitudes de su cartera (invitaciones
propias y renovaciones de sus clientes); la autorizacion la valida PostgreSQL
(089). Hooklight se entera de cada aprobacion por la campanita y la Actividad.
"""
import hashlib
import os
from contextlib import contextmanager
from dataclasses import replace
from uuid import UUID, uuid5

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from . import company_invitation_drafts as invitations
from .auth import AuthPrincipal, require_partner_manage_access, require_partner_read_access, require_platform_admin_access
from .domain_contracts import document_hash
from .institutional_requests import RequestDecisionInput, admit_payload, load_invitation
from .operator_repository import OperatorRepositoryError
from .partner_repository import PartnerRepositoryError
from .rate_limit import limit_intake_submission

router = APIRouter()


def _writer(principal: AuthPrincipal = Depends(require_partner_manage_access)):
    if principal.role == 'platform_admin' or principal.token_kind != 'user':
        raise HTTPException(403, 'Esta cartera se abrió en modo de solo lectura.')
    return principal


def _result(call):
    try:
        return call()
    except (PartnerRepositoryError, OperatorRepositoryError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


ERRORS = {
    '42501': (403, 'Esta solicitud no pertenece a tu cartera o tu rol no puede decidirla.'),
    '40001': (409, 'La solicitud cambió desde que la abriste. Actualizá y volvé a intentar.'),
    '23505': (409, 'Ya existe una organización con ese nombre. Escribile a Hooklight para vincularla.'),
    '23514': (409, 'Revisá las fechas y los datos de la solicitud.'),
    'P0002': (404, 'Solicitud no disponible.'),
}


@contextmanager
def _partner_command(principal):
    """Conexion con el contexto RLS de la cartera, dentro del circuito LOCAL."""
    from .runtime_config import is_local_environment
    if not is_local_environment():
        raise PartnerRepositoryError('Las solicitudes del panel están disponibles en LOCAL.', 404)
    import psycopg
    from psycopg.rows import dict_row
    from .admin_audit import system_connect as audited_connect
    try:
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("""SELECT set_config('hooklight.organization_id', %s, true),
                                set_config('hooklight.actor_user_id', %s, true),
                                set_config('hooklight.token_kind', %s, true),
                                set_config('hooklight.command', 'receive_fictional_request', true)""",
                      (principal.organization_id, principal.user_id, principal.token_kind))
            yield c
    except (PartnerRepositoryError, OperatorRepositoryError, HTTPException):
        raise
    except psycopg.Error as exc:
        status, message = ERRORS.get(getattr(exc, 'sqlstate', None), (503, 'No se confirmó la operación. Reintentá.'))
        raise PartnerRepositoryError(message, status) from exc


def _portfolio(principal, portfolio_id=None):
    from .partner_portfolio import resolve_portfolio
    return resolve_portfolio(principal, portfolio_id)


# ---- Formulario publico: precarga desde la invitacion ----------------------

@router.get('/intake/invitation', dependencies=[Depends(limit_intake_submission)])
def invitation_prefill(response: Response, authorization: str | None = Header(default=None)):
    response.headers['Cache-Control'] = 'no-store'
    if not authorization or not authorization.startswith('Invitation ') or len(authorization) > 100:
        raise HTTPException(404, 'Esta invitación no está disponible.')
    return _result(lambda: load_invitation(authorization[11:]))


# ---- Invitaciones: reenviar y anular (los dos paneles) ---------------------

@router.post('/v1/partner/company-invitations/{invitation_id}/resend')
def partner_resend(invitation_id: UUID, principal=Depends(_writer)):
    return _result(lambda: invitations.resend(principal, invitation_id))


@router.post('/v1/partner/company-invitations/{invitation_id}/revoke')
def partner_revoke(invitation_id: UUID, principal=Depends(_writer)):
    return _result(lambda: invitations.revoke(principal, invitation_id))


@router.post('/v1/operator/company-invitations/{invitation_id}/resend')
def operator_resend(invitation_id: UUID, principal=Depends(require_platform_admin_access)):
    return _result(lambda: invitations.resend(principal, invitation_id))


@router.post('/v1/operator/company-invitations/{invitation_id}/revoke')
def operator_revoke(invitation_id: UUID, principal=Depends(require_platform_admin_access)):
    return _result(lambda: invitations.revoke(principal, invitation_id))


# ---- Solicitudes de la cartera ---------------------------------------------

def list_requests(principal, portfolio_id=None):
    principal = _portfolio(principal, portfolio_id)
    with _partner_command(principal) as c:
        rows = c.execute('SELECT * FROM hooklight_partner_intake_requests()').fetchall()
    return {'items': rows}


def request_detail(principal, rid, portfolio_id=None):
    principal = _portfolio(principal, portfolio_id)
    with _partner_command(principal) as c:
        data = c.execute('SELECT hooklight_partner_intake_request(%s) AS result', (str(rid),)).fetchone()['result']
        c.execute('RESET ROLE')
        data['receipt_available'] = bool(c.execute(
            'SELECT 1 FROM institutional_receipt_files WHERE request_id=%s', (str(rid),)).fetchone())
    data['simulation'] = _simulation_state(rid) if data.get('state') == 'linked' else None
    return data


def request_receipt(principal, rid, portfolio_id=None):
    from .institutional_receipts import document_response
    principal = _portfolio(principal, portfolio_id)
    with _partner_command(principal) as c:
        c.execute('SELECT hooklight_partner_intake_request(%s)', (str(rid),))
        c.execute('RESET ROLE')
        row = c.execute('SELECT document FROM institutional_receipt_files WHERE request_id=%s', (str(rid),)).fetchone()
    if not row:
        raise PartnerRepositoryError('Esta solicitud no tiene constancia archivada.', 404)
    return document_response(row['document'], rid)


def review_request(principal, rid, payload, portfolio_id=None):
    principal = _portfolio(principal, portfolio_id)
    result = _review(principal, rid, payload)
    if payload.action == 'approved' and result.get('state') == 'linked' and result.get('organization_id') \
            and not result.get('replayed') and result.get('kind') == 'renewal':
        # Renovación: la empresa ya estaba aprobada, así que aprobar el formulario es aprobar la simulación.
        from .partner_campaigns import prepare_after_partner_approval
        result['preparation'] = prepare_after_partner_approval(principal, str(result['organization_id']), str(rid))
    return result


def approve_simulation(principal, rid, portfolio_id=None):
    """Paso 2 de una empresa nueva (igual que el operativo): con la empresa y sus datos ya aprobados,
    el partner aprueba la simulación y la plataforma arma la campaña, los correos y el calendario."""
    from .partner_campaigns import prepare_after_partner_approval
    principal = _portfolio(principal, portfolio_id)
    data = request_detail(principal, rid)
    if data.get('state') != 'linked' or not data.get('organization_id'):
        raise PartnerRepositoryError('Primero aprobá la empresa y sus datos.', 409)
    if (data.get('simulation') or {}).get('state') == 'ready':
        return {**data['simulation'], 'replayed': True}
    return prepare_after_partner_approval(principal, str(data['organization_id']), str(rid))


def _simulation_state(rid):
    from .partner_campaigns import _connect
    with _connect() as c:
        row = c.execute('SELECT campaign_id, state FROM campaign_automatic_preparations WHERE authorization_id = %s',
                        (str(rid),)).fetchone()
    return {'campaign_id': row['campaign_id'], 'state': row['state']} if row else None


def _review(principal, rid, payload):
    digest = document_hash('request_review', payload)
    with _partner_command(principal) as c:
        result = c.execute('SELECT hooklight_partner_review_request(%s,%s,%s,%s,%s,%s,%s) AS result',
                           (principal.user_id, str(rid), payload.expected_version, str(payload.idempotency_key),
                            digest, payload.action, payload.notes)).fetchone()['result']
        if payload.action != 'approved' or result.get('kind') != 'company':
            return result
        # Empresa nueva: el mismo pedido crea la organizacion y la suma a la cartera.
        resolution = uuid5(payload.idempotency_key, 'partner-admission')
        resolution_hash = hashlib.sha256(f'{rid}:{resolution}:partner-admission'.encode()).hexdigest()
        admitted = c.execute('SELECT hooklight_partner_admit_company(%s,%s,%s,%s,%s) AS result',
                             (principal.user_id, str(rid), result['version'], str(resolution),
                              resolution_hash)).fetchone()['result']
        if admitted.get('replayed'):
            return {**result, 'state': 'linked', **admitted}
        # Pasos de datos del alta (sistemas, participantes, autorizacion), con el
        # permiso ya validado por hooklight_partner_admit_company.
        c.execute('RESET ROLE')
        admit_payload(c, principal, rid, admitted, new_organization=True, automatic_draft=False,
                      origin='partner_invitation', partner_admission=True)
        return {**result, 'state': 'linked', **admitted}


@router.post('/v1/partner/requests/{rid}/simulation')
def partner_approve_simulation(rid: UUID, portfolio_id: UUID | None = None, principal=Depends(_writer)):
    return _result(lambda: approve_simulation(principal, rid, portfolio_id))


@router.get('/v1/partner/requests')
def partner_requests(portfolio_id: UUID | None = None, principal=Depends(_writer)):
    return _result(lambda: list_requests(principal, portfolio_id))


@router.get('/v1/partner/requests/{rid}')
def partner_request(rid: UUID, portfolio_id: UUID | None = None, principal=Depends(_writer)):
    return _result(lambda: request_detail(principal, rid, portfolio_id))


@router.get('/v1/partner/requests/{rid}/receipt')
def partner_request_receipt(rid: UUID, portfolio_id: UUID | None = None, principal=Depends(_writer)):
    return _result(lambda: request_receipt(principal, rid, portfolio_id))


@router.post('/v1/partner/requests/{rid}/review')
def partner_request_review(rid: UUID, payload: RequestDecisionInput, portfolio_id: UUID | None = None,
                           principal=Depends(_writer)):
    return _result(lambda: review_request(principal, rid, payload, portfolio_id))


# ---- Estado del ultimo formulario de nueva simulacion (C2) -----------------

def renewal_status_partner(principal, client_id, portfolio_id=None):
    from .partner_repository import _partner_cursor
    principal = _portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT operational_organization_id FROM partner_clients WHERE id=%s', (str(client_id),))
        row = cur.fetchone()
        if not row or not row['operational_organization_id']:
            raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404)
        cur.execute('SELECT hooklight_renewal_link_status(%s) AS result', (row['operational_organization_id'],))
        return {'link': cur.fetchone()['result']}


def renewal_status_operator(principal, oid):
    from .partner_repository import _partner_cursor
    with _partner_cursor(replace(principal, organization_id=str(oid))) as cur:
        cur.execute('SELECT hooklight_renewal_link_status(%s) AS result', (str(oid),))
        return {'link': cur.fetchone()['result']}


@router.get('/v1/partner/organizations/{client_id}/renewal-status')
def partner_renewal_status(client_id: UUID, portfolio_id: UUID | None = None,
                           principal=Depends(require_partner_read_access)):
    return _result(lambda: renewal_status_partner(principal, client_id, portfolio_id))


@router.get('/v1/operator/organizations/{oid}/renewal-status')
def operator_renewal_status(oid: UUID, principal=Depends(require_platform_admin_access)):
    return _result(lambda: renewal_status_operator(principal, oid))


# ---- Archivos de la interfaz de B2 (invitaciones y revisión en Partner) -----

from pathlib import Path as _Path
from fastapi.responses import FileResponse as _FileResponse

_STATIC = _Path(__file__).resolve().parent / 'static'


@router.get('/operator/company-invitations.css', include_in_schema=False)
def company_invitations_styles():
    return _FileResponse(_STATIC / 'company-invitations.css', media_type='text/css')


@router.get('/operator/partner-intake.js', include_in_schema=False)
def partner_intake_script():
    return _FileResponse(_STATIC / 'partner-intake.js', media_type='text/javascript')


@router.get('/operator/partner-campaign-actions.js', include_in_schema=False)
def partner_campaign_actions_script():
    return _FileResponse(_STATIC / 'partner-campaign-actions.js', media_type='text/javascript')
