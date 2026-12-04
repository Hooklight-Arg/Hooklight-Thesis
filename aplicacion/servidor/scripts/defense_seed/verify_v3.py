"""Read-only v3 fingerprints, including validated calendar and metric evidence."""

import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.demo_presentation import DEMO_CAMPAIGNS
from demo_calendar import LOCAL, campaign_days
from upgrade_v3 import BATCH, IDS, check_safe, digest, metrics, receipt, require, snapshot
from verify_v2 import fingerprints as content_fingerprints


def verify(c):
    record = receipt(c)
    require(record.get('state') == 'applied', 'v3 is not applied')
    installed = date.fromisoformat(record['installation_date'])
    check_safe(c)
    require(digest(snapshot(c)) == record['snapshot_hash'], 'v3 calendar or evidence drifted')
    require(digest(metrics(c)) == record['metrics_hash'], 'v3 metric baseline drifted')
    windows = {}
    campaigns = c.execute('SELECT id,name,status,start_date,end_date FROM campaigns WHERE id=ANY(%s) ORDER BY id', (IDS,))
    for row in campaigns:
        key = row['id']
        alias, title = DEMO_CAMPAIGNS[key]
        expected = campaign_days(key, row['status'], installed)
        start, end = (row[field].astimezone(LOCAL).date() for field in ('start_date', 'end_date'))
        require((start, end, row['name']) == (expected[0], expected[-1], title), f'Unexpected demo window or title: {alias}')
        windows[alias] = {'title': title, 'state': row['status'], 'start': start.isoformat(), 'end': end.isoformat()}
    require(len(windows) == 25, 'Expected 25 demo windows')
    require(not c.execute('''SELECT 1 FROM events e JOIN campaigns c ON c.id=e.campaign_id
        WHERE c.id=ANY(%s) AND (e.event_time AT TIME ZONE 'UTC' NOT BETWEEN c.start_date AND c.end_date
                               OR e.event_time AT TIME ZONE 'UTC'>=%s::date AT TIME ZONE %s) LIMIT 1''',
        (IDS, installed + timedelta(days=1), LOCAL.key)).fetchone(), 'An event is outside its historical window')
    return {'batch': BATCH, 'installation_date': installed.isoformat(), 'metrics_hash': record['metrics_hash'],
            'campaigns': {DEMO_CAMPAIGNS[key][0]: value for key, value in content_fingerprints(c).items()},
            'windows': windows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument('--write-manifest', type=Path)
    operation.add_argument('--check', type=Path)
    args = parser.parse_args()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as connection:
        connection.read_only = True
        connection.execute("SET LOCAL TIME ZONE 'UTC'")
        manifest = verify(connection)
    if args.check:
        require(json.loads(args.check.read_text(encoding='utf-8-sig')) == manifest, 'v3 fingerprints do not match')
    else:
        args.write_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'batch': BATCH, 'campaigns': 25, 'status': 'PASS'}))
