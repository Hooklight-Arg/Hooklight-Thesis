"""Reversible retiming of the approved synthetic demonstration, with no dispatch."""

import argparse
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.campaign_manifest_schedule import schedule_hash
from app.campaign_metrics import _load_scoped_metrics
from app.demo_presentation import DEMO_CAMPAIGNS, demo_label
from demo_calendar import LOCAL, campaign_days, delivery_times, local_at
from upgrade_v2 import BATCH as V2, digest, install_wrappers, normalized, permit, restore_wrappers, structure
from verify_v2 import fingerprints as fingerprints_v2


BATCH = 'demo-seed-20261119-v3'
IDS = sorted(DEMO_CAMPAIGNS)
CLONE_MARKER = 'Hooklight P3 demo v3 isolated disposable clone'
STATE = {
    'campaigns': (('id',), ('name', 'description', 'results_close_reason', 'start_date', 'end_date',
                  'started_at', 'completed_at', 'results_closed_at', 'results_close_at',
                  'first_scheduled_email_at', 'last_scheduled_email_at', 'activation_approved_at', 'updated_at')),
    'campaign_manifest_schedules': (('id', 'version'), ('document', 'content_hash')),
    'campaign_schedule_intentions': (('schedule_id', 'schedule_version', 'intention_id'), ('scheduled_for', 'document')),
    'campaign_execution_activations': (('campaign_id',), ('schedule_hash',)),
    'campaign_execution_units': (('id',), ('payload', 'payload_hash', 'created_at', 'updated_at')),
    'campaign_deliveries': (('id',), ('scheduled_for', 'scheduled_local_date', 'scheduled_local_time', 'scheduled_minute',
                             'sent_at', 'updated_at')),
    'events': (('id',), ('event_time',)),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def selected_rows(c, table):
    keys, fields = STATE[table]
    column = 'id' if table == 'campaigns' else 'campaign_id'
    where = sql.SQL('{}=ANY(%s)').format(sql.Identifier(column))
    statement = sql.SQL('SELECT {} FROM {} WHERE {} ORDER BY {}').format(
        sql.SQL(',').join(map(sql.Identifier, (*keys, *fields))), sql.Identifier(table), where,
        sql.SQL(',').join(map(sql.Identifier, keys)))
    return c.execute(statement, (IDS,)).fetchall()


def snapshot(c):
    return {table: normalized(selected_rows(c, table)) for table in STATE}


def update(c, table, key, values):
    predicate = sql.SQL(' AND ').join(sql.SQL('{}=%s').format(sql.Identifier(name)) for name in key)
    statement = sql.SQL('SELECT to_jsonb(t) AS row FROM {} t WHERE {}').format(sql.Identifier(table), predicate)
    current = c.execute(statement, tuple(key.values())).fetchone()['row']
    permit(c, table, 'UPDATE', current, values)
    assignments = sql.SQL(',').join(sql.SQL('{}=%s').format(sql.Identifier(name)) for name in values)
    statement = sql.SQL('UPDATE {} SET {} WHERE {}').format(sql.Identifier(table), assignments, predicate)
    adapted = [Jsonb(normalized(value)) if isinstance(value, (list, dict)) else value for value in values.values()]
    require(c.execute(statement, (*adapted, *key.values())).rowcount == 1, f'Expected exactly one row in {table}')


def normalize_metrics(value):
    """Date bounds are expected to change. Rates, counts and reaction times are not."""
    if isinstance(value, list):
        return [normalize_metrics(item) for item in value]
    if isinstance(value, dict):
        return {key: normalize_metrics(item) for key, item in value.items()
                if key not in {'period', 'period_start', 'period_end'}}
    return value


def metrics(c):
    from types import SimpleNamespace

    return {row['id']: normalize_metrics(_load_scoped_metrics(
                c.cursor(), SimpleNamespace(organization_id=row['organization_id']), row['id'], include_research=False))
            for row in c.execute('SELECT id,organization_id FROM campaigns WHERE id=ANY(%s) ORDER BY id', (IDS,))}


def update_delivery_chain(c, key, old, new, intentions):
    shift = new - old['scheduled_for']
    events = c.execute('SELECT id,event_time FROM events WHERE delivery_id=%s AND campaign_id=%s ORDER BY id',
                       (old['id'], key)).fetchall()
    for event in events:
        instant = event['event_time'] + shift
        update(c, 'events', {'id': event['id']}, {'event_time': instant.isoformat()})

    sent = old['sent_at'] + shift if old['sent_at'] else None
    update(c, 'campaign_deliveries', {'id': old['id']}, {
        'scheduled_for': new.astimezone(timezone.utc).isoformat(), 'sent_at': sent.isoformat() if sent else None,
        'scheduled_local_date': new.date().isoformat(), 'scheduled_local_time': new.time().isoformat(),
        'scheduled_minute': new.hour * 60 + new.minute,
    })
    intention = intentions[old['draft_id']]
    timing = {'scheduled_at': new.isoformat(), 'local_date': new.date().isoformat()}
    document = intention['document'] | timing
    update(c, 'campaign_schedule_intentions', {field: intention[field] for field in STATE['campaign_schedule_intentions'][0]},
           {'scheduled_for': new.astimezone(timezone.utc).isoformat(), 'document': document})

    if old['execution_unit_id']:
        unit = c.execute('SELECT id,payload,created_at,updated_at FROM campaign_execution_units WHERE id=%s',
                         (old['execution_unit_id'],)).fetchone()
        payload = unit['payload'] | timing
        update(c, 'campaign_execution_units', {'id': unit['id']}, {
            'payload': payload, 'payload_hash': schedule_hash('execution_payload', payload),
            'created_at': (unit['created_at'] + shift).isoformat(), 'updated_at': (unit['updated_at'] + shift).isoformat(),
        })
    return document


def update_campaign(c, row, installed):
    key, state = row['id'], row['status']
    days = campaign_days(key, state, installed)
    start, end = local_at(days[0], 9), local_at(days[-1], 19)
    new_close = end + (row['results_closed_at'] - row['end_date']) if row['results_closed_at'] else None
    planned_close = end + (row['results_close_at'] - row['end_date']) if row['results_close_at'] else None
    fields = dict(name=DEMO_CAMPAIGNS[key][1], description=demo_label(row['description'] or ''),
                  results_close_reason=demo_label(row['results_close_reason']) if row['results_close_reason'] else None,
                  start_date=start, end_date=end, started_at=start if row['started_at'] else None,
                  completed_at=end if row['completed_at'] else None, results_close_at=planned_close, results_closed_at=new_close)
    if row['activation_approved_at']:
        fields['activation_approved_at'] = min(local_at(installed, 0), start + (row['activation_approved_at'] - row['start_date']))
    update(c, 'campaigns', {'id': key}, {field: value.astimezone(timezone.utc).isoformat() if isinstance(value, datetime)
                                       else value for field, value in fields.items()})

    deliveries = c.execute('SELECT * FROM campaign_deliveries WHERE campaign_id=%s ORDER BY scheduled_for,id',
                           (key,)).fetchall()
    if not deliveries:
        return
    intentions = {item['draft_id']: item for item in c.execute(
        'SELECT * FROM campaign_schedule_intentions WHERE campaign_id=%s', (key,))}
    require(len(intentions) == len(deliveries), 'The v2 synthetic schedule is incomplete')
    schedule = c.execute('SELECT id,version,document FROM campaign_manifest_schedules WHERE campaign_id=%s',
                         (key,)).fetchone()
    require(schedule['document']['randomization_seed'] == V2, 'Refusing to modify a non-demo schedule')
    timestamps = list(delivery_times(deliveries, days, state, 9 * 60 + 20))
    require(len(timestamps) == len(deliveries), 'Unexpected delivery state in the demo')
    docs = {document['intention_id']: document for document in (
        update_delivery_chain(c, key, delivery, instant, intentions) for delivery, instant in timestamps)}
    old_document = schedule['document']
    document = old_document | {'allowed_start_date': days[0].isoformat(), 'allowed_end_date': days[-1].isoformat(),
                               'items': [docs[item['intention_id']] for item in old_document['items']]}
    content_hash = schedule_hash('schedule', document)
    update(c, 'campaign_manifest_schedules', {'id': schedule['id'], 'version': schedule['version']},
           {'document': document, 'content_hash': content_hash})
    activation = c.execute('SELECT configuration FROM campaign_execution_activations WHERE campaign_id=%s',
                           (key,)).fetchone()
    require(activation['configuration'].get('dispatch_disabled') is True, 'Demo dispatch is not disabled')
    update(c, 'campaign_execution_activations', {'campaign_id': key}, {'schedule_hash': content_hash})
    bounds = c.execute('''SELECT min(scheduled_for) AS first_scheduled_email_at,
            max(coalesce(sent_at,scheduled_for)) AS last_scheduled_email_at FROM campaign_deliveries
            WHERE campaign_id=%s AND status<>'cancelled' ''', (key,)).fetchone()
    update(c, 'campaigns', {'id': key}, normalized(bounds))


def restore(c, before):
    for table, original in before.items():
        keys, fields = STATE[table]
        for row in original:
            update(c, table, {key: row[key] for key in keys}, {field: row[field] for field in fields})


def receipt(c, batch=BATCH):
    row = c.execute('''SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed'
                       AND resource_id=%s ORDER BY id DESC LIMIT 1''', (batch,)).fetchone()
    return row['details'] if row else {}


def check_safe(c):
    require(not c.execute('''SELECT 1 FROM campaign_execution_units WHERE campaign_id=ANY(%s)
                  AND (state NOT IN ('sent','failed') OR payload->'configuration'->>'dispatch_disabled' IS DISTINCT FROM 'true')
                  UNION ALL SELECT 1 FROM campaign_authority_notifications WHERE campaign_id=ANY(%s)
                  AND state IN ('queued','dispatching','sent','uncertain') LIMIT 1''', (IDS, IDS)).fetchone(),
            'Unexpected executable demo unit or authority notification')


def run(args):
    url = os.environ['HOOKLIGHT_DATABASE_URL']
    target = urlsplit(url)
    require(target.path == '/hooklight_demo_v3' and (not target.hostname or target.hostname == '127.0.0.1'),
            'This candidate only accepts its isolated database')
    with psycopg.connect(url, row_factory=dict_row) as c:
        c.execute("SET LOCAL TIME ZONE 'UTC'")
        marker = c.execute("SELECT shobj_description(oid,'pg_database') AS marker FROM pg_database WHERE datname=current_database()").fetchone()
        require(marker['marker'] == CLONE_MARKER, 'Missing isolated clone marker')
        require(os.environ.get('HOOKLIGHT_MODE') == 'local_safe' and os.environ.get('HOOKLIGHT_EMAIL_TRANSPORT') == 'mailpit',
                'Use the isolated Mailpit configuration')
        c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (BATCH,))
        c.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE').format(sql.SQL(',').join(map(sql.Identifier, STATE))))
        require(receipt(c, V2).get('state') == 'applied', 'Missing v2 receipt')
        check_safe(c)
        original = snapshot(c)
        counts = {key: len(rows) for key, rows in original.items()}
        require(counts['campaigns'] == 25, 'Expected 25 campaigns')
        applied = receipt(c)
        if args.action == 'apply' and applied.get('state') == 'applied':
            require(digest(original) == applied['snapshot_hash'], 'Demo v3 changed after application')
            require(args.installation_date.isoformat() == applied['installation_date'], 'Rollback before changing the anchor date')
            return {'status': 'already_applied', 'snapshot_hash': applied['snapshot_hash']}
        if args.action == 'rollback' and applied.get('state') != 'applied':
            return {'status': 'already_v2'}

        baseline_metrics = digest(metrics(c))
        original_structure = structure(c)
        # Recompute derived bounds once, even for closed campaigns. Suppress the
        # two delivery refresh hooks only on the exact rows authorized by F3.
        functions = install_wrappers(c, STATE.keys(), after=(
            'hooklight_refresh_campaign_delivery_bounds', 'hooklight_authority_observation_window'))
        if args.action == 'apply':
            v2 = json.loads(args.v2_manifest.read_text(encoding='utf-8-sig'))
            require(v2['campaigns'] == fingerprints_v2(c), 'v2 fingerprints do not match')
            for row in c.execute('SELECT * FROM campaigns WHERE id=ANY(%s) ORDER BY id', (IDS,)).fetchall():
                update_campaign(c, row, args.installation_date)
            final = snapshot(c)
            evidence = {'before': original, 'v2': v2['campaigns'], 'installation_date': args.installation_date.isoformat()}
            with args.state.open('x', encoding='utf-8') as file:
                json.dump(evidence, file, ensure_ascii=False)
            result = {'state': 'applied', 'installation_date': evidence['installation_date']}
        else:
            require(digest(original) == applied['snapshot_hash'], 'Refusing to revert changes made after v3')
            require(sha256(args.state.read_bytes()).hexdigest() == applied['rollback_sha256'], 'Rollback file checksum mismatch')
            evidence = json.loads(args.state.read_text(encoding='utf-8'))
            restore(c, evidence['before'])
            final = snapshot(c)
            require(final == evidence['before'] and fingerprints_v2(c) == evidence['v2'], 'Rollback did not restore v2 exactly')
            result = {'state': 'rolled_back', 'installation_date': evidence['installation_date']}
        require(counts == {key: len(rows) for key, rows in final.items()}, 'Demo rows were added or lost')
        require(baseline_metrics == digest(metrics(c)), 'Counts, rates or reaction times changed')
        check_safe(c)
        c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        restore_wrappers(c, functions)
        require(structure(c) == original_structure, 'Database structure changed')
        result.update(snapshot_hash=digest(final), rollback_sha256=sha256(args.state.read_bytes()).hexdigest(),
                      campaign_count=counts['campaigns'], no_transport=True, metrics_hash=baseline_metrics)
        c.execute('''INSERT INTO platform_operation_audit(actor_email,actor_name,actor_role,actor_kind,action,
                     category,resource_type,resource_id,source_key,details)
             VALUES('Sistema','Datos de demostración','system','system',%s,'operations','defense_seed',%s,%s,%s)''',
                  (f'demo_seed_v3_{args.action}', BATCH, BATCH + ':' + str(uuid4()), Jsonb(result)))
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('apply', 'rollback'))
    parser.add_argument('--state', required=True, type=Path)
    parser.add_argument('--installation-date', type=date.fromisoformat)
    parser.add_argument('--v2-manifest', type=Path)
    arguments = parser.parse_args()
    if arguments.action == 'apply' and (not arguments.installation_date or not arguments.v2_manifest):
        parser.error('apply requires --installation-date and --v2-manifest')
    print(json.dumps(run(arguments), ensure_ascii=False))
