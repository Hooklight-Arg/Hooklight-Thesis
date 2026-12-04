"""Deterministic local windows and historical timestamps for demo v3."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


LOCAL = ZoneInfo('America/Argentina/Buenos_Aires')
DAY = timedelta(days=1)


def weekdays(start, count, *, step=DAY):
    days = []
    while len(days) < count:
        if start.weekday() < 5:
            days.append(start)
        start += step
    return days


def local_at(day, hour):
    return datetime.combine(day, time(hour), LOCAL)


def campaign_days(key, state, installed):
    if state == 'completed':
        monday = date(2026, 9, 7) if key == 'defensa-clinica-baseline' else date(2026, 10, 19)
        return weekdays(monday, 5)
    if state == 'running':
        before = weekdays(installed - DAY, 2, step=-DAY)
        after = weekdays(installed + DAY, 3)
        return [*reversed(before), *after]
    offset = 7 if state == 'scheduled' else 14 if key.endswith('-aprobacion') else 21
    return weekdays(installed + offset * DAY, 5)


def delivery_times(deliveries, days, state, start_minute):
    """Interleave recipients through the week and use distinct office-hour slots."""
    groups = (('sent', days[:2]), ('planned', days[2:])) if state == 'running' else ((None, days),)
    for status, eligible in groups:
        ordered = [row for row in deliveries if status is None or row['status'] == status]
        for index, row in enumerate(ordered):
            day = eligible[index % len(eligible)]
            # Each campaign sharing an organization/week has its own hour.
            minute = start_minute + 2 * (index // len(eligible))
            at = local_at(day, 0) + timedelta(minutes=minute)
            yield row, at
