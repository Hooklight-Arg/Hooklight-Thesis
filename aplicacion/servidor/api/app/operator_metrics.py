"""Operator dashboard: aggregate-only, canonical cohort, authorized tenant reads."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .auth import require_operator_read_access
from .campaign_metrics import metric_percent
from .canonical_reads import read_cursor
from .metric_cohort import cohort_sql, parameters
from .operator_repository import OperatorRepositoryError

router = APIRouter(prefix='/v1/operator/metrics', tags=['operator-metrics'])
ALL = '__all'
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def rates(sent=0, opened=0, clicked=0, **other):
    """All visualizations consume these same integer bases and canonical ratios."""
    return dict(sent=int(sent), opened=int(opened), clicked=int(clicked), sent_percent=100 if sent else None,
                open_percent=metric_percent(opened, sent), click_percent=metric_percent(clicked, sent),
                effectiveness_percent=metric_percent(clicked, opened), **other)


def sum_rates(items):
    return rates(*(sum(item[k] for item in items) for k in ('sent', 'opened', 'clicked')))


def private_segments(rows):
    """Apply report threshold and complementary suppression before API serialization."""
    from .report_privacy import redact_area_results
    original = {row['name']: row for row in rows}
    projected = redact_area_results(dict(label=row['name'], sent_users=row.get('people', row['sent']), click_users=0)
                                    for row in rows)
    result = []
    for row in projected:
        reason = row.get('unavailable_reason')
        if reason:
            result.append(dict(name=row['label'], unavailable_reason=reason,
                **{key: None for key in ('sent', 'opened', 'clicked', 'sent_percent', 'open_percent',
                                         'click_percent', 'effectiveness_percent')}))
        else:
            result.append(original[row['label']])
    return result


def bounds(period='90', start=None, end=None, now=None):
    now = now or datetime.now(timezone.utc)
    for value in (start, end):
        if value is not None and value.utcoffset() is None:
            raise OperatorRepositoryError('Indicá fecha y hora con zona horaria.', status_code=422)
    end = min(end, now) if end else now
    start = start if start else EPOCH if period == 'full' else end - timedelta(days=90)
    if start > end:
        raise OperatorRepositoryError('El inicio debe ser anterior al fin.', status_code=422)
    return start, end


def query_filters(scope: Literal['global', 'organization'] = 'organization',
                  organization_id: UUID | None = None, site_id: UUID | None = None,
                  recipient_type: Literal['individual', 'shared_mailbox', 'all'] = 'all',
                  area: str | None = Query(None, min_length=1, max_length=240),
                  campaign_id: str | None = Query(None, min_length=1, max_length=240),
                  period: Literal['90', 'full', 'custom'] = '90',
                  start: datetime | None = Query(None, alias='from'),
                  end: datetime | None = Query(None, alias='to')):
    if period == 'custom' and (start is None or end is None):
        raise HTTPException(422, 'El rango personalizado requiere ambas fechas.')
    return dict(scope=scope, organization_id=str(organization_id) if organization_id else None,
                site_id=str(site_id) if site_id else None, recipient_type=recipient_type,
                area=area, campaign_id=campaign_id, period=period, start=start, end=end)


# Only fixed expressions are composed. All client values are driver parameters.
# Distinct identity includes campaign for cross-campaign exposure counts.
COUNTS = '''count(DISTINCT CASE WHEN nullif(recipient_key,'') IS NOT NULL THEN ROW(campaign_id,recipient_key) END) AS sent,
 count(DISTINCT CASE WHEN nullif(recipient_key,'') IS NOT NULL THEN ROW(campaign_id,recipient_key) END) FILTER(WHERE opened) AS opened,
 count(DISTINCT CASE WHEN nullif(recipient_key,'') IS NOT NULL THEN ROW(campaign_id,recipient_key) END) FILTER(WHERE clicked) AS clicked,
 count(DISTINCT CASE WHEN nullif(recipient_key,'') IS NOT NULL THEN ROW(campaign_id,recipient_key) END) FILTER(WHERE opened AND NOT pixel_opened) AS inferred,
 count(*) FILTER(WHERE nullif(recipient_key,'') IS NULL) AS missing_identity,
 count(DISTINCT participant_id) FILTER(WHERE recipient_type='individual' AND nullif(recipient_key,'') IS NOT NULL) AS people'''
GROUPS = [('campaign', 'campaign_id'), ('site', "COALESCE(site_id,'unassigned')"),
          ('area', 'area'), ('age', 'age_band'), ('type', "COALESCE(recipient_type,'unknown')"), ('total', "'all'")]


def aggregate_sql():
    return cohort_sql() + '\n' + '\nUNION ALL\n'.join(
        f"SELECT '{kind}' AS kind,{expression} AS key,{COUNTS} FROM flags"
        + (f' GROUP BY {expression}' if kind != 'total' else '')
        for kind, expression in GROUPS)


def _matches(row, filters, omit=None):
    return all(key == omit or not filters.get(key) or str(row.get(key)) == filters[key]
               for key in ('organization_id', 'site_id', 'recipient_type', 'area', 'campaign_id'))


def facets(dimensions, organizations, filters, fixed_organization=False):
    specs = [('organization_id', 'Organización', {o['id']: o['name'] for o in organizations}),
             ('site_id', 'Sede', {}), ('recipient_type', 'Tipo de destinatario',
              {'individual': 'Individuales', 'shared_mailbox': 'Casillas', 'unknown': 'Tipo sin informar'}),
             ('area', 'Área', {}), ('campaign_id', 'Campaña', {})]
    result = {}
    for key, label, names in specs:
        values = {}
        for row in dimensions:
            if _matches(row, filters, key) and row.get(key):
                value = str(row[key])
                if key == 'recipient_type' and value not in {'individual', 'shared_mailbox'}:
                    continue
                name = names.get(value) or row.get({'site_id': 'site_name', 'campaign_id': 'campaign_name'}.get(key, '')) or value
                if key == 'site_id' and not filters.get('organization_id'):
                    name = row['organization_name'] + ' · ' + name
                values[value] = name
        # The organization catalog is itself an authorized real option, even without campaigns.
        if key == 'organization_id' and not any(filters.get(k) for k in ('site_id', 'recipient_type', 'area', 'campaign_id')):
            values.update(names)
        result[key] = dict(label=label, visible=len(values) >= 2 and not (key == 'organization_id' and fixed_organization),
                           items=[{'value': k, 'label': v} for k, v in sorted(values.items(), key=lambda x: x[1].casefold())])
    return result


def _tenant(cur, organization_id):
    # Called only for organizations admitted by the outer authorized inventory.
    cur.execute("SELECT set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_id',%s,true)",
                (organization_id,))


def load_dashboard(principal, *, scope='organization', organization_id=None, site_id=None,
                   recipient_type='all', area=None, campaign_id=None, period='90', start=None, end=None,
                   details=False, cursor_context=None, portfolio=None):
    if scope == 'organization' and organization_id and organization_id != principal.organization_id:
        raise OperatorRepositoryError('Organización fuera del contexto autorizado.', status_code=403)
    if scope == 'organization':
        organization_id = principal.organization_id
    start, end = bounds(period, start, end)
    if portfolio is not None:
        # Partner results use whole campaigns; changing the selected range
        # can include or exclude a campaign but cannot split its population.
        period_start, period_end = start, end
    filters = dict(organization_id=organization_id, site_id=site_id,
                   recipient_type=None if recipient_type == 'all' else recipient_type,
                   area=area, campaign_id=campaign_id)
    campaigns, sites, dimensions, grouped, diagnostics = [], [], [], [], []
    available_ids = {'site_id': set(), 'campaign_id': set()}
    with (cursor_context() if portfolio is not None else read_cursor(principal, scope)) as cur:
        cur.execute("SET LOCAL statement_timeout='15s'")
        if portfolio is None:
            cur.execute('''SELECT o.id::text,o.name FROM organizations o
            LEFT JOIN organization_classifications m ON m.organization_id=o.id
            WHERE m.deleted_at IS NULL AND m.purged_at IS NULL ORDER BY o.name LIMIT 1001''')
            organizations = cur.fetchall()
        else:
            organizations = portfolio(cur)
        if len(organizations) > 1000:
            raise OperatorRepositoryError('Acotá la consulta a una organización.', status_code=422)
        if organization_id and not any(o['id'] == organization_id for o in organizations):
            raise OperatorRepositoryError('Organización no disponible.', status_code=404)
        for org in organizations:
            oid = org['id']
            _tenant(cur, oid)
            unfiltered = parameters(start, end, organization=oid)
            cur.execute(cohort_sql() + ''' SELECT DISTINCT c.id AS campaign_id,c.name AS campaign_name,
                d.site_id,d.site_name,d.recipient_type,d.area FROM cs c LEFT JOIN ds d ON d.campaign_id=c.id
                LIMIT 10001''', unfiltered)
            dims = cur.fetchall()
            if len(dims) > 10000:
                raise OperatorRepositoryError('Demasiadas opciones; acotá el período.', status_code=422)
            dimensions.extend({**r, 'organization_id': oid, 'organization_name': org['name']} for r in dims)
            cur.execute('''SELECT id::text,name,lat,lon,coordinates_precision FROM organization_sites_geo
                WHERE organization_id=%s::uuid ORDER BY name''', (oid,))
            catalog = [dict(r, organization_id=oid, organization_name=org['name']) for r in cur.fetchall()]
            if not organization_id or oid == organization_id:
                available_ids['site_id'].update(s['id'] for s in catalog)
                available_ids['site_id'].update(d['site_id'] for d in dims if d['site_id'])
                available_ids['campaign_id'].update(d['campaign_id'] for d in dims)
            # Site catalog also contains declared sites without deliveries.
            if not any(filters.get(k) for k in ('recipient_type', 'area', 'campaign_id')):
                dimensions.extend(dict(organization_id=oid, organization_name=org['name'], site_id=s['id'], site_name=s['name']) for s in catalog)
            if organization_id and oid != organization_id:
                continue
            params = parameters(EPOCH if portfolio is not None else start,
                                datetime.now(timezone.utc) if portfolio is not None else end,
                                organization=oid, campaign=campaign_id, site=site_id,
                                recipient_type=filters['recipient_type'], area=area)
            cur.execute(cohort_sql() + ''' SELECT id,name,status,start_date,end_date,from_ts,to_ts,
                results_closed_at,execution_mode FROM cs ORDER BY start_date NULLS LAST,id''', params)
            metadata = cur.fetchall()
            cur.execute(aggregate_sql(), params)
            group = [dict(r, organization_id=oid) for r in cur.fetchall()]
            indexed = {(r['kind'], r['key']): r for r in group}
            for c in metadata:
                if portfolio is not None:
                    closed = c['results_closed_at']
                    if c['status'] != 'completed' or closed is None:
                        continue
                    if closed.tzinfo is None:
                        closed = closed.replace(tzinfo=timezone.utc)
                    if not period_start <= closed <= period_end:
                        continue
                counts = indexed.get(('campaign', c['id']), {})
                known = c['start_date'] is not None and c['to_ts'] is not None and c['from_ts'] <= c['to_ts']
                quality = ('Período desconocido' if not known else 'Identidad incompleta' if counts.get('missing_identity')
                           else 'Sin envíos en rango' if not counts.get('sent')
                           else 'Provisional' if c['status'] == 'running' else 'Final' if c['status'] == 'completed' else 'Sin cierre final')
                value = rates(*(counts.get(k, 0) for k in ('sent', 'opened', 'clicked')))
                if portfolio is not None and value['sent'] < 5:
                    continue
                if not known:
                    value.update(open_percent=None, click_percent=None, effectiveness_percent=None)
                campaigns.append(dict(id=c['id'], name=c['name'], organization_id=oid, organization_name=org['name'],
                    **({'client_id':org['client_id']} if portfolio is not None else {}),
                    status=c['status'], start=c['start_date'], period_start=c['from_ts'] if known else None,
                    period_end=c['to_ts'] if known else None, quality=quality, execution_mode=c['execution_mode'], **value))
            if portfolio is not None:
                # Reuse the authorized site map without presenting a second
                # breakdown of the campaign population.
                sites.extend({**site,'sent':None,'opened':None,'clicked':None,
                              'click_percent':None} for site in catalog)
                continue
            for s in catalog:
                if site_id and s['id'] != site_id:
                    continue
                counts = indexed.get(('site', s['id']), {})
                sites.append(dict(s, **rates(*(counts.get(k, 0) for k in ('sent', 'opened', 'clicked')))))
            # Retain unassigned and historical/deleted sites for honest reconciliation.
            for r in group:
                if r['kind'] == 'site' and not any(s['id'] == r['key'] for s in catalog):
                    historical = next((d for d in dims if d['site_id'] == r['key']), None)
                    sites.append(dict(id=r['key'], name=(historical or {}).get('site_name') or 'Sede sin informar',
                        organization_id=oid, organization_name=org['name'], lat=None, lon=None,
                        coordinates_precision=None, **rates(r['sent'], r['opened'], r['clicked'])))
            grouped.extend(group)
            if details:
                # Demographic segmentation follows the report's individual-only scope.
                individual_params = {**params, 'recipient_type': 'individual'}
                if recipient_type != 'shared_mailbox':
                    cur.execute(aggregate_sql(), individual_params)
                    diagnostics.extend(dict(r, organization_id=oid) for r in cur.fetchall() if r['kind'] in ('area', 'age'))
                cur.execute(cohort_sql() + ''' SELECT ef.country_norm AS country,ef.browser_family AS browser,
                    count(*) AS events FROM events e JOIN event_facts ef ON ef.id=e.id JOIN cohort d
                    ON (d.campaign_id,d.delivery_id,d.participant_id)=(e.campaign_id,e.delivery_id,e.user_id)
                    JOIN cs c ON c.id=d.campaign_id WHERE e.event_type IN ('open','click')
                    AND e.event_time AT TIME ZONE 'UTC' BETWEEN c.from_ts AND c.to_ts GROUP BY 1,2''', params)
                diagnostics.extend(dict(r, kind='diagnostic') for r in cur.fetchall())
    options = facets(dimensions, organizations, filters, fixed_organization=scope == 'organization')
    if portfolio is not None:
        options = {key: dict(value, visible=False, items=[]) if key not in ('organization_id', 'campaign_id') else value
                   for key,value in options.items()}
        options['organization_id']['label'] = 'Cliente'
    # Invalid selected IDs cannot silently become an unfiltered query.
    for key in ('site_id', 'campaign_id'):
        if filters[key] and filters[key] not in available_ids[key]:
            raise OperatorRepositoryError('El filtro seleccionado no está disponible en este contexto.', status_code=404)
    total = sum_rates(campaigns)
    per_org = [dict(id=o['id'],name=o['name'], **sum_rates([c for c in campaigns if c['organization_id'] == o['id']]))
               for o in organizations if not organization_id or o['id'] == organization_id]
    population = defaultdict(list)
    for r in grouped:
        if r['kind'] == 'type':
            population[r['key']].append(r)
    type_totals = {key: sum_rates(values) for key, values in population.items()}
    quality = dict(missing_identity=sum(r['missing_identity'] for r in grouped if r['kind'] == 'total'),
                   inferred_openings=sum(r['inferred'] for r in grouped if r['kind'] == 'total'),
                   unknown_period_campaigns=sum(c['quality'] == 'Período desconocido' for c in campaigns),
                   site_counts_additive=portfolio is None and sum(s['sent'] for s in sites) == total['sent'])
    total['people'] = sum(r['people'] for r in grouped if r['kind'] == 'total')
    total['individual_exposures'] = type_totals.get('individual', {}).get('sent', 0)
    total['shared_mailbox_exposures'] = type_totals.get('shared_mailbox', {}).get('sent', 0)
    document = dict(schema_version='hooklight.operator_metrics.v1', scope=scope, review_status='pending_manual_review',
        period={'start': start, 'end': end, 'selection': period, 'timezone': 'UTC'}, filters=filters,
        unit='recipient_per_campaign', totals=total, organizations=per_org, campaigns=campaigns, sites=sites,
        options=options, quality=quality, populations=type_totals,
        visibility={'ranking': len(campaigns) >= 2, 'evolution': len(campaigns) >= 2,
                    'site_results': portfolio is None and len(options['site_id']['items']) >= 2},
        benchmark={'percent': 33.1, 'year': 2025, 'source': 'KnowBe4',
                   'url': 'https://www.knowbe4.com/press/knowbe4-report-reveals-security-training-reduces-global-phishing-click-rates-by-86'})
    if portfolio is not None:
        document.pop('benchmark')
        document['totals']['people'] = None
        document['totals']['shared_mailbox_exposures'] = None
        document['totals']['individual_exposures'] = None
    if details:
        segments = {}
        for kind in ('area', 'age'):
            by_name = defaultdict(list)
            for r in diagnostics:
                if r['kind'] == kind:
                    by_name[r['key']].append(r)
            segments[kind] = private_segments([dict(name=k, people=sum(r['people'] for r in v), **sum_rates(v)) for k, v in sorted(by_name.items())])
        countries, browsers = defaultdict(int), defaultdict(int)
        for r in diagnostics:
            if r['kind'] == 'diagnostic':
                countries[r['country']] += r['events']
                browsers[r['browser']] += r['events']
        document['details'] = dict(segments=segments, segment_population='individual',
                                   countries=dict(countries), browsers=dict(browsers))
    return document


def _respond(response, principal, filters, details=False):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return load_dashboard(principal, **filters, details=details)
    except OperatorRepositoryError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.get('')
def dashboard(response: Response, filters=Depends(query_filters), principal=Depends(require_operator_read_access)):
    return _respond(response, principal, filters)


@router.get('/details')
def dashboard_details(response: Response, filters=Depends(query_filters), principal=Depends(require_operator_read_access)):
    return _respond(response, principal, filters, details=True)
