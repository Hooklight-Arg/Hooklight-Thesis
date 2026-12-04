from .platform_settings import runtime_value
import hashlib
import math
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from .models import (
    CampaignSchedulePreviewRequest,
    CampaignSchedulePreviewResponse,
    CampaignScheduleWarning,
    ScheduledCampaignEmail,
    ScheduleParticipant,
)


SCHEDULE_TIMEZONE = "America/Argentina/Buenos_Aires"
LOCAL_TIMEZONE = ZoneInfo(SCHEDULE_TIMEZONE)
ALLOWED_START_MINUTE = 7 * 60
WORK_START_MINUTE = 9 * 60
WORK_END_MINUTE = 18 * 60
ALLOWED_END_MINUTE = 23 * 60
RESULTS_GRACE_PERIOD = timedelta(hours=72)


def authority_notification_window(kind, start, end, last_sent=None, closed_at=None):
    """Institutional calendar reminders at 09:00 Argentina; never campaign sends."""
    if kind == 'results':
        if last_sent is None or closed_at is None:
            return None, None
        return max(closed_at, last_sent + RESULTS_GRACE_PERIOD), None
    day = (start if kind == 'before_start' else end).astimezone(LOCAL_TIMEZONE).date()
    due = datetime.combine(day - timedelta(days=1), time(9), LOCAL_TIMEZONE)
    expires = datetime.combine(day, time(0), LOCAL_TIMEZONE) if kind == 'before_start' else end
    return due, expires


def build_manifest_schedule(manifest, start, end, seed, *, policy=None):
    """B09: one intention per selected artifact/recipient, using existing time rules.

    The manifest order replaces the old N draft slots. Each recipient can have a
    different number of selected emails. No roster or mutable draft lookup here.
    """
    from .domain_contracts import document_hash
    if policy is not None:
        from .campaign_policy import plan
        entries=[]
        for item in manifest.items:
            artifacts={a.recipient.participant_id:a for a in item.revision.artifacts}
            for recipient in item.recipients.recipients:
                artifact=artifacts[recipient.participant_id]
                entries.append({'email_id':str(item.revision.email_id),'revision_id':str(item.revision.revision_id),
                    'revision_hash':item.approval.revision_hash,'approval_id':str(item.approval.approval_id),
                    'recipient_set_id':str(item.recipients.recipient_set_id),'recipient_set_version':item.recipients.version,
                    'recipient_set_hash':document_hash('recipient_set',item.recipients),
                    'artifact_id':str(artifact.artifact_id),'artifact_hash':document_hash('artifact',artifact),
                    'participant_id':str(recipient.participant_id),'recipient_type':recipient.recipient_type,
                    'frequency_key':policy['frequency_keys'].get(str(recipient.participant_id),str(recipient.participant_id)),
                    'brand':policy['brands'][str(artifact.artifact_id)]})
        rows,warnings=plan(entries,start,end,policy['approval_at'],window=policy['window'],seed=seed,
            now=policy['now'],history=policy['history'],occupied=policy.get('occupied',()),config=policy.get('platform_policy'))
        policy['_warnings']=warnings
        for row in rows:
            row['intention_id']=str(uuid5(manifest.selection_id,f"intention:{manifest.version}:{row['email_id']}:{row['participant_id']}:{start}:{end}:{seed}"))
        return rows
    by_recipient = defaultdict(list)
    for item in manifest.items:
        artifacts = {a.recipient.participant_id: a for a in item.revision.artifacts}
        for recipient in item.recipients.recipients:
            by_recipient[str(recipient.participant_id)].append((item, recipient, artifacts[recipient.participant_id]))
    dates = _date_range(start, end)
    if not dates or len(dates) < max(map(len, by_recipient.values())):
        raise ValueError('El período necesita un día por correo seleccionado para cada destinatario.')
    daily = defaultdict(list)
    for pid, entries in sorted(by_recipient.items()):
        r = entries[0][1]
        participant = ScheduleParticipant(participant_id=pid, email=r.address,
            recipient_type=r.recipient_type, recipient_label=r.shared_mailbox_label)
        chosen = _participant_days(participant, dates, len(entries), manifest.campaign_id, seed)
        for sequence, (day, entry) in enumerate(zip(chosen, entries), 1):
            daily[day].append((sequence, entry))
    rows = []
    used = defaultdict(set)
    for day, entries in sorted(daily.items()):
        rng = random.Random(_stable_seed(manifest.campaign_id, seed, day.isoformat(), 'times'))
        rng.shuffle(entries)
        slots = _daily_slots(len(entries), rng)
        for sequence, (item, recipient, artifact) in entries:
            index = next((i for i, minute in enumerate(slots) if minute not in used[recipient.participant_id]), 0)
            minute = slots.pop(index)
            used[recipient.participant_id].add(minute)
            at = datetime.combine(day, time(minute // 60, minute % 60, rng.randrange(60)), LOCAL_TIMEZONE)
            rows.append({'intention_id': str(uuid5(manifest.selection_id,
                    f'intention:{manifest.version}:{item.revision.email_id}:{recipient.participant_id}')),
                'email_id': str(item.revision.email_id), 'revision_id': str(item.revision.revision_id),
                'revision_hash': item.approval.revision_hash, 'approval_id': str(item.approval.approval_id),
                'recipient_set_id': str(item.recipients.recipient_set_id), 'recipient_set_version': item.recipients.version,
                'recipient_set_hash': document_hash('recipient_set', item.recipients),
                'artifact_id': str(artifact.artifact_id), 'artifact_hash': document_hash('artifact', artifact),
                'participant_id': str(recipient.participant_id), 'sequence_number': sequence,
                'scheduled_at': at.isoformat(), 'local_date': day.isoformat(),
                'is_working_hours': WORK_START_MINUTE <= minute < WORK_END_MINUTE, 'status': 'planned'})
    return sorted(rows, key=lambda row: (row['scheduled_at'], row['intention_id']))


def _quick_local_preview(payload: CampaignSchedulePreviewRequest) -> CampaignSchedulePreviewResponse:
    import os
    from .runtime_config import is_local_safe_mode
    from .platform_settings import settings
    config=settings()[0]
    start = datetime.now(LOCAL_TIMEZONE).replace(second=0, microsecond=0) + timedelta(minutes=2)
    end = start + timedelta(minutes=len(payload.participants) - 1)
    permitted = (is_local_safe_mode() and runtime_value('HOOKLIGHT_EMAIL_TRANSPORT') == 'mailpit'
        and payload.emails_per_participant == 1 and len(payload.participants) <= 10
        and payload.allowed_start_date <= start.date() <= end.date() <= payload.allowed_end_date
        and time.fromisoformat(config['allowed_start'])<=start.time().replace(tzinfo=None)
        and end.time().replace(tzinfo=None)<time.fromisoformat(config['allowed_end']) and start.date() == end.date())
    deliveries = []
    if permitted:
        for index, participant in enumerate(sorted(payload.participants, key=_participant_key)):
            at = start + timedelta(minutes=index)
            deliveries.append(ScheduledCampaignEmail(delivery_id=_delivery_key(payload.campaign_id, participant, 1),
                participant_id=participant.participant_id, participant_email=participant.email,
                recipient_type=participant.recipient_type, recipient_label=participant.recipient_label,
                sequence_number=1, scheduled_at=at,local_date=at.date(),is_working_hours=9 <= at.hour < 18))
    message = ('Demostración LOCAL: una captura por destinatario, a partir de los próximos dos minutos. Requiere activación humana.' if permitted
        else 'La demostración rápida exige local_safe/Mailpit, un correo por destinatario, máximo 10 destinatarios y autorización vigente hoy entre 07:00 y 23:00.')
    return CampaignSchedulePreviewResponse(campaign_id=payload.campaign_id, schedulable=permitted,
        timezone=SCHEDULE_TIMEZONE, participants_count=len(payload.participants),emails_per_participant=payload.emails_per_participant,
        scheduled_email_count=len(deliveries),minimum_end_date=start.date(),first_email_at=start if permitted else None,
        last_email_at=end if permitted else None,results_close_at=end+timedelta(hours=config['results_hours']) if permitted else None,
        tracking_mode='24x7_until_results_close',warnings=[_warning('local_quick_demo',message)],deliveries=deliveries)


def _stable_seed(*parts: object) -> int:
    material = "|".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(material).digest()[:8], "big")


def _participant_key(participant: ScheduleParticipant) -> str:
    return f"{participant.participant_id.strip()}|{str(participant.email).strip().lower()}"


def _delivery_key(campaign_id: str, participant: ScheduleParticipant, sequence_number: int) -> str:
    identity = f"{campaign_id}|{_participant_key(participant)}|{sequence_number}"
    return str(uuid5(NAMESPACE_URL, f"hooklight-delivery:{identity}"))


def _date_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def _participant_days(
    participant: ScheduleParticipant,
    dates: list[date],
    emails_per_participant: int,
    campaign_id: str,
    randomization_seed: str,
) -> list[date]:
    rng = random.Random(_stable_seed(campaign_id, randomization_seed, _participant_key(participant), "days"))
    selected: list[date] = []
    total_days = len(dates)

    # Each email is placed in a separate chronological band. This guarantees
    # different local days while still varying dates among participants.
    for sequence_index in range(emails_per_participant):
        band_start = math.floor(sequence_index * total_days / emails_per_participant)
        band_end = math.floor((sequence_index + 1) * total_days / emails_per_participant) - 1
        selected.append(dates[rng.randint(band_start, band_end)])
    from .platform_settings import settings
    from .campaign_policy import holiday
    config=settings()[0];by_day=defaultdict(int);by_week=defaultdict(int);selected=[]
    candidates=[d for d in dates if d.weekday()<5 and not holiday(d,config)]
    rng.shuffle(candidates)
    shared=participant.recipient_type=='shared_mailbox'
    for _ in range(emails_per_participant):
        available=[d for d in candidates if shared or (by_day[d]<config['daily_max'] and by_week[d.isocalendar()[:2]]<config['weekly_max'])]
        if not available:raise ValueError('El período no tiene capacidad para la frecuencia y los feriados configurados.')
        day=min(available,key=lambda d:(by_week[d.isocalendar()[:2]],by_day[d]))
        selected.append(day);by_day[day]+=1;by_week[day.isocalendar()[:2]]+=1
    return sorted(selected)


def _daily_slots(delivery_count: int, rng: random.Random) -> list[int]:
    from .platform_settings import settings
    config=settings()[0]
    minute=lambda v:time.fromisoformat(v).hour*60+time.fromisoformat(v).minute
    allowed_start,work_start,work_end,allowed_end=map(minute,[config['allowed_start'],config['work_start'],config['work_end'],config['allowed_end']])
    work_slots = list(range(work_start, work_end))
    edge_slots = list(range(allowed_start, work_start)) + list(
        range(work_end, allowed_end)
    )
    total_capacity = len(work_slots) + len(edge_slots)
    if delivery_count > total_capacity:
        raise ValueError("daily_capacity_exceeded")

    desired_work = round(delivery_count * 0.85)
    if delivery_count >= 4:
        desired_work = min(desired_work, delivery_count - 1)
    work_count = min(len(work_slots), max(delivery_count - len(edge_slots), desired_work))
    edge_count = delivery_count - work_count

    slots = rng.sample(work_slots, work_count) + rng.sample(edge_slots, edge_count)
    rng.shuffle(slots)
    return slots


def _warning(code: str, message: str) -> CampaignScheduleWarning:
    return CampaignScheduleWarning(code=code, message=message)


def _build_campaign_schedule_preview(payload: CampaignSchedulePreviewRequest) -> CampaignSchedulePreviewResponse:
    if payload.local_quick_demo:
        return _quick_local_preview(payload)
    from .platform_settings import settings
    config=settings()[0]
    dates = _date_range(payload.allowed_start_date, payload.allowed_end_date)
    minimum_end_date = payload.allowed_start_date + timedelta(days=payload.emails_per_participant - 1)

    if len(dates) < payload.emails_per_participant:
        return CampaignSchedulePreviewResponse(
            campaign_id=payload.campaign_id,
            schedulable=False,
            execution_enabled=False,
            delivery_mode="preview_only",
            timezone=SCHEDULE_TIMEZONE,
            participants_count=len(payload.participants),
            emails_per_participant=payload.emails_per_participant,
            scheduled_email_count=0,
            minimum_end_date=minimum_end_date,
            tracking_mode="24x7_until_results_close",
            warnings=[
                _warning(
                    "window_too_short",
                    (
                        f"El rango necesita al menos {payload.emails_per_participant} dias inclusivos para "
                        "respetar un maximo de un correo diario por participante."
                    ),
                )
            ],
            deliveries=[],
        )

    participants = sorted(payload.participants, key=_participant_key)
    by_date: dict[date, list[tuple[ScheduleParticipant, int]]] = defaultdict(list)
    for participant in participants:
        selected_dates = _participant_days(
            participant,
            dates,
            payload.emails_per_participant,
            payload.campaign_id,
            payload.randomization_seed,
        )
        for sequence_number, local_date in enumerate(selected_dates, start=1):
            by_date[local_date].append((participant, sequence_number))

    overloaded_dates = [local_date for local_date, rows in by_date.items() if len(rows) > 960]
    if overloaded_dates:
        return CampaignSchedulePreviewResponse(
            campaign_id=payload.campaign_id,
            schedulable=False,
            execution_enabled=False,
            delivery_mode="preview_only",
            timezone=SCHEDULE_TIMEZONE,
            participants_count=len(participants),
            emails_per_participant=payload.emails_per_participant,
            scheduled_email_count=0,
            minimum_end_date=minimum_end_date,
            tracking_mode="24x7_until_results_close",
            warnings=[
                _warning(
                    "daily_capacity_exceeded",
                    (
                        "El rango concentra mas de 960 entregas en al menos un dia. "
                        "Amplie las fechas para mantener como maximo una entrega por minuto."
                    ),
                )
            ],
            deliveries=[],
        )

    used_minutes_by_participant: dict[str, set[int]] = defaultdict(set)
    deliveries: list[ScheduledCampaignEmail] = []
    for local_date in sorted(by_date):
        daily_rows = list(by_date[local_date])
        rng = random.Random(
            _stable_seed(payload.campaign_id, payload.randomization_seed, local_date.isoformat(), "times")
        )
        rng.shuffle(daily_rows)
        available_slots = _daily_slots(len(daily_rows), rng)

        for participant, sequence_number in daily_rows:
            participant_key = _participant_key(participant)
            slot_index = next(
                (
                    index
                    for index, minute_of_day in enumerate(available_slots)
                    if minute_of_day not in used_minutes_by_participant[participant_key]
                ),
                0,
            )
            minute_of_day = available_slots.pop(slot_index)
            used_minutes_by_participant[participant_key].add(minute_of_day)
            scheduled_at = datetime.combine(
                local_date,
                time(hour=minute_of_day // 60, minute=minute_of_day % 60, second=rng.randrange(60)),
                tzinfo=LOCAL_TIMEZONE,
            )
            deliveries.append(
                ScheduledCampaignEmail(
                    delivery_id=_delivery_key(payload.campaign_id, participant, sequence_number),
                    participant_id=participant.participant_id,
                    participant_email=participant.email,
                    recipient_type=participant.recipient_type,
                    recipient_label=participant.recipient_label,
                    sequence_number=sequence_number,
                    scheduled_at=scheduled_at,
                    local_date=local_date,
                    is_working_hours=time.fromisoformat(config['work_start'])<=scheduled_at.time().replace(tzinfo=None)<time.fromisoformat(config['work_end']),
                    status="planned",
                )
            )

    deliveries.sort(key=lambda delivery: (delivery.scheduled_at, delivery.delivery_id))
    first_email_at = deliveries[0].scheduled_at
    last_email_at = deliveries[-1].scheduled_at
    from .platform_settings import value
    results_close_at = last_email_at + timedelta(hours=value('results_hours'))
    return CampaignSchedulePreviewResponse(
        campaign_id=payload.campaign_id,
        schedulable=True,
        execution_enabled=False,
        delivery_mode="preview_only",
        timezone=SCHEDULE_TIMEZONE,
        participants_count=len(participants),
        emails_per_participant=payload.emails_per_participant,
        scheduled_email_count=len(deliveries),
        minimum_end_date=minimum_end_date,
        first_email_at=first_email_at,
        last_email_at=last_email_at,
        results_close_at=results_close_at,
        tracking_mode="24x7_until_results_close",
        warnings=[],
        deliveries=deliveries,
    )

def build_campaign_schedule_preview(payload):
    try:return _build_campaign_schedule_preview(payload)
    except ValueError as exc:
        return CampaignSchedulePreviewResponse(campaign_id=payload.campaign_id,schedulable=False,timezone=SCHEDULE_TIMEZONE,
            participants_count=len(payload.participants),emails_per_participant=payload.emails_per_participant,
            scheduled_email_count=0,minimum_end_date=payload.allowed_start_date,tracking_mode='24x7_until_results_close',
            warnings=[_warning('configured_policy',str(exc))],deliveries=[])
