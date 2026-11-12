from contextlib import nullcontext
"""B09 planning only. Immutable B08 references; no delivery or transport producer."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid5

from pydantic import Field, model_validator

from . import auth
from .campaign_emails import _access, _campaign
from .campaign_scheduler import LOCAL_TIMEZONE, RESULTS_GRACE_PERIOD, SCHEDULE_TIMEZONE, build_manifest_schedule
from .campaign_selections import _all_emails, _counts, _current, _json, _read_selection
from .domain_contracts import Contract, Digest, ExecutionSelection, document_hash
from .domain_commands import ScheduleRequest
from .operator_repository import OperatorRepositoryError, _audit, _organization_cursor


class ManifestScheduleInput(Contract):
    selection_id: UUID
    selection_version: int = Field(ge=2, strict=True)
    selection_hash: Digest
    expected_version: int = Field(ge=1, strict=True)
    allowed_start_date: date
    allowed_end_date: date
    randomization_seed: str = Field(min_length=1, max_length=200, strict=True)
    first_delivery_at: datetime | None = None

    @model_validator(mode='after')
    def period(self):
        if self.allowed_end_date < self.allowed_start_date:
            raise ValueError('La fecha de fin debe ser posterior o igual al inicio.')
        if self.first_delivery_at and self.first_delivery_at.tzinfo is None:
            raise ValueError('El primer horario requiere zona horaria explícita.')
        return self


class ManifestScheduleConfirmInput(ManifestScheduleInput):
    preview_hash: Digest
    idempotency_key: UUID


class ScheduleEvidence(Contract):
    evidence: dict


def schedule_hash(kind, evidence):
    return document_hash(kind, ScheduleEvidence(evidence=evidence))


def _access_schedule(principal, *, write=False):
    _access(principal)
    if write and principal.role not in {'platform_admin', 'campaign_manager'}:
        raise OperatorRepositoryError('Sólo Admin y gestor pueden confirmar una agenda.', status_code=403)
    if write and os.getenv('HOOKLIGHT_MANIFEST_SCHEDULE_WRITES_ENABLED', 'true').lower() not in {'true', '1', 'yes'}:
        raise OperatorRepositoryError('La confirmación de agendas está deshabilitada.', status_code=404)


def require_legacy_schedule(cursor, campaign_id):
    if os.getenv('HOOKLIGHT_CAMPAIGN_DETAIL_ENABLED','false').lower() in {'true','1','yes'}:
        raise OperatorRepositoryError('La programación usa el detalle de campaña y contenido aprobado; la vía anterior está cerrada.',status_code=409)
    # Persisted B03/B04/B05/B08 provenance is capability, never inferred intent.
    cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b04:bridge:{campaign_id}',))
    cursor.execute('SELECT hooklight_requires_manifest_schedule(%s) AS required', (campaign_id,))
    row = cursor.fetchone()
    required = row['required'] if isinstance(row, dict) else row[0]
    if required:
        raise OperatorRepositoryError('Esta campaña requiere una selección B08 confirmada y su agenda de manifiesto.', status_code=409)


def _latest(cursor, campaign_id, version=None):
    cursor.execute('''SELECT id::text AS schedule_id,version,selection_id::text,selection_version,
        selection_hash,content_hash,document,created_at,created_by::text FROM campaign_manifest_schedules
        WHERE campaign_id=%s''' + (' AND version=%s' if version is not None else '') + ' ORDER BY version DESC LIMIT 1',
        (campaign_id, version) if version is not None else (campaign_id,))
    return cursor.fetchone()


def _snapshot(cursor, campaign_id, payload):
    _campaign(cursor, campaign_id, editable=True)
    selection = _current(cursor, campaign_id)
    if selection is None or (selection['selection_id'], selection['version'], selection['content_hash']) != (
            str(payload.selection_id), payload.selection_version, payload.selection_hash):
        raise OperatorRepositoryError('Cambió la selección; recuperá el manifiesto confirmado y revisá la agenda.', status_code=409)
    state = _read_selection(cursor, campaign_id, selection)
    if not state['usable']:
        reason = state['blockers'][0]['reason'] if state['blockers'] else 'La selección está retirada.'
        raise OperatorRepositoryError(reason, status_code=409)
    manifest = ExecutionSelection.model_validate(selection['document'])
    return selection, manifest, state


def _occupied_slots(cursor, campaign_id):
    cursor.execute('''SELECT scheduled_for FROM campaign_schedule_intentions i
        WHERE i.campaign_id<>%s AND schedule_version=(SELECT max(version) FROM campaign_manifest_schedules s WHERE s.campaign_id=i.campaign_id)
        UNION ALL SELECT scheduled_for FROM campaign_deliveries WHERE campaign_id<>%s AND status NOT IN ('cancelled','failed')''',
        (campaign_id,campaign_id))
    return {(r['scheduled_for'].astimezone(LOCAL_TIMEZONE).date(),r['scheduled_for'].astimezone(LOCAL_TIMEZONE).hour*60+
        r['scheduled_for'].astimezone(LOCAL_TIMEZONE).minute) for r in cursor.fetchall()}


def _preview(cursor, principal, campaign_id, payload):
    schedule = _latest(cursor, campaign_id)
    version = schedule['version'] if schedule else 1
    if version != payload.expected_version:
        raise OperatorRepositoryError('La agenda cambió; recuperá su versión vigente.', status_code=409)
    selection, manifest, state = _snapshot(cursor, campaign_id, payload)
    start, end = payload.allowed_start_date, payload.allowed_end_date
    now = datetime.now(timezone.utc)
    from .campaign_controls import policy_context,settings as detail_settings
    policy=policy_context(cursor,campaign_id)
    if start < now.astimezone(LOCAL_TIMEZONE).date() and policy is None:
        raise OperatorRepositoryError('La agenda no admite fechas pasadas.', status_code=409)
    cursor.execute('SELECT start_date,end_date FROM campaigns WHERE id=%s', (campaign_id,))
    period = cursor.fetchone()
    authority = selection['authority']
    lower = max(datetime.fromisoformat(authority['allowed_start_date']), period['start_date'])
    upper = min(datetime.fromisoformat(authority['allowed_end_date']), period['end_date'])
    if start < lower.astimezone(LOCAL_TIMEZONE).date() or end > upper.astimezone(LOCAL_TIMEZONE).date():
        raise OperatorRepositoryError('El período excede la ventana institucional o de campaña.', status_code=409)
    try:
        occupied = _occupied_slots(cursor,campaign_id)
        if policy is not None:
            if payload.first_delivery_at:raise ValueError('La programación de campaña usa la franja preferida, sin sobrescribir días por banda.')
            policy['occupied']=occupied;policy['brands']={};policy['frequency_keys']={}
            cursor.execute('SELECT participant_id::text,frequency_key::text FROM campaign_recipient_controls WHERE campaign_id=%s AND enabled',(campaign_id,))
            policy['frequency_keys']={r['participant_id']:r['frequency_key'] for r in cursor.fetchall()}
            for item in manifest.items:
                cursor.execute('SELECT generation_info FROM campaign_email_revisions WHERE id=%s',(item.revision.revision_id,))
                info=cursor.fetchone()['generation_info']
                for artifact in item.revision.artifacts:
                    meta=info.get('artifacts',{}).get(str(artifact.artifact_id),{})
                    brand=meta.get('context_trace',{}).get('simulated_identity',{}).get('system') or artifact.content.sender_name
                    policy['brands'][str(artifact.artifact_id)]=brand
                    if str(artifact.recipient.participant_id) not in policy['frequency_keys']:raise ValueError('La selección incluye destinatarios deshabilitados; corregí el conjunto.')
        for attempt in range(26):
            seed=payload.randomization_seed if attempt==0 else f'{payload.randomization_seed}-retry-{attempt}'
            rows = build_manifest_schedule(manifest, start, end, seed, **({'policy':policy} if policy is not None else {}))
            if payload.first_delivery_at:
                first=payload.first_delivery_at.astimezone(LOCAL_TIMEZONE).replace(second=0,microsecond=0)
                if first.date()!=start:
                    raise ValueError('El primer horario debe pertenecer a la fecha de inicio.')
                # Preserve one email per recipient/day and one delivery/minute.
                per_day={}
                for row in sorted(rows,key=lambda r:(r['sequence_number'],r['email_id'],r['participant_id'])):
                    day=start+timedelta(days=row['sequence_number']-1)
                    minute=per_day.get(day,0)
                    at=first.replace(year=day.year,month=day.month,day=day.day)+timedelta(minutes=minute)
                    while (day,at.hour*60+at.minute) in occupied:
                        minute+=1;at=first.replace(year=day.year,month=day.month,day=day.day)+timedelta(minutes=minute)
                    if at.date()!=day or not 7<=at.hour<23 or day>end:
                        raise ValueError('No hay capacidad entre 07:00 y 23:00 dentro del período elegido.')
                    per_day[day]=minute+1
                    row.update(scheduled_at=at.isoformat(),local_date=day.isoformat(),is_working_hours=9<=at.hour<18)
                rows.sort(key=lambda r:(r['scheduled_at'],r['intention_id']))
            slots={(date.fromisoformat(r['local_date']),datetime.fromisoformat(r['scheduled_at']).hour*60+
                datetime.fromisoformat(r['scheduled_at']).minute) for r in rows}
            if slots.isdisjoint(occupied):
                break
        else:
            raise ValueError('No se encontraron minutos libres; ampliá el período o cambiá la semilla.')
    except ValueError as exc:
        raise OperatorRepositoryError(str(exc), status_code=409) from exc
    if not rows:
        raise OperatorRepositoryError('Todos los correos elegidos ya fueron enviados; agregá contenido nuevo.',status_code=409)
    if any(not max(now, lower) < datetime.fromisoformat(row['scheduled_at']) <= upper for row in rows):
        raise OperatorRepositoryError('El horario calculado quedó en el pasado o fuera de la ventana autorizada; elegí otro período o semilla.', status_code=409)
    for row in rows:
        cursor.execute('''SELECT id::text FROM ai_campaign_drafts WHERE organization_id=%s AND campaign_id=%s
            AND artifact_id=%s AND participant_id=%s AND model_kind='domain_v1' ''',
            (principal.organization_id, campaign_id, row['artifact_id'], row['participant_id']))
        projection = cursor.fetchone()
        if projection is None:
            raise OperatorRepositoryError('Falta la proyección compatible del artefacto seleccionado.', status_code=409)
        row['draft_id'] = projection['id']
    # Concurrent creation of compatible projection/evidence cannot change content.
    cursor.execute('SELECT id::text,version FROM campaign_emails WHERE campaign_id=%s ORDER BY id', (campaign_id,))
    email_versions = {r['id']: r['version'] for r in cursor.fetchall()}
    from .platform_settings import settings as platform_settings
    platform_policy,platform_version=platform_settings()
    if policy is not None:platform_policy=policy['platform_policy']
    document = {'platform_policy':platform_policy,'platform_configuration_version':platform_version,'schema_version': 'hooklight.schedule.v1', 'organization_id': principal.organization_id,
        'campaign_id': campaign_id, 'schedule_id': str(uuid5(UUID(principal.organization_id), 'manifest-schedule:' + campaign_id)),
        'version': version + 1, 'selection_id': selection['selection_id'], 'selection_version': selection['version'],
        'selection_hash': selection['content_hash'], 'timezone': platform_policy['timezone'],
        'allowed_start_date': start.isoformat(), 'allowed_end_date': end.isoformat(), 'randomization_seed': payload.randomization_seed,
        'items': rows}
    if policy is not None:
        document['policy_version']='hooklight.campaign.v2'
        document['preferred_window']=list(policy['window'])
        from datetime import time
        document['results_close_at']=(datetime.fromisoformat(rows[-1]['scheduled_at'])+timedelta(hours=platform_policy['results_hours'])).isoformat()
        document['policy_approval_date']=policy['approval_at'].astimezone(LOCAL_TIMEZONE).date().isoformat()
    if payload.first_delivery_at:document['first_delivery_at']=payload.first_delivery_at.isoformat()
    digest = schedule_hash('schedule_preview', {'document': document, 'authority': authority,
        'email_versions': email_versions, 'campaign_window': _json(period)})
    counts = {**_counts(manifest), 'scheduled_deliveries': len(rows)}
    summaries = [{**item, 'scheduled_count': sum(row['email_id'] == item['email_id'] for row in rows)} for item in state['items']]
    return {'model': 'domain_v1', 'campaign_id': campaign_id, 'campaign_name': _campaign(cursor, campaign_id)['name'],
        'schedulable': True, 'usable': True, 'execution_enabled': False, 'delivery_mode': 'planning_only',
        'timezone': SCHEDULE_TIMEZONE, 'expected_version': version, 'preview_hash': digest,
        'schedule_hash': schedule_hash('schedule', document), 'schedule': document, 'items': summaries,
        'counts': counts, 'scheduled_email_count': len(rows), 'persisted_delivery_count': 0,
        'first_email_at': rows[0]['scheduled_at'], 'last_email_at': rows[-1]['scheduled_at'],
        'results_close_at': document.get('results_close_at') or (datetime.fromisoformat(rows[-1]['scheduled_at']) + timedelta(hours=platform_policy['results_hours'])).isoformat(),
        'warnings': ([{'code':'weekly_target','message':w} for w in policy.get('_warnings',[]) ] if policy else []), 'blockers': [], 'deliveries': []}


def preview_manifest_schedule(principal, campaign_id, payload):
    _access_schedule(principal)
    with _organization_cursor(principal) as cursor:
        return _preview(cursor, principal, campaign_id, payload)


def confirm_manifest_schedule(principal, campaign_id, payload, *, _cursor=None):
    _access_schedule(principal, write=True)
    # Explicit B01 request with the scheduling parameters included in its digest.
    command = ScheduleRequest(organization_id=principal.organization_id, campaign_id=campaign_id,
        selection_id=payload.selection_id, selection_hash=payload.selection_hash,
        expected_version=payload.expected_version, idempotency_key=payload.idempotency_key, preview_hash=payload.preview_hash)
    digest = schedule_hash('confirm_schedule', {'command': command.model_dump(mode='json'), 'parameters': payload.model_dump(mode='json',exclude_none=True)})
    with (nullcontext(_cursor) if _cursor is not None else _organization_cursor(principal)) as cursor:
        cursor.execute("SELECT set_config('hooklight.actor_user_id',%s,true)", (principal.user_id,))
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b09:slots:{principal.organization_id}',))
        cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b08:{principal.organization_id}:{campaign_id}',))
        _campaign(cursor, campaign_id)
        cursor.execute('''SELECT actor_user_id::text,request_hash,result FROM campaign_schedule_requests
            WHERE campaign_id=%s AND idempotency_key=%s''', (campaign_id, payload.idempotency_key))
        previous = cursor.fetchone()
        if previous:
            if previous['actor_user_id'] != principal.user_id or previous['request_hash'] != digest:
                raise OperatorRepositoryError('Este intento ya se usó con otros datos.', status_code=409)
            return {**previous['result'], 'replayed': True}
        _all_emails(cursor, campaign_id, lock=True)
        preview = _preview(cursor, principal, campaign_id, payload)
        if preview['preview_hash'] != payload.preview_hash:
            raise OperatorRepositoryError('El preview cambió; revisá selección, contenido, destinatarios y ventana.', status_code=409)
        membership = auth.resolve_session_membership(principal)
        if membership is None or membership.role not in {'platform_admin', 'campaign_manager'}:
            raise OperatorRepositoryError('La autoridad de la sesión ya no está vigente.', status_code=401)
        doc = preview['schedule']
        cursor.execute('UPDATE campaigns SET results_grace_hours=%s,schedule_timezone=%s WHERE id=%s',(doc['platform_policy']['results_hours'],doc['timezone'],campaign_id))
        cursor.execute('''INSERT INTO campaign_manifest_schedules(id,version,organization_id,campaign_id,selection_id,
            selection_version,selection_hash,content_hash,document,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)''',
            (doc['schedule_id'], doc['version'], principal.organization_id, campaign_id, doc['selection_id'],
             doc['selection_version'], doc['selection_hash'], preview['schedule_hash'], json.dumps(doc), principal.user_id))
        for position, row in enumerate(doc['items'], 1):
            cursor.execute('''INSERT INTO campaign_schedule_intentions(schedule_id,schedule_version,organization_id,campaign_id,
                selection_id,selection_version,email_id,intention_id,position,revision_id,artifact_id,participant_id,draft_id,
                sequence_number,scheduled_for,document) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
                (doc['schedule_id'],doc['version'],principal.organization_id,campaign_id,doc['selection_id'],doc['selection_version'],
                 row['email_id'],row['intention_id'],position,row['revision_id'],row['artifact_id'],row['participant_id'],
                 row['draft_id'],row['sequence_number'],row['scheduled_at'],json.dumps(row)))
        from .campaign_controls import settings as detail_settings
        if detail_settings(cursor,campaign_id) is not None:
            cursor.execute('UPDATE campaign_operator_controls SET approved_schedule_hash=%s WHERE campaign_id=%s',(preview['schedule_hash'],campaign_id))
        result = {**preview, 'expected_version': doc['version'], 'replayed': False, 'delivery_mode': 'persisted_planning_only'}
        cursor.execute('''INSERT INTO campaign_schedule_requests(organization_id,campaign_id,idempotency_key,actor_user_id,
            request_hash,schedule_id,schedule_version,result) VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
            (principal.organization_id,campaign_id,payload.idempotency_key,principal.user_id,digest,doc['schedule_id'],doc['version'],json.dumps(result)))
        _audit(cursor, principal, 'confirm_schedule', 'campaign_manifest_schedule', doc['schedule_id'],
            {'campaign_id':campaign_id,'version':doc['version'],'selection_version':doc['selection_version'],'intentions':len(doc['items'])})
        return result


def load_manifest_schedule(principal, campaign_id, *, version=None):
    _access_schedule(principal)
    with _organization_cursor(principal) as cursor:
        campaign = _campaign(cursor, campaign_id)
        cursor.execute('SELECT start_date,end_date FROM campaigns WHERE id=%s',(campaign_id,))
        period=cursor.fetchone()
        authorized_window={'allowed_start_date':period['start_date'].astimezone(LOCAL_TIMEZONE).date().isoformat() if period['start_date'] else None,
            'allowed_end_date':period['end_date'].astimezone(LOCAL_TIMEZONE).date().isoformat() if period['end_date'] else None}
        cursor.execute('SELECT hooklight_requires_manifest_schedule(%s) AS required', (campaign_id,))
        requires_manifest = cursor.fetchone()['required']
        latest = _latest(cursor, campaign_id)
        row = _latest(cursor, campaign_id, version) if version is not None else latest
        if row is None:
            if version is not None:
                raise OperatorRepositoryError('La versión de agenda no existe.', status_code=404)
            return {'model':'domain_v1','authorized_window':authorized_window,'requires_manifest':requires_manifest,'schedule':None,'expected_version':1,'usable':False,'execution_enabled':False,
                'campaign_name':campaign['name'], 'blockers':[], 'items':[]}
        document = row['document']
        if schedule_hash('schedule', document) != row['content_hash']:
            raise OperatorRepositoryError('La agenda no coincide con su evidencia.', status_code=409)
        blockers = []
        state = {'items':[]}
        try:
            _, manifest, state = _snapshot(cursor, campaign_id, ManifestScheduleInput(**{k:document[k] for k in
                ('selection_id','selection_version','selection_hash','allowed_start_date','allowed_end_date','randomization_seed')}, expected_version=latest['version']))
            if datetime.fromisoformat(document['items'][0]['scheduled_at']) <= datetime.now(timezone.utc):
                blockers.append({'reason':'La agenda contiene horarios vencidos; revisá y reprogramá.'})
            cursor.execute('SELECT start_date,end_date FROM campaigns WHERE id=%s', (campaign_id,))
            window = cursor.fetchone()
            if any(not window['start_date'] <= datetime.fromisoformat(i['scheduled_at']) <= window['end_date'] for i in document['items']):
                blockers.append({'reason':'Cambió la ventana de campaña; revisá y reprogramá.'})
        except OperatorRepositoryError as exc:
            if exc.status_code != 409:
                raise
            blockers.append({'reason':str(exc)})
        if row['version'] != latest['version']:
            blockers.append({'reason':'Es una versión histórica de agenda.'})
        return {'model':'domain_v1','authorized_window':authorized_window,'requires_manifest':requires_manifest,'schedule':document,'schedule_hash':row['content_hash'], 'expected_version':latest['version'],
            'usable':not blockers,'blockers':blockers,'items':state['items'],'campaign_name':campaign['name'],
            'counts':{'scheduled_deliveries':len(document['items']),'deliveries_created':0,'sent':0},'execution_enabled':False}
