"""Scoped, on-demand campaign reports for authorized staff."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
import os
from statistics import median
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import Field, field_validator
import psycopg
from psycopg.rows import dict_row

from .auth import require_authenticated_user
from .domain_contracts import Contract
from .institutional_terms import TERMS_VERSION
from .metric_cohort import cohort_sql, parameters
from .admin_audit import system_connect as connect
from .operator_repository import _audit
from .partner_repository import _audit as audit_partner
from .report_email_projection import Redactor, registered_signals
from .report_privacy import publish_area

router = APIRouter()
OPERATOR_ROLES = {'platform_admin', 'approver'}
PARTNER_ROLES = {'partner_admin'}
RENEWAL_NOTICE = 'Requiere aceptar los términos actualizados en la renovación'


class IndividualReportInput(Contract):
    reason: str = Field(min_length=10, max_length=400)
    reference: str = Field(min_length=1, max_length=160)
    people: list[UUID] = Field(min_length=1, max_length=1000)

    @field_validator('reason', 'reference', mode='before')
    @classmethod
    def trim_text(cls, value):
        return ' '.join(value.split()) if isinstance(value, str) else value

    @field_validator('people')
    @classmethod
    def distinct_people(cls, value):
        if len(value) != len(set(value)):
            raise ValueError('Seleccioná cada persona una sola vez.')
        return value


def _check_role(principal, partner):
    if principal.token_kind != 'user' or principal.role not in (PARTNER_ROLES if partner else OPERATOR_ROLES):
        raise HTTPException(403, 'Tu rol no permite generar informes individuales.')


@contextmanager
def _report_cursor(principal, organization_id, client_id, *, read_only):
    _check_role(principal, client_id is not None)
    try:
        with connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as connection:
            connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            connection.read_only = read_only
            with connection.cursor() as cursor:
                cursor.execute('SET LOCAL ROLE hooklight_rls_runtime')
                cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true),"
                               "set_config('hooklight.token_kind','user',true)", (principal.user_id,))
                if client_id is None:
                    owner = str(organization_id) if organization_id else principal.organization_id
                    allowed = owner and cursor.execute('SELECT hooklight_read_authority(%s,%s) AS allowed',
                                                       (owner, principal.role)).fetchone()['allowed']
                    if not allowed:
                        raise HTTPException(403, 'No tenés acceso a esta organización.')
                    cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (owner,))
                    yield cursor, owner, None
                    return
                cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (principal.organization_id or '',))
                scope = cursor.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)',
                                       (client_id,)).fetchone()
                if not scope:
                    raise HTTPException(403, 'El cliente no pertenece a tu cartera.')
                owner = str(scope['organization_id'])
                from .client_emails import partner_brand
                brand = partner_brand(cursor, principal.organization_id)
                cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (owner,))
                yield cursor, owner, brand
    except (psycopg.Error, KeyError) as exc:
        raise HTTPException(503, 'No se pudo consultar el informe individual.') from exc


def _campaign(cursor, owner, campaign_id):
    row = cursor.execute("""SELECT c.id, c.name, o.name AS organization, c.start_date, c.end_date,
        c.results_closed_at, c.tracking_status, c.status, c.anonymized_at, c.difficulty,
        COALESCE(c.results_close_at,c.end_date+c.results_grace_hours*interval '1 hour') AS collection_deadline,
        EXISTS (
          SELECT 1 FROM organization_authorizations a
          JOIN intake_submissions i ON (i.organization_id,i.id)=(a.organization_id,a.id)
          WHERE a.organization_id=c.organization_id AND a.authorization_confirmed
            AND a.authorized_scope='simulacion_controlada_de_phishing'
            AND i.operator_review_status='approved'
            AND i.payload->>'institutional_terms_version'=%s
            AND i.payload->>'participants_informed'='true'
            AND i.payload->>'information_acknowledged'='true'
        ) AS accepted_terms
      FROM campaigns c JOIN organizations o ON o.id=c.organization_id
      WHERE c.id=%s AND c.organization_id=%s
        AND hooklight_client_visible(c.organization_id,false)""", (TERMS_VERSION, campaign_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, 'Campaña no disponible.')
    return row


def _availability(campaign):
    from .results_window import production_results_pending
    if production_results_pending(campaign['end_date'],campaign.get('collection_deadline'),datetime.now(timezone.utc)):
        return {'visible': False, 'enabled': False}
    if (campaign['status'] != 'completed' or campaign['tracking_status'] != 'closed'
            or not all(campaign[key] for key in ('results_closed_at', 'start_date', 'end_date'))):
        return {'visible': False, 'enabled': False}
    if not campaign['accepted_terms']:
        return {'visible': True, 'enabled': False, 'message': RENEWAL_NOTICE}
    if campaign['anonymized_at']:
        return {'visible': True, 'enabled': False, 'message': 'Terminó el plazo de conservación de datos individuales.'}
    return {'visible': True, 'enabled': True}


def _eligible_people(cursor, owner, campaign):
    rows = cursor.execute(cohort_sql() + """
      SELECT p.id, p.name, p.email, f.area, p.role, min(f.site_name) AS site,
        bool_or(f.clicked) AS clicked
      FROM flags f JOIN participants p
        ON (p.organization_id,p.id)=(f.organization_id,f.participant_id)
      WHERE f.recipient_type='individual' AND p.recipient_type='individual' AND p.anonymized_at IS NULL
      GROUP BY p.id,p.name,p.email,f.area,p.role ORDER BY lower(p.name), p.id
    """, parameters(campaign['start_date'], campaign['results_closed_at'],
                    campaign=campaign['id'], organization=owner)).fetchall()
    return [dict(row, id=str(row['id'])) for row in rows]


def _deliveries(cursor, owner, campaign, picked):
    return cursor.execute(cohort_sql() + """
      , event_times AS (
        SELECT delivery_id, min(event_at) FILTER (WHERE event_type='open') AS opened_at,
          min(event_at) FILTER (WHERE event_type='click') AS clicked_at
        FROM es WHERE delivery_id IS NOT NULL GROUP BY delivery_id
      )
      SELECT f.participant_id::text, f.area, f.cohort_sent_at AS sent_at,
        t.opened_at, t.clicked_at,
        CASE WHEN f.participant_id=ANY(%(picked)s::uuid[]) THEN
          COALESCE(u.payload->'content'->>'subject', draft.subject) END AS subject,
        CASE WHEN f.participant_id=ANY(%(picked)s::uuid[]) THEN
          COALESCE(r.generation_info->'artifacts'->draft.artifact_id::text,
                   jsonb_build_object('risk_signals',COALESCE(draft.risk_signals,'[]'::jsonb))) END AS metadata,
        CASE WHEN f.participant_id=ANY(%(picked)s::uuid[]) THEN r.generation_info - 'artifacts' END AS scenario_data,
        CASE WHEN f.participant_id=ANY(%(picked)s::uuid[]) THEN
          COALESCE(u.payload->'content'->>'sender_name',draft.sender_name) END AS sender
      FROM flags f
      JOIN campaign_deliveries d ON (d.organization_id,d.campaign_id,d.id)=(f.organization_id,f.campaign_id,f.delivery_id)
      LEFT JOIN event_times t ON t.delivery_id=f.delivery_id
      LEFT JOIN ai_campaign_drafts draft ON (draft.organization_id,draft.campaign_id,draft.id)=(d.organization_id,d.campaign_id,d.draft_id)
      LEFT JOIN campaign_execution_units u ON (u.organization_id,u.campaign_id,u.id,u.delivery_id)=(d.organization_id,d.campaign_id,d.execution_unit_id,d.id)
      LEFT JOIN campaign_delivery_attribution x ON (x.organization_id,x.campaign_id,x.delivery_id)=(d.organization_id,d.campaign_id,d.id)
      LEFT JOIN campaign_email_revisions r ON (r.organization_id,r.campaign_id,r.id)=(x.organization_id,x.campaign_id,x.revision_id)
      WHERE f.recipient_type='individual'
      ORDER BY f.cohort_sent_at, f.delivery_id
    """, parameters(campaign['start_date'], campaign['results_closed_at'], campaign=campaign['id'],
                    organization=owner) | {'picked': list(picked)}).fetchall()


def _history(cursor, owner, campaign, picked):
    return cursor.execute(cohort_sql() + """
      , history AS (
        SELECT f.participant_id::text,c.id,c.end_date, count(*) AS received,
          count(*) FILTER (WHERE f.clicked) AS clicks,
          row_number() OVER (PARTITION BY f.participant_id ORDER BY c.end_date DESC,c.id) AS position
        FROM flags f JOIN cs c ON (c.organization_id,c.id)=(f.organization_id,f.campaign_id)
        WHERE c.id<>%(current_id)s AND c.status='completed' AND c.tracking_status='closed'
          AND c.results_closed_at IS NOT NULL AND c.anonymized_at IS NULL
          AND c.end_date<%(current_end)s AND f.recipient_type='individual'
          AND f.participant_id=ANY(%(picked)s::uuid[])
        GROUP BY f.participant_id,c.id,c.end_date
      )
      SELECT participant_id,end_date,received,clicks FROM history WHERE position<=5
      ORDER BY end_date,id
    """, parameters(datetime(2000, 1, 1, tzinfo=timezone.utc), campaign['results_closed_at'],
                    organization=owner) | {'current_id': campaign['id'], 'current_end': campaign['end_date'],
                                           'picked': list(picked)}).fetchall()


def _delay(row):
    if row['clicked_at'] and row['clicked_at'] >= row['sent_at']:
        return (row['clicked_at'] - row['sent_at']).total_seconds()
    return None


def _rate(rows):
    return 100 * sum(bool(row['clicked_at']) for row in rows) / len(rows) if rows else None


def _comparison(rows, person):
    area = [row for row in rows if row['area'] == person['area']]
    reveal_area = publish_area(len({row['participant_id'] for row in area}))
    latencies = [delay for row in area if (delay := _delay(row)) is not None]
    return _rate(rows), _rate(area) if reveal_area else None, median(latencies) if reveal_area and latencies else None


def _documents(cursor, owner, campaign, selected, request, principal, brand):
    from .individual_report_pdf import render

    people = {row['id']: row for row in _eligible_people(cursor, owner, campaign)}
    if any(str(identity) not in people for identity in selected):
        raise HTTPException(422, 'Elegí únicamente personas con envíos acreditados en esta campaña.')
    rows = _deliveries(cursor, owner, campaign, {str(identity) for identity in selected})
    histories = _history(cursor, owner, campaign, {str(identity) for identity in selected})
    roster = cursor.execute('SELECT name,email FROM participants WHERE organization_id=%s AND anonymized_at IS NULL',
                            (owner,)).fetchall()
    redact = Redactor(value for person in roster for value in person.values())
    generated_at = datetime.now(timezone.utc)
    received_by = {}
    for row in rows:
        received_by.setdefault(row['participant_id'], []).append(row)
    archive = BytesIO()
    with ZipFile(archive, 'w', ZIP_DEFLATED) as zip_file:
        for number, identity in enumerate(selected, 1):
            person = people[str(identity)]
            own = received_by.get(str(identity), [])
            evidence = []
            for row in own:
                metadata = row['metadata'] or {}
                scenario = row['scenario_data'] or {}
                simulated_identity = (metadata.get('context_trace') or {}).get('simulated_identity') or {}
                identity_kind = {'declared_system': 'declared', 'functional': 'internal'}.get(simulated_identity.get('kind'))
                signals, categories = registered_signals(metadata, redact)
                kind = metadata.get('trap_type') or scenario.get('trap_type')
                if not kind and categories:
                    kind = ' · '.join(name for key, name in (
                        ('urgency', 'Urgencia'), ('link', 'Enlace inesperado'), ('sender', 'Remitente dudoso'),
                        ('domain', 'Dominio sospechoso')) if key in categories)
                evidence.append({
                    **{key: row[key] for key in ('sent_at', 'opened_at', 'clicked_at')},
                    'subject': redact(row['subject']), 'signals': [signal['description'] for signal in signals],
                    'categories': categories, 'delay': _delay(row),
                    'brand': redact(metadata.get('brand_name') or scenario.get('brand_name') or
                                    simulated_identity.get('system') or simulated_identity.get('name') or row.get('sender')),
                    'origin': metadata.get('brand_origin') or scenario.get('brand_origin') or identity_kind,
                    'kind': redact(kind),
                })
            total_rate, area_rate, area_median = _comparison(rows, person)
            result = render(campaign, person, evidence, [item for item in histories if item['participant_id'] == str(identity)],
                            total_rate=total_rate, area_rate=area_rate, area_median=area_median,
                            reason=redact(request.reason), reference=redact(request.reference),
                            actor=principal.email, generated_at=generated_at, brand=brand)
            zip_file.writestr(f'informe-individual-{number:03}.pdf', result)
    return archive.getvalue()


def _handle(principal, campaign_id, *, organization_id=None, client_id=None, include_people=False, request=None):
    with _report_cursor(principal, organization_id, client_id, read_only=request is None) as (cursor, owner, brand):
        campaign = _campaign(cursor, owner, campaign_id)
        access = _availability(campaign)
        if request is None:
            if include_people and access['enabled']:
                access['people'] = [{key: person[key] for key in ('id', 'name', 'email', 'area', 'clicked')}
                                    for person in _eligible_people(cursor, owner, campaign)]
            return JSONResponse(access, headers={'Cache-Control': 'private, no-store'})
        if not access['enabled']:
            raise HTTPException(403 if access.get('message') == RENEWAL_NOTICE else 409,
                                access.get('message', 'Los resultados de la campaña siguen abiertos.'))
        archive = _documents(cursor, owner, campaign, request.people, request, principal, brand)
        evidence = {'campaign_id': campaign_id, 'reason': request.reason, 'reference': request.reference,
                    'person_ids': [str(identity) for identity in request.people]}
        if client_id is None:
            _audit(cursor, replace(principal, organization_id=owner), 'individual_report.generated',
                   'campaign', campaign_id, evidence)
        else:
            cursor.execute("SELECT set_config('hooklight.organization_id',%s,true)", (principal.organization_id,))
            audit_partner(cursor, principal, 'individual_report.generated', 'partner_client', str(client_id), evidence)
    return Response(archive, media_type='application/zip', headers={
        'Content-Disposition': 'attachment; filename="informes-individuales.zip"',
        'Cache-Control': 'private, no-store',
    })


@router.get('/v1/operator/campaigns/{campaign_id}/individual-reports')
def operator_options(campaign_id: str, organization_id: UUID | None = None, include_people: bool = False,
                     principal=Depends(require_authenticated_user)):
    return _handle(principal, campaign_id, organization_id=organization_id, include_people=include_people)


@router.post('/v1/operator/campaigns/{campaign_id}/individual-reports')
def operator_download(campaign_id: str, request: IndividualReportInput, organization_id: UUID | None = None,
                      principal=Depends(require_authenticated_user)):
    return _handle(principal, campaign_id, organization_id=organization_id, request=request)


@router.get('/v1/partner/organizations/{client_id}/campaigns/{campaign_id}/individual-reports')
def partner_options(client_id: UUID, campaign_id: str, include_people: bool = False,
                    principal=Depends(require_authenticated_user)):
    return _handle(principal, campaign_id, client_id=client_id, include_people=include_people)


@router.post('/v1/partner/organizations/{client_id}/campaigns/{campaign_id}/individual-reports')
def partner_download(client_id: UUID, campaign_id: str, request: IndividualReportInput,
                     principal=Depends(require_authenticated_user)):
    return _handle(principal, campaign_id, client_id=client_id, request=request)
