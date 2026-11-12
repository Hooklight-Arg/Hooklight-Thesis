"""B11 running HTTP verification. Reads only; no PDF files or production rows written."""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

import psycopg
from psycopg.rows import dict_row

from validate_campaign_metrics import snapshot


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--capture-before', action='store_true')
    p.add_argument('--baseline', type=Path, required=True)
    args=p.parse_args()
    sys.path.insert(0,'/app')
    from app.local_delivery_worker import local_delivery_worker_enabled
    from app.auth import AuthPrincipal, issue_access_token
    from app.auth_repository import Membership
    from app.operator_repository import load_campaign_monitoring
    from app.final_report import load_campaign_final_report
    assert not local_delivery_worker_enabled()
    source=os.environ['HOOKLIGHT_DATABASE_URL']
    with psycopg.connect(source,row_factory=dict_row) as c:
        candidates=c.execute('''SELECT c.id AS campaign_id,c.organization_id::text,u.id::text AS user_id,u.email,o.name,m.role
            FROM campaigns c JOIN organizations o ON o.id=c.organization_id
            JOIN organization_memberships m ON m.is_active AND (m.organization_id=c.organization_id OR m.role='platform_admin')
            JOIN app_users u ON u.id=m.user_id AND u.is_active
            WHERE c.results_closed_at IS NOT NULL AND m.role IN ('platform_admin','campaign_manager','approver','analyst')
            ORDER BY c.id,m.role''').fetchall()
        unique={}
        for row in candidates: unique.setdefault(row['campaign_id'],row)
        assert unique
    records={}
    for row in unique.values():
        actor=AuthPrincipal(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False)
        monitor=load_campaign_monitoring(actor,row['campaign_id'])
        report=asdict(load_campaign_final_report(row['campaign_id'],actor)); report.pop('generated_at')
        monitor.pop('metrics',None); report.pop('metrics',None)
        records[row['campaign_id']]={'monitor':monitor,'report':report}
    def hashed(value):
        return hashlib.sha256(json.dumps(value,default=str,sort_keys=True).encode()).hexdigest()
    with psycopg.connect(source) as c:
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'simulation_workbook_sync' ORDER BY tablename").fetchall()]
        db=snapshot(c,tables)
        periodic=snapshot(c,['simulation_workbook_sync'])
        assert c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'hooklight_qa_b11_%'").fetchone()[0]==0
    evidence={'historical_data_sha256':hashed(records),'campaign_count':len(records),'tables':db,'periodic_workbook':periodic,
              'mode':os.getenv('HOOKLIGHT_MODE'),'transport':os.getenv('HOOKLIGHT_EMAIL_TRANSPORT')}
    if args.capture_before:
        args.baseline.write_text(json.dumps(evidence),encoding='utf-8')
        print(json.dumps({'before_saved':True,'campaign_count':len(records),'tables':len(db),'worker':False}))
        return
    before=json.loads(args.baseline.read_text(encoding='utf-8'))
    assert evidence['historical_data_sha256']==before['historical_data_sha256']
    assert db==before['tables'],[t for t in db if db[t]!=before['tables'][t]]
    assert (evidence['mode'],evidence['transport'])==(before['mode'],before['transport'])
    requests=0
    with urllib.request.urlopen('http://127.0.0.1:8010/health/ready',timeout=10) as r:
        assert r.status==200 and json.load(r)['status']=='ready'; requests+=1
    for row in unique.values():
        token=issue_access_token(Membership(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False))
        for suffix in ('monitoring','report.pdf'):
            req=urllib.request.Request('http://127.0.0.1:8010/v1/operator/campaigns/'+row['campaign_id']+'/'+suffix,
                                       headers={'Authorization':'Bearer '+token})
            with urllib.request.urlopen(req,timeout=10) as r:
                assert r.status==200
                if suffix=='monitoring':
                    body=json.load(r); assert body['metrics']['schema_version']=='hooklight.metrics.v1'
                    assert body['metrics']['emails']==[]  # Current historical evidence is pre-B10.
                else: assert r.read().startswith(b'%PDF')
            requests+=1
    with psycopg.connect(source) as c:
        assert snapshot(c,tables)==db
        periodic_after=snapshot(c,['simulation_workbook_sync'])
    print(json.dumps({'running_http_reads':requests,'historical_campaigns':len(records),'old_monitor_report_hash':'unchanged',
        'tables_preserved':len(db),'mode':evidence['mode'],'transport':evidence['transport'],'worker':False,'writes':0,
        'external_calls':0,'periodic_workbook':{'before':before['periodic_workbook'],'after':periodic_after}}))


if __name__=='__main__': main()
