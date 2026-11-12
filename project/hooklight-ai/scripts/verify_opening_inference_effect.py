"""Read-only before/after comparison; print aggregates only, never campaign names."""
from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import sys

import psycopg

sys.path.insert(0,'/app')
from app.auth import AuthPrincipal
from app.campaign_directory import directory
from app.canonical_reads import detail
from app.final_report import load_campaign_final_report

assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
root=Path('/tmp/hooklight-opening-inference-backup')
spec=importlib.util.spec_from_file_location('app.directory_before_opening_inference',root/'app/campaign_directory.py')
old=importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    user=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
actor=AuthPrincipal(user[0],user[1],None,None,'platform_admin',False)
before={r['id']:r for r in old.directory(actor,scope='global',limit=100)['items']}
after=directory(actor,scope='global',limit=100)['items']
contradictions_before=sum(r['click_rate'] is not None and r['open_rate']<r['click_rate'] for r in before.values())
contradictions_after=sum(r['click_rate'] is not None and r['open_rate']<r['click_rate'] for r in after)
assert contradictions_after==0
corrected_100=0
reports=0
for row in after:
    previous=before[row['id']]
    if previous['click_rate']==100 and previous['open_rate']==0:
        assert row['click_rate']==100 and row['open_rate']==100
        corrected_100+=1
    assert row['click_rate']==previous['click_rate']
    if row['open_rate'] is not None: assert row['open_rate']>=previous['open_rate']
    resolved=detail(actor,'campaign',row['id'],scope='global')
    if resolved['report']['available']:
        report=load_campaign_final_report(row['id'],replace(actor,organization_id=row['organization_id']))
        assert report.unique_openers>=report.unique_clickers
        reports+=1
summary={'status':'PASS','campaigns':len(after),'contradictions_before':contradictions_before,
         'contradictions_after':contradictions_after,'100_click_0_open_corrected_to_100_100':corrected_100,
         'final_report_populations_checked':reports,'click_rates_unchanged':True}
(root/'effect.json').write_text(json.dumps(summary))
print(json.dumps(summary))
