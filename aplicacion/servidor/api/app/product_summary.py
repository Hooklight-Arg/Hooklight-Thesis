"""Administrative product reads: one date/origin scope for summaries and drilldowns.

Dates are inclusive Buenos Aires calendar dates. Quotas describe the current
rolling plan window, independently of the selected reporting period.
"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .academy_repository import learning_subject_hash
from .subscriber_usage import MINIMUM_SAMPLE, load_subscriber_usage
from .verify_repository import content_hash

ZONE = ZoneInfo('America/Argentina/Buenos_Aires')
PRODUCTS = {'guard', 'verify', 'academy'}


def period_bounds(period='30', start=None, end=None, today=None):
    today = today or datetime.now(ZONE).date()
    if period == 'custom':
        if not start or not end:
            raise HTTPException(422, 'Indicá las fechas desde y hasta.')
        try:
            start, end = date.fromisoformat(str(start)), date.fromisoformat(str(end))
        except ValueError:
            raise HTTPException(422, 'Ingresá fechas válidas.')
    elif period in {'today', '7', '30', '90'}:
        end = today
        start = end - timedelta(days=int(period) - 1 if period != 'today' else 0)
    elif period == 'month':
        start, end = today.replace(day=1), today
    elif period == 'previous_month':
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
    else:
        raise HTTPException(422, 'Elegí un período válido.')
    if end < start or end > today:
        raise HTTPException(422, 'El rango debe estar ordenado y no incluir fechas futuras.')
    anniversary = start.replace(year=start.year + 1, day=min(start.day, monthrange(start.year + 1, start.month)[1]))
    if end >= anniversary:
        raise HTTPException(422, 'El rango debe estar ordenado, sin fechas futuras y abarcar como máximo un año.')
    return start, end


def _stamp(day):
    return datetime.combine(day, time.min, ZONE)


def _sources(product, rows):
    companies = {str(r['organization_id']): r for r in rows if r['kind'] == 'company'}
    people = {str(r['id']): r for r in rows if r['kind'] == 'person'}
    if product == 'guard':
        return [('email_ai_analyses', 'organization_id', companies, 'created_at', 'reasons'),
                ('personal_guard_analyses', 'subscriber_id', people, 'created_at', "coalesce(analysis_details->'reasons','[]'::jsonb)")]
    if product == 'verify':
        return [('verify_consultations', 'visitor_hash', {content_hash('subscriber', str(r['id'])): r for r in rows},
                 'created_at', "coalesce(analysis_details->'reasons','[]'::jsonb)")]
    # The identity is kept inside the server. No learner hashes leave this read.
    return [('academy_organization_progress', 'organization_id', companies, 'completed_at', None),
            ('academy_personal_progress', 'learner_hash', {}, 'completed_at', None)]


def load_summary(c, product, *, period='30', start=None, end=None, origin='', organization=None,
                 view='', page=0, today=None):
    if product not in PRODUCTS:
        raise HTTPException(404, 'Producto no disponible.')
    if origin not in {'', 'direct', 'partner'} and not origin.startswith('name:'):
        raise HTTPException(422, 'Origen inválido.')
    start, end = period_bounds(period, start, end, today)
    days = (end - start).days + 1
    try:
        previous_start = start - timedelta(days=days)
    except OverflowError:
        raise HTTPException(422, 'El rango está fuera de las fechas admitidas.')
    until = _stamp(end + timedelta(days=1))
    projection = load_subscriber_usage(c, 30)
    eligible = [r for r in projection['subscribers'] if r['active'] and r['kind'] != 'partner' and product in r['products']]
    choices = [{'id': r['organization_id'], 'name': r['name']} for r in eligible if r['organization_id']]
    partners = sorted({name for r in eligible for name in r['partner_names']})
    rows = [r for r in eligible if (not organization or str(r['organization_id']) == str(organization)) and
            (not origin or (origin == 'direct' and not r['partner_names']) or
             (origin == 'partner' and r['partner_names']) or
             (origin.startswith('name:') and origin[5:] in r['partner_names']))]
    if organization and not any(str(r['id']) == str(organization) for r in choices):
        raise HTTPException(404, 'La organización no está disponible para este producto.')
    for r in rows:
        r.update(product_total=0, previous_total=0, product_last_use=None, product_people=0,
                 previous_people=0, previous_attempts=0, product_attempts=0,
                 sample_insufficient=False, previous_sample_insufficient=False, product_attention=0)
    sources = _sources(product, rows)
    if product == 'academy':
        identities = c.execute('SELECT id,user_id FROM entitlement_subscribers WHERE kind=\'person\'').fetchall()
        by_id = {str(r['id']): r for r in rows if r['kind'] == 'person'}
        sources[-1] = (*sources[-1][:2], {learning_subject_hash(str(i['user_id'])): by_id[str(i['id'])]
                          for i in identities if str(i['id']) in by_id}, *sources[-1][3:])
    daily = { (start + timedelta(days=i)).isoformat(): {'direct': 0, 'partner': 0} for i in range(days)}
    source_scopes = []
    for table, key, mapping, timestamp, reasons in sources:
        if not mapping:
            continue
        cast = 'uuid' if key in {'organization_id', 'subscriber_id'} else 'text'
        scope = f'{key}=ANY(%s::{cast}[])'
        ids = list(mapping)
        last_column = 'last_attempt_at' if product == 'academy' else timestamp
        for item in c.execute(f'SELECT {key} AS key,max({last_column}) AS latest FROM {table} WHERE {scope} GROUP BY 1', (ids,)):
            mapping[str(item['key'])]['product_last_use'] = item['latest']
        allowed_ids = ids
        previous_allowed = set(ids)
        if product == 'academy':
            allowed_ids = []
            previous_allowed = set()
            for beginning, ending, previous in ((start, end + timedelta(days=1), False), (previous_start, start, True)):
                for item in c.execute(f'''SELECT {key} AS key,count(DISTINCT {'learning_subject_hash' if key == 'organization_id' else 'learner_hash'}) AS people,
                    sum(attempts) AS attempts
                    FROM {table} WHERE {scope} AND ((last_attempt_at >= %s AND last_attempt_at < %s)
                      OR (completed_at >= %s AND completed_at < %s)
                      OR (first_attempt_at >= %s AND first_attempt_at < %s)) GROUP BY 1''',
                    (ids, _stamp(beginning), _stamp(ending), _stamp(beginning), _stamp(ending), _stamp(beginning), _stamp(ending))):
                    row = mapping[str(item['key'])]
                    if key == 'organization_id' and item['people'] < MINIMUM_SAMPLE:
                        row['previous_sample_insufficient' if previous else 'sample_insufficient'] = True
                        continue
                    row['previous_people' if previous else 'product_people'] = item['people']
                    row['previous_attempts' if previous else 'product_attempts'] = item['attempts']
                    if previous:
                        previous_allowed.add(str(item['key']))
                    else:
                        allowed_ids.append(str(item['key']))
        measurement_ids = sorted(set(allowed_ids) | previous_allowed)
        if not measurement_ids:
            continue
        # Academy uses the selected period's organizational cohort for both
        # totals and daily counts. Reapplying a threshold to each individual day
        # would silently discard completions and distort the finalization rate.
        params = (measurement_ids, _stamp(previous_start), until)
        for item in c.execute(f'''SELECT {key} AS key,({timestamp} AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
                    count(*) AS total FROM {table} WHERE {scope} AND {timestamp} >= %s AND {timestamp} < %s
                    GROUP BY 1,2''', params):
            row = mapping[str(item['key'])]
            group = 'partner' if row['partner_names'] else 'direct'
            if start <= item['day'] <= end and str(item['key']) in allowed_ids:
                row['product_total'] += item['total']
                daily[item['day'].isoformat()][group] += item['total']
            elif item['day'] < start and str(item['key']) in previous_allowed:
                row['previous_total'] += item['total']
        source_scopes.append((table, key, mapping, allowed_ids, timestamp, reasons, scope))
    for r in rows:
        r['usage'][product] = None if r['sample_insufficient'] else r['product_total']
        r['product_attention'] = (1 if r['quota_level'] == 'full' else 2 if r['quota_level'] == 'near' else 0) if product == 'verify' else 0
        if not r['product_attention'] and not r['sample_insufficient'] and not r['product_total'] and not r['product_people']:
            r['product_attention'] = 3
        if product == 'academy' and r['product_attempts'] and r['product_total'] / r['product_attempts'] < 0.5:
            r['product_attention'] = 4
        if product == 'academy':
            r['academy_active'] = r['product_people']
            r['academy_percent'] = round(r['product_total'] / r['product_attempts'] * 100, 1) if r['product_attempts'] else None
        r['last_use'] = r['product_last_use']
    current_total = sum(r['product_total'] for r in rows)
    previous_total = sum(r['previous_total'] for r in rows)
    active = [r for r in rows if r['product_total'] or r['product_people']]
    attention = sorted([r for r in rows if r['product_attention']], key=lambda r: (r['product_attention'], r['name']))
    people = sum(r['product_people'] for r in rows)
    attempts = sum(r['product_attempts'] for r in rows)
    previous_attempts = sum(r['previous_attempts'] for r in rows)
    result = dict(product=product, start=start, end=end, days=days, organizations=choices, partners=partners,
                  daily=[dict(date=day, **values, total=sum(values.values())) for day, values in daily.items()],
                  total=current_total, previous_total=previous_total,
                  change_percent=round((current_total - previous_total) / previous_total * 100, 1) if previous_total else None,
                  active=len(active), previous_active=sum(bool(r['previous_total'] or r['previous_people']) for r in rows),
                  attention=attention, subscribers=rows, ranking=sorted([r for r in active if product != 'academy' or r['organization_id']], key=lambda r: (-r['product_total'], r['name']))[:5],
                  people=people, attempts=attempts, completed_percent=round(current_total / attempts * 100, 1) if attempts else None,
                  previous_people=sum(r['previous_people'] for r in rows), previous_attempts=previous_attempts,
                  previous_completed_percent=round(previous_total / previous_attempts * 100, 1) if previous_attempts else None,
                  minimum_sample=MINIMUM_SAMPLE)
    if view not in {'', 'records', 'people', 'completed', 'attention', 'attempts', 'rate'}:
        raise HTTPException(422, 'Vista inválida.')
    if view:
        # All event drilldowns are bounded and paginated; no message contents.
        entries = []
        total_records = 0
        for table, key, mapping, ids, timestamp, reasons, scope in source_scopes:
            if product == 'academy':
                # Never expose individual organizational learners, even in drilldowns.
                continue
            total_records += c.execute(f'SELECT count(*) AS n FROM {table} WHERE {scope} AND {timestamp}>=%s AND {timestamp}<%s',
                                       (ids, _stamp(start), until)).fetchone()['n']
            for item in c.execute(f'''SELECT id,{key} AS key,{timestamp} AS created_at,risk_level,risk_score,{reasons} AS reasons
                        FROM {table} WHERE {scope} AND {timestamp}>=%s AND {timestamp}<%s
                        ORDER BY {timestamp} DESC,id DESC LIMIT %s''', (ids, _stamp(start), until, (page + 1) * 50)):
                item['subscriber_name'] = mapping[str(item.pop('key'))]['name']
                entries.append(item)
        entries.sort(key=lambda item: (item['created_at'], str(item['id'])), reverse=True)
        result['records'] = entries[page * 50:(page + 1) * 50]
        result['record_count'] = total_records
        result['page'] = page
    return result
