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
from datetime import date, timedelta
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
    from .admin_audit import system_connect as connect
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


# ---- Acciones de un botón para la pantalla de Partner ------------------------

def _mask(text, words):
    import re as _re
    for word, label in words:
        if word and len(word) >= 2:
            text = _re.sub(r'(?<!\w)' + _re.escape(word) + r'(?!\w)', label, text or '', flags=_re.I)
    return text


@router.get(BASE + '/preparation')
def partner_campaign_preparation(client_id: UUID, campaign_id: str, principal=Depends(_writer)):
    """Correos (asunto, vista previa sin datos de personas y estado) y estado del envío."""
    from .operator_repository import _organization_cursor

    def read(s):
        with _organization_cursor(s) as cur:
            cur.execute('''SELECT id, name, status, is_active, start_date, end_date, execution_mode
                           FROM campaigns WHERE id = %s''', (campaign_id,))
            campaign = cur.fetchone()
            if not campaign:
                raise HTTPException(404, 'Campaña no disponible en esta cartera.')
            cur.execute('''SELECT e.id::text, e.name, e.scenario, e.version, r.id::text AS revision_id,
                    r.content_hash AS revision_hash, r.origin, r.document->'artifacts'->0 AS sample,
                    COALESCE(v.decision = 'approved' AND v.revision_id = r.id, false) AS approved,
                    CASE WHEN v.revision_id = r.id THEN v.decision END AS decision,
                    rs.document->>'recipient_set_id' AS recipient_set_id, rs.version AS recipient_set_version,
                    rs.content_hash AS recipient_set_hash
                FROM campaign_emails e
                LEFT JOIN LATERAL (SELECT * FROM campaign_email_revisions x WHERE x.email_id = e.id
                                   ORDER BY number DESC LIMIT 1) r ON true
                LEFT JOIN LATERAL (SELECT * FROM campaign_revision_reviews x WHERE x.email_id = e.id
                                   ORDER BY number DESC LIMIT 1) v ON true
                LEFT JOIN LATERAL (SELECT * FROM campaign_email_recipient_sets x WHERE x.email_id = e.id
                                   ORDER BY version DESC LIMIT 1) rs ON true
                WHERE e.campaign_id = %s ORDER BY e.created_at, e.id''', (campaign_id,))
            emails = cur.fetchall()
            cur.execute('SELECT version, content_hash FROM campaign_manifest_schedules WHERE campaign_id = %s '
                        'ORDER BY version DESC LIMIT 1', (campaign_id,))
            schedule = cur.fetchone()
            window = _launch_window(cur, campaign_id)
            cur.execute('SELECT count(*) AS n FROM campaign_deliveries WHERE campaign_id = %s', (campaign_id,))
            deliveries = cur.fetchone()['n']
            items = []
            for e in emails:
                sample = e.pop('sample') or {}
                content = sample.get('content') or {}
                words = []
                recipient = sample.get('recipient') or {}
                if recipient.get('participant_id'):
                    cur.execute('SELECT first_name, last_name FROM participants WHERE id = %s', (recipient['participant_id'],))
                    person = cur.fetchone() or {}
                    words = [(recipient.get('address'), '[correo]'),
                             (f"{person.get('first_name', '')} {person.get('last_name', '')}".strip(), '[Nombre]'),
                             (person.get('first_name'), '[Nombre]'), (person.get('last_name'), '[Apellido]')]
                elif recipient.get('address'):
                    words = [(recipient['address'], '[correo]')]
                items.append({**e, 'subject': _mask(content.get('subject'), words),
                              'sender_name': content.get('sender_name'),
                              'preview_html': _mask(content.get('html_body'), words)})
        return {'campaign': {k: (str(v) if k in ('start_date', 'end_date') and v else v) for k, v in campaign.items()},
                'emails': items, 'schedule_confirmed': bool(schedule), 'deliveries': deliveries,
                'window': {k: v.isoformat() for k, v in window.items()}}

    data, scoped, client = _run(principal, client_id, MANAGE, read)
    data['can'] = {'manage': principal.role in MANAGE[1], 'approve': principal.role in APPROVE[1],
                   'launch': principal.role in APPROVE[1]}
    return data


def _launch_window(cur, campaign_id):
    """Fechas posibles para el envío: dentro de la autorización y, como en el operativo, empezando al menos
    una semana después de hoy (la aprobación). Fechas de Argentina."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    ar = ZoneInfo('America/Argentina/Buenos_Aires')
    cur.execute('''SELECT a.allowed_start_date, a.allowed_end_date, k.start_date FROM campaigns k
                   JOIN organization_authorizations a ON a.id = k.authorization_id WHERE k.id = %s''', (campaign_id,))
    row = cur.fetchone()
    first = max(row['allowed_start_date'].astimezone(ar).date(), datetime.now(ar).date() + timedelta(days=7))
    return {'earliest_start': first, 'authorized_end': row['allowed_end_date'].astimezone(ar).date(),
            'suggested_start': max(first, row['start_date'].astimezone(ar).date())}


@router.post(BASE + '/prepare-launch')
def partner_prepare_launch(client_id: UUID, campaign_id: str, payload: dict | None = None,
                           principal=Depends(_writer)):
    """Hace, en orden, los mismos pasos que el operativo en "Editar programación" (admin o gestor):
    franja preferida → confirmar los destinatarios del formulario que el partner aprobó → guardar fechas y
    correos aprobados → aprobar la programación. Las fechas quedan dentro de la autorización."""
    from datetime import time

    from .campaign_controls import (PersonDecision, ProgrammingApproval, ProgrammingInput, SettingsInput,
                                    decide_people, programming, save_programming, save_settings)
    from .campaign_controls import settings as control_settings
    from .operator_repository import _organization_cursor

    dates = {}
    for key in ('start', 'end'):
        raw = (payload or {}).get(key + '_date')
        if raw:
            try:
                dates[key] = date.fromisoformat(str(raw))
            except ValueError:
                _scoped(principal, client_id, MANAGE)
                raise HTTPException(422, 'Las fechas tienen que ser del tipo AAAA-MM-DD.')
    if len(dates) == 2 and dates['end'] < dates['start']:
        _scoped(principal, client_id, MANAGE)
        raise HTTPException(422, 'La fecha de fin tiene que ser posterior al inicio.')

    def go(s):
        with _organization_cursor(s) as cur:
            control = control_settings(cur, campaign_id)
            cur.execute('SELECT preferred_send_start, preferred_send_end FROM organizations WHERE id = %s',
                        (s.organization_id,))
            org = cur.fetchone() or {}
            cur.execute('''SELECT e.id::text FROM campaign_emails e WHERE e.campaign_id = %s AND EXISTS (
                SELECT 1 FROM campaign_revision_reviews v WHERE v.email_id = e.id AND v.decision = 'approved'
                AND v.revision_id = (SELECT id FROM campaign_email_revisions x WHERE x.email_id = e.id
                                     ORDER BY number DESC LIMIT 1)) ORDER BY e.created_at, e.id''', (campaign_id,))
            ids = [r['id'] for r in cur.fetchall()]
            window = _launch_window(cur, campaign_id)
        if not ids:
            raise OperatorRepositoryError('Aprobá al menos un correo antes de preparar el envío.', status_code=409)
        # 1) Franja preferida (la de la empresa o 09:00–18:00), como "Editar programación" del operativo.
        if control is None:
            control = save_settings(s, campaign_id, SettingsInput(
                expected_version=1, preferred_start=org.get('preferred_send_start') or time(9),
                preferred_end=org.get('preferred_send_end') or time(18)))
        # 2) Destinatarios: los del formulario que el partner ya aprobó en el paso 1.
        with _organization_cursor(s) as cur:
            cur.execute('''SELECT participant_id, version FROM campaign_recipient_controls
                           WHERE campaign_id = %s AND enabled AND NOT confirmed''', (campaign_id,))
            pending = {r['participant_id']: PersonDecision(expected_version=r['version'], action='approve')
                       for r in cur.fetchall()}
        if pending:
            decide_people(s, campaign_id, pending)
        # 3) Fechas (las que eligió el partner o las sugeridas) y correos aprobados. Las reglas de la plataforma
        #    (una semana después de aprobar, mínimo 5 días hábiles, feriados) las valida save_programming.
        start = dates.get('start') or window['suggested_start']
        end = dates.get('end') or window['authorized_end']
        if start < window['earliest_start'] or end > window['authorized_end']:
            raise OperatorRepositoryError(
                f"Elegí fechas entre el {window['earliest_start']:%d/%m/%Y} y el {window['authorized_end']:%d/%m/%Y}.",
                status_code=409)
        save_programming(s, campaign_id, ProgrammingInput(
            expected_version=control['version'], preferred_start=control['preferred_start'],
            preferred_end=control['preferred_end'], allowed_start_date=start, allowed_end_date=end,
            email_ids=tuple(UUID(i) for i in ids), randomization_seed='partner:' + campaign_id))
        # 4) Repaso y aprobación de la programación (arma la tanda y el calendario).
        preview = programming(s, campaign_id)
        return programming(s, campaign_id, ProgrammingApproval(
            expected_version=preview['version'], preview_hash=preview['preview_hash'], idempotency_key=uuid4(),
            confirmation='APROBAR PROGRAMACION'))

    return _run(principal, client_id, MANAGE, go)[0]


@router.post(BASE + '/launch')
def partner_launch(client_id: UUID, campaign_id: str, payload: dict, principal=Depends(_writer)):
    """Lanzar (solo el admin del partner): vista previa + activación + aviso a Hooklight."""
    from .campaign_execution import ExecutionActivationInput, activate_manifest_execution, preview_execution_activation
    if payload.get('confirmation') != 'ACTIVAR':
        _scoped(principal, client_id, APPROVE)
        raise HTTPException(422, 'Confirmá el lanzamiento escribiendo ACTIVAR.')

    def go(s):
        ep = preview_execution_activation(s, campaign_id)
        return activate_manifest_execution(s, campaign_id, ExecutionActivationInput(
            schedule_id=ep['schedule_id'], schedule_version=ep['schedule_version'], schedule_hash=ep['schedule_hash'],
            selection_id=ep['selection_id'], selection_hash=ep['selection_hash'], expected_version=ep['expected_version'],
            preview_hash=ep['preview_hash'], idempotency_key=uuid4(), confirmation='ACTIVAR',
            notes=str(payload.get('notes') or '')[:2000]))

    result, scoped, client = _run(principal, client_id, APPROVE, go)
    if not (isinstance(result, dict) and result.get('replayed')):
        _announce_launch(principal, client, campaign_id)
    return result


@router.post(BASE + '/pause')
def partner_pause(client_id: UUID, campaign_id: str, payload: dict, principal=Depends(_writer)):
    from .operator_repository import deactivate_campaign
    reason = str(payload.get('reason') or '').strip()
    if len(reason) < 5:
        _scoped(principal, client_id, APPROVE)
        raise HTTPException(422, 'Contá brevemente por qué detenés la campaña.')
    return _run(principal, client_id, APPROVE, lambda s: deactivate_campaign(s, campaign_id, reason[:500]))[0]
