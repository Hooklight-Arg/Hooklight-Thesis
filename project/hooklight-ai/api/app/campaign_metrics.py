"""B11 aggregate-only reads. Operational snapshots are the attribution authority."""
from collections import Counter
from typing import Literal

from pydantic import Field, model_validator

from .domain_contracts import ReportPopulation

READ_ROLES = {'platform_admin', 'campaign_manager', 'approver', 'analyst'}


def metric_percent(numerator, denominator):
    """Canonical ratio: keep integer bases; missing denominator is unavailable."""
    return round(numerator * 100 / denominator, 2) if denominator else None


class MetricRate(ReportPopulation):
    """B11 extension: a consolidated campaign may contain both evidence classes."""
    attribution: Literal['explicit', 'legacy_unattributed', 'mixed']
    scope: Literal['campaign', 'email', 'revision', 'legacy_unattributed']
    percent: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode='after')
    def aggregate_scope(self):
        if self.attribution == 'mixed' and (self.email_id is not None or self.revision_id is not None):
            raise ValueError('mixed_attribution_is_campaign_only')
        return self


def _rows(cursor, statement, parameters):
    cursor.execute(statement, parameters)
    rows = cursor.fetchall()
    if not rows or isinstance(rows[0], dict):
        return rows
    names = [c.name for c in cursor.description]
    return [dict(zip(names, row)) for row in rows]


def load_area_results(cursor, campaign_id, organization_id):
    from .report_privacy import redact_area_results

    cursor.execute('''SELECT area, sent_users, click_users FROM anonymized_area_metrics
        WHERE campaign_id=%s AND organization_id=%s::uuid ORDER BY area''', (campaign_id, organization_id))
    return redact_area_results(
        row | {'label': row['area']} if isinstance(row, dict) else
        dict(label=row[0], sent_users=row[1], click_users=row[2])
        for row in cursor.fetchall()
    )


def load_metrics(cursor, principal, campaign_id, *, email_id=None, revision_id=None):
    # Repository callers also enforce this; internal use cannot bypass read roles.
    from .operator_repository import OperatorRepositoryError
    if principal.role not in READ_ROLES:
        raise OperatorRepositoryError('No tiene permiso para leer resultados.', status_code=403)
    return _load_scoped_metrics(cursor, principal, campaign_id, email_id=email_id, revision_id=revision_id)


def _load_scoped_metrics(cursor, principal, campaign_id, *, email_id=None, revision_id=None, include_research=True):
    from .operator_repository import OperatorRepositoryError

    scope = (campaign_id, principal.organization_id)
    campaigns = _rows(cursor, '''SELECT id,name,start_date,end_date,
        COALESCE(results_closed_at,LEAST(results_close_at,clock_timestamp()),clock_timestamp()) AS observed_until
        FROM campaigns WHERE id=%s AND organization_id=%s::uuid''', scope)
    if not campaigns:
        raise OperatorRepositoryError('La campaña no existe en la organización seleccionada.', status_code=404)
    campaign = campaigns[0]
    if revision_id and not email_id:
        raise OperatorRepositoryError('Una revisión requiere su correo.', status_code=422)
    if email_id:
        matches = _rows(cursor, '''SELECT e.id FROM campaign_emails e
            WHERE e.campaign_id=%s AND e.organization_id=%s::uuid AND e.id=%s::uuid
            AND (%s::uuid IS NULL OR EXISTS(SELECT 1 FROM campaign_email_revisions r
                WHERE r.organization_id=e.organization_id AND r.campaign_id=e.campaign_id
                AND r.email_id=e.id AND r.id=%s::uuid))''', (*scope, str(email_id), revision_id, revision_id))
        if not matches:
            raise OperatorRepositoryError('Correo/revisión fuera de la campaña autorizada.', status_code=404)
    deliveries = _rows(cursor, '''SELECT * FROM campaign_delivery_attribution
        WHERE campaign_id=%s AND organization_id=%s::uuid''', scope)
    events = _rows(cursor, '''SELECT * FROM campaign_event_attribution
        WHERE campaign_id=%s AND organization_id=%s::uuid''', scope)
    receipts = _rows(cursor, '''SELECT * FROM campaign_receipt_attribution
        WHERE campaign_id=%s AND organization_id=%s::uuid''', scope)
    result = aggregate_metrics(principal.organization_id, campaign, deliveries, events, receipts)
    reaction = _rows(cursor, '''SELECT individual_clickers,inferred_open_clickers,clickers_with_valid_send,
        minimum_clickers,median_open_to_click_seconds,first_hour_click_percent,median_status,first_hour_status
        FROM campaign_reaction_metrics WHERE campaign_id=%s AND organization_id=%s::uuid''', scope)[0]
    for key in ('median_open_to_click_seconds', 'first_hour_click_percent'):
        reaction[key] = float(reaction[key]) if reaction[key] is not None else None
    result['reaction_time'] = {**reaction, 'scope': 'campaign', 'event_scope': 'all_recorded_events'}
    if include_research:
        from .research_reporting import report_references
        references=report_references(cursor,principal,campaign_id)
        if references:result['research_references']=references
    result['focus'] = None
    if email_id:
        focus = next((e for e in result['emails'] if e['email_id'] == str(email_id)), None)
        if revision_id and focus:
            focus = next((r for r in focus['revisions'] if r['revision_id'] == str(revision_id)), None)
        result['focus'] = focus  # null is a valid resource with no execution evidence.
    return result


def aggregate_metrics(organization_id, campaign, deliveries, events, receipts):
    """Linear aggregation; uniques are unions, never sums of dimension counts."""
    def dim(row):
        return (str(row['email_id']), str(row['revision_id'])) if row.get('revision_id') else (None, None)

    def summarize(ds, es, rs, email_id=None, revision_id=None, *, attribution='explicit', scope=None):
        event_types = sorted({e['event_type'] for e in es})
        counts = {t: {'events': sum(e['event_type'] == t for e in es),
                      'recipients': len({e['user_id'] for e in es if e['event_type'] == t and e['user_id'] is not None})}
                  for t in event_types}
        accepted_ids = {e['delivery_id'] for e in es if e['event_type'] == 'sent' and e['delivery_id']}
        accepted_ids |= {d['delivery_id'] for d in ds if d['sent_at'] is not None}
        delivered_ids = {r['delivery_id'] for r in rs if r['event_type'] == 'delivered' and r['delivery_id']}
        result = {'delivery_count': len(ds), 'delivery_statuses': dict(sorted(Counter(d['status'] for d in ds).items())),
                  'accepted_deliveries': len(accepted_ids), 'delivered_deliveries': len(delivered_ids),
                  'events': counts, 'provider_receipts': dict(sorted(Counter(r['event_type'] for r in rs).items())),
                  'unique_recipients': len({d['recipient_key'] for d in ds if d['recipient_key']}),
                  'individual_recipients': len({d['recipient_key'] for d in ds if d['recipient_key'] and d['recipient_type'] == 'individual'}),
                  'shared_mailboxes': len({d['recipient_key'] for d in ds if d['recipient_key'] and d['recipient_type'] == 'shared_mailbox'}),
                  'rates': []}
        start, end = campaign['start_date'], campaign['observed_until']
        if start is None or end is None or end < start:
            return result  # Unknown legacy period: no fabricated rate/window.
        def within(at):
            return at is not None and start <= at <= end
        event_ids = {metric: {e['delivery_id'] for e in es if e['event_type'] == event and within(e['event_at']) and e['delivery_id']}
                     for metric, event in [('opened_unique', 'open'), ('clicked_unique', 'click')]}
        # A click is opening evidence even when the tracking pixel was not observed.
        # Union at Delivery scope before recipient deduplication preserves attribution,
        # population and period, without manufacturing or rewriting raw open events.
        event_ids['opened_unique'] |= event_ids['clicked_unique']
        event_ids['delivered_unique'] = {r['delivery_id'] for r in rs if r['event_type'] == 'delivered' and within(r['received_at']) and r['delivery_id']}
        period_accepted = {e['delivery_id'] for e in es if e['event_type'] == 'sent' and within(e['event_at']) and e['delivery_id']}
        period_accepted |= {d['delivery_id'] for d in ds if within(d['sent_at'])}
        for population, ids in [('accepted', period_accepted), ('delivered', event_ids['delivered_unique'])]:
            cohort = [d for d in ds if d['delivery_id'] in ids]
            for unit in ('deliveries', 'unique_recipients', 'shared_mailboxes'):
                def keys(rows):
                    return {d['delivery_id'] if unit == 'deliveries' else d['recipient_key'] for d in rows
                            if unit == 'deliveries' or (d['recipient_key'] and (unit != 'shared_mailboxes' or d['recipient_type'] == 'shared_mailbox'))}
                denominator = len(keys(cohort))
                for metric, observed in event_ids.items():
                    numerator = len(keys([d for d in cohort if d['delivery_id'] in observed]))
                    document = MetricRate(organization_id=organization_id, campaign_id=campaign['id'],
                        email_id=email_id, revision_id=revision_id,
                        attribution=attribution,
                        population=population, metric=metric, unit=unit, denominator=denominator, numerator=numerator,
                        period_start=start, period_end=end,
                        scope=scope or ('revision' if revision_id else 'email' if email_id else 'campaign'),
                        percent=metric_percent(numerator, denominator)).model_dump(mode='json')
                    result['rates'].append(document)
        return result

    legacy_ds = [d for d in deliveries if dim(d) == (None, None)]
    legacy_es = [e for e in events if dim(e) == (None, None)]
    legacy_rs = [r for r in receipts if dim(r) == (None, None)]
    # Index once: no scan per email/revision.
    groups = {}
    for kind, rows in enumerate((deliveries, events, receipts)):
        for row in rows:
            groups.setdefault(dim(row), [[], [], []])[kind].append(row)
    emails = {}
    for (eid, rid), (ds, es, rs) in sorted(groups.items(), key=lambda x: str(x[0])):
        if eid is None:
            continue
        entry = emails.setdefault(eid, {'email_id': eid, 'name': ds[0]['email_name'], 'revisions': [], '_rows': [[], [], []]})
        revision = {'revision_id': rid, 'number': ds[0]['revision_number'], 'metrics': summarize(ds, es, rs, eid, rid)}
        entry['revisions'].append(revision)
        for i, rows in enumerate((ds, es, rs)):
            entry['_rows'][i].extend(rows)
    for eid, entry in emails.items():
        entry['metrics'] = summarize(*entry.pop('_rows'), eid)
        entry['revisions'].sort(key=lambda r: r['number'])
    total_attribution = 'mixed' if emails and (legacy_ds or legacy_es or legacy_rs) else 'explicit' if emails else 'legacy_unattributed'
    return {'schema_version': 'hooklight.metrics.v1', 'campaign_id': campaign['id'],
            'period': {'start': campaign['start_date'], 'end': campaign['observed_until'],
                       'send_end': campaign['end_date'], 'event_timezone': 'UTC'},
            'total': summarize(deliveries, events, receipts, attribution=total_attribution), 'emails': list(emails.values()),
            'legacy_unattributed': summarize(legacy_ds, legacy_es, legacy_rs, attribution='legacy_unattributed', scope='legacy_unattributed'),
            'notes': ['Los eventos y estados son aditivos; los destinatarios únicos se reconcilian por unión, no por suma.',
                      'La tasa de apertura incluye aperturas registradas o inferidas por clic, sin duplicar destinatarios; los eventos open originales no se alteran.',
                      'Enviado/aceptado no prueba entrega SMTP. Delivered requiere receipt persistido.',
                      'Las casillas compartidas representan direcciones/procesos, nunca personas.',
                      'Sin evidencia operacional completa no se atribuye una revisión.',
                      'Poblaciones accepted/delivered realizadas; selección y agenda son intención, no resultados.']}
