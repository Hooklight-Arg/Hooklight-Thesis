"""Read-only aggregate parity on LOCAL HTTP, canonical metrics and final-report data."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.canonical_reads import detail
from app.final_report import load_campaign_final_report


def main():
    assert os.environ['HOOKLIGHT_ENVIRONMENT'] == 'local'
    assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'] == 'false'
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        conn.read_only = True
        user = conn.execute("""SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS
            (SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin')
            ORDER BY u.id LIMIT 1""").fetchone()
        with conn.cursor(row_factory=dict_row) as cur:
            # Tenantless historical rows have no canonical organization resource.
            rows = cur.execute('SELECT * FROM campaign_reaction_metrics WHERE organization_id IS NOT NULL ORDER BY campaign_id').fetchall()
        elapsed = conn.execute('EXPLAIN (ANALYZE,FORMAT JSON) SELECT * FROM campaign_reaction_metrics').fetchone()[0][0]['Execution Time']
    actor = AuthPrincipal(user[0], user[1], None, None, 'platform_admin', False)
    token = issue_access_token(Membership(user[0], user[1], None, None, 'platform_admin', False), lifetime=120)
    checked = reports = 0
    for row in rows:
        expected = {k:float(v) if k in ('median_open_to_click_seconds', 'first_hour_click_percent') and v is not None else v
                    for k,v in row.items() if k not in ('organization_id','campaign_id')}
        expected.update(scope='campaign', event_scope='all_recorded_events')
        campaign_id = row['campaign_id']
        canonical = detail(actor, 'campaign', campaign_id, scope='global', metrics=True)
        assert canonical['metrics']['reaction_time'] == expected
        url = 'http://127.0.0.1:8010/v1/operator/resources/campaigns/'+quote(campaign_id, safe='')+'?scope=global&metrics=true'
        with urlopen(Request(url, headers={'Authorization':'Bearer '+token}), timeout=20) as response:
            body = json.load(response)
        assert body['metrics']['reaction_time'] == expected
        checked += 1
        if canonical['report']['available']:
            data = load_campaign_final_report(campaign_id, replace(actor, organization_id=str(row['organization_id'])))
            assert data.metrics['reaction_time'] == expected
            reports += 1
    backup = sorted(Path('/tmp').glob('hooklight-reaction-backup-*'))[-1]
    before = json.loads((backup/'data-before.json').read_text())
    preserved, changed = [], []
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        conn.read_only = True
        for table, expected in before.items():
            after = conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(to_jsonb(r)::text,E'\\n' ORDER BY to_jsonb(r)::text),'')) FROM public.{} r").format(sql.Identifier(table))).fetchone()
            (preserved if list(after) == expected else changed).append(table)
    # Workbook sync polls independently; it is not business input to this metric.
    assert not set(changed) - {'simulation_workbook_sync'}, changed
    result = dict(status='PASS', campaigns_http_and_sql=checked, final_report_data=reports,
                  insufficient_sample_campaigns=sum(r['median_status']=='insufficient_sample' for r in rows),
                  query_ms=elapsed, business_tables_preserved=len(preserved), background_tables_changed=changed,
                  mode=os.environ['HOOKLIGHT_MODE'], worker_enabled=False,
                  source_hashes={name:hashlib.sha256((Path('/app')/name).read_bytes()).hexdigest()
                                 for name in ('app/campaign_metrics.py','app/final_report.py')})
    Path('/tmp/hooklight-reaction-verification.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
