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
    return selected


def _daily_slots(delivery_count: int, rng: random.Random) -> list[int]:
    work_slots = list(range(WORK_START_MINUTE, WORK_END_MINUTE))
    edge_slots = list(range(ALLOWED_START_MINUTE, WORK_START_MINUTE)) + list(
        range(WORK_END_MINUTE, ALLOWED_END_MINUTE)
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


def build_campaign_schedule_preview(payload: CampaignSchedulePreviewRequest) -> CampaignSchedulePreviewResponse:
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
                    is_working_hours=WORK_START_MINUTE <= minute_of_day < WORK_END_MINUTE,
                    status="planned",
                )
            )

    deliveries.sort(key=lambda delivery: (delivery.scheduled_at, delivery.delivery_id))
    first_email_at = deliveries[0].scheduled_at
    last_email_at = deliveries[-1].scheduled_at
    results_close_at = last_email_at + RESULTS_GRACE_PERIOD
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
