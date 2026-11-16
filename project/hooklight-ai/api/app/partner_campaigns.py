"""Campañas de Partner (decisión de Martina del 16/11, migración 090).

La campaña la genera la plataforma a partir del formulario aprobado. En las empresas de su cartera:
- el admin del partner aprueba correos, arma la tanda, confirma el calendario y lanza;
- el gestor del partner arma la tanda y confirma o mueve el calendario, pero no aprueba ni lanza.
Cada endpoint verifica la cartera y llama a la misma función del panel operativo con una sesión acotada
a esa empresa (rol equivalente + partner_delegation). La base vuelve a confirmar la regla (090) en cada
escritura. Al lanzar, Hooklight recibe correo, aviso en el operativo y registro de Actividad.
"""
import json
import os
from dataclasses import replace
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from .auth import AuthPrincipal, require_partner_read_access
from .operator_repository import OperatorRepositoryError
from .partner_repository import PartnerRepositoryError

router = APIRouter()

# Rol del operativo que representa cada acción y quién del partner la puede hacer.
MANAGE = ('campaign_manager', {'partner_admin', 'partner_manager'})
APPROVE = ('approver', {'partner_admin'})
HOOKLIGHT_SUPPORT = 'soporte@hooklight.org'


def _connect():
    from .admin_audit import connect
    from psycopg.rows import dict_row
    return connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row)


def delegated_membership(principal):
    """Membresía vigente de una sesión delegada: la decide la regla de la 090, no el token."""
    from .auth_repository import Membership
    if not principal.partner_delegation or principal.role not in {'campaign_manager', 'approver'}:
        return None
    with _connect() as c:
        allowed = c.execute('SELECT hooklight_partner_campaign_authority(%s, %s, ARRAY[%s]) AS ok',
                            (principal.user_id, principal.organization_id, principal.role)).fetchone()['ok']
    if not allowed:
        return None
    return Membership(user_id=principal.user_id, email=principal.email, organization_id=principal.organization_id,
                      organization_name=principal.organization_name, role=principal.role, analysis_enabled=False)


def _client(principal, client_id):
    """Empresa operativa de un cliente de la cartera del partner (404 si no es de su cartera)."""
    with _connect() as c:
        row = c.execute('''SELECT c.operational_organization_id::text AS oid, o.name, c.partner_organization_id::text AS portfolio
            FROM partner_clients c JOIN organizations o ON o.id = c.operational_organization_id
            WHERE c.id = %s AND c.partner_organization_id = %s AND c.onboarding_status <> 'suspended' ''',
                        (str(client_id), principal.organization_id)).fetchone()
    if not row:
        raise HTTPException(404, 'Cliente no disponible en esta cartera.')
    return row


def _scoped(principal, client_id, action):
    role, allowed = action
    if principal.token_kind != 'user' or principal.role not in allowed:
        raise HTTPException(403, 'Tu rol no puede hacer esta acción.' if principal.role.startswith('partner') else
                            'Se requiere una sesión de Partner.')
    client = _client(principal, client_id)
    scoped = replace(principal, organization_id=client['oid'], organization_name=client['name'], role=role,
                     partner_delegation=True)
    return scoped, client


def _run(principal, client_id, action, call):
    scoped, client = _scoped(principal, client_id, action)
    try:
        return call(scoped), scoped, client
    except HTTPException:
        raise
    except (OperatorRepositoryError, PartnerRepositoryError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(422, 'Revisá los datos del pedido: ' + '; '.join(e['msg'] for e in exc.errors()[:3])) from exc


def _announce_launch(principal, client, campaign_id):
    """Aviso a Hooklight: notificación en el operativo, Actividad de los dos lados y correo."""
    with _connect() as c:
        campaign = c.execute('SELECT name FROM campaigns WHERE id = %s', (campaign_id,)).fetchone()
        partner = c.execute('SELECT name FROM organizations WHERE id = %s', (principal.organization_id,)).fetchone()
        name = campaign['name'] if campaign else campaign_id
        title = f"{partner['name']} lanzó «{name}» de {client['name']}"
        c.execute('''INSERT INTO operator_notifications(campaign_id, kind, title)
            VALUES (%s, 'partner_campaign_launched', %s) ON CONFLICT DO NOTHING''', (campaign_id, title[:240]))
        c.execute('''INSERT INTO partner_audit_logs(id, partner_organization_id, actor_user_id, actor_email, actor_role,
            action, resource_type, resource_id, details) VALUES (%s, %s, %s, %s, %s, 'partner.campaign.launched',
            'campaign', NULL, %s::jsonb)''',
                  (str(uuid4()), principal.organization_id, principal.user_id, principal.email, principal.role,
                   json.dumps({'campaign_id': campaign_id, 'campaign_name': name, 'organization_id': client['oid'],
                               'organization_name': client['name']})))
    try:
        from .email_transport import capture_email_in_mailpit
        from .models import LocalEmailCaptureRequest
        from html import escape
        body = (f'<p>{escape(partner["name"])} lanzó la campaña <strong>{escape(name)}</strong> de '
                f'<strong>{escape(client["name"])}</strong>.</p><p>Responsable: {escape(principal.email)}.</p>'
                '<p>La campaña queda visible en el panel operativo, donde se puede pausar si hace falta.</p>')
        capture_email_in_mailpit(LocalEmailCaptureRequest(
            delivery_id=uuid4(), from_name='Hooklight Partner', from_email=HOOKLIGHT_SUPPORT,
            to_email=HOOKLIGHT_SUPPORT, subject=('Partner lanzó una campaña: ' + name)[:240], html_body=body),
            os.environ.get('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))
    except Exception:
        pass  # El aviso del panel y la Actividad ya quedaron registrados.


def prepare_after_partner_approval(principal, organization_id, authorization_id):
    """Borrador automático + preparación (correos y calendario) cuando aprueba el partner.

    A diferencia del operativo, la generación se llama directo (sin n8n): así no se emite ninguna sesión
    nueva a nombre del partner sobre la empresa. Nunca hace fallar la aprobación."""
    from .campaign_automation import enabled, ensure_draft, prepare
    from .campaign_revisions import append_email_revision
    from .operator_repository import _organization_cursor
    if not enabled():
        return {'state': 'disabled'}
    with _connect() as c:
        org = c.execute('SELECT name FROM organizations WHERE id = %s', (organization_id,)).fetchone()
    scoped = replace(principal, organization_id=organization_id, organization_name=org['name'] if org else None,
                     role='campaign_manager', partner_delegation=True)
    try:
        with _organization_cursor(scoped) as cur:
            cur.execute("SELECT set_config('hooklight.actor_user_id', %s, true)", (scoped.user_id,))
            campaign_id = ensure_draft(cur, scoped, authorization_id)
    except Exception as exc:
        return {'state': 'blocked', 'reason': 'No se pudo crear el borrador de la campaña: ' + str(exc)[:160]}
    if not campaign_id:
        return {'state': 'disabled'}
    def generate(p, cid, eid, body):
        # Con IA si está disponible; si el proveedor no responde, la generación de respaldo del sistema (sin IA).
        try:
            return append_email_revision(p, cid, eid, body)
        except OperatorRepositoryError as exc:
            if exc.status_code != 502:
                raise
            return append_email_revision(p, cid, eid, body.model_copy(update={'generation_strategy': 'offline'}))

    try:
        prepared = prepare(scoped, campaign_id, generate=generate)
        return {**prepared, 'campaign_id': campaign_id}
    except Exception as exc:
        return {'state': 'blocked', 'campaign_id': campaign_id,
                'reason': 'El borrador está creado; los correos se pueden generar desde la campaña. ' + str(exc)[:160]}


# ---- Endpoints (mismo cuerpo que los del operativo) --------------------------

BASE = '/v1/partner/clients/{client_id}/campaigns/{campaign_id}'


def _writer(principal: AuthPrincipal = Depends(require_partner_read_access)):
    return principal


@router.post(BASE + '/emails/{email_id}/revisions/generate', status_code=201)
def partner_generate_revision(client_id: UUID, campaign_id: str, email_id: UUID, payload: dict,
                              principal=Depends(_writer)):
    """Pedir otro correo (admin o gestor). Misma generación que el operativo, incluida la de respaldo sin IA."""
    from .campaign_revisions import RevisionGenerateInput, append_email_revision
    body = lambda: RevisionGenerateInput.model_validate(payload)
    return _run(principal, client_id, MANAGE, lambda s: append_email_revision(s, campaign_id, email_id, body()))[0]


@router.post(BASE + '/emails/{email_id}/revisions/{revision_id}/review')
def partner_review_revision(client_id: UUID, campaign_id: str, email_id: UUID, revision_id: UUID, payload: dict,
                            principal=Depends(_writer)):
    from .campaign_reviews import RevisionReviewInput, review_revision
    body = lambda: RevisionReviewInput.model_validate(payload)
    return _run(principal, client_id, APPROVE,
                lambda s: review_revision(s, campaign_id, email_id, revision_id, body()))[0]


@router.post(BASE + '/batch-review')
def partner_batch_review(client_id: UUID, campaign_id: str, payload: dict, principal=Depends(_writer)):
    from .campaign_batch_reviews import BatchReviewInput, approve_batch
    body = lambda: BatchReviewInput.model_validate(payload)
    return _run(principal, client_id, APPROVE, lambda s: approve_batch(s, campaign_id, body()))[0]


@router.post(BASE + '/execution-selection/{step}')
def partner_execution_selection(client_id: UUID, campaign_id: str, step: str, payload: dict, principal=Depends(_writer)):
    from .campaign_selections import (SelectionConfirmInput, SelectionDeselectInput, SelectionPreviewInput,
                                      confirm_execution_selection, preview_execution_selection)
    if step == 'preview':
        body = lambda: SelectionPreviewInput.model_validate(payload)
        return _run(principal, client_id, MANAGE, lambda s: preview_execution_selection(s, campaign_id, body()))[0]
    if step in {'select', 'deselect'}:
        body = lambda: (SelectionConfirmInput if step == 'select' else SelectionDeselectInput).model_validate(payload)
        return _run(principal, client_id, MANAGE,
                    lambda s: confirm_execution_selection(s, campaign_id, body(), deselect=step == 'deselect'))[0]
    raise HTTPException(404, 'Paso no disponible.')


@router.post(BASE + '/schedule/{step}')
def partner_schedule(client_id: UUID, campaign_id: str, step: str, payload: dict, principal=Depends(_writer)):
    from .campaign_manifest_schedule import (ManifestScheduleConfirmInput, ManifestScheduleInput,
                                             confirm_manifest_schedule, preview_manifest_schedule)
    if step == 'preview':
        body = lambda: ManifestScheduleInput.model_validate(payload)
        return _run(principal, client_id, MANAGE, lambda s: preview_manifest_schedule(s, campaign_id, body()))[0]
    if step == 'confirm':
        body = lambda: ManifestScheduleConfirmInput.model_validate(payload)
        return _run(principal, client_id, MANAGE, lambda s: confirm_manifest_schedule(s, campaign_id, body()))[0]
    raise HTTPException(404, 'Paso no disponible.')


@router.post(BASE + '/execution/preview')
def partner_execution_preview(client_id: UUID, campaign_id: str, principal=Depends(_writer)):
    """Vista previa antes de lanzar (solo el admin del partner, como en el operativo)."""
    from .campaign_execution import preview_execution_activation
    return _run(principal, client_id, APPROVE, lambda s: preview_execution_activation(s, campaign_id))[0]


@router.get(BASE + '/execution')
def partner_execution_state(client_id: UUID, campaign_id: str, principal=Depends(_writer)):
    from .campaign_execution import load_manifest_execution
    return _run(principal, client_id, MANAGE, lambda s: load_manifest_execution(s, campaign_id))[0]


@router.post(BASE + '/activate')
def partner_activate(client_id: UUID, campaign_id: str, payload: dict, principal=Depends(_writer)):
    """Lanzar: solo el admin del partner. Avisa a Hooklight."""
    from .campaign_execution import ExecutionActivationInput, activate_manifest_execution
    body = lambda: ExecutionActivationInput.model_validate(payload)
    result, scoped, client = _run(principal, client_id, APPROVE,
                                  lambda s: activate_manifest_execution(s, campaign_id, body()))
    if not (isinstance(result, dict) and result.get('replayed')):
        _announce_launch(principal, client, campaign_id)
    return result


@router.post(BASE + '/deactivate')
def partner_deactivate(client_id: UUID, campaign_id: str, payload: dict, principal=Depends(_writer)):
    """Pausar envíos de una campaña de su cartera (el admin del partner). Hooklight pausa desde el operativo."""
    from .models import OperatorCampaignDeactivationRequest
    from .operator_repository import deactivate_campaign
    body = lambda: OperatorCampaignDeactivationRequest.model_validate(payload)
    return _run(principal, client_id, APPROVE, lambda s: deactivate_campaign(s, campaign_id, body().reason))[0]
