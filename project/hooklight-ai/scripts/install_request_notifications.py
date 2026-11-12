"""Additive LOCAL migration; preserves requests/organizations and enqueues no old mail."""
import hashlib,json,os,sys
from pathlib import Path
import psycopg
from validate_campaign_metrics import snapshot

root=Path(sys.argv[1]);source=root/'sql/schema/048_create_operator_notifications.sql'
assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
assert os.getenv('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED','false')!='true'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
    c.execute('SELECT pg_advisory_xact_lock(742399)');c.execute("SET LOCAL lock_timeout='5s'")
    tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync','hooklight_schema_migrations','operator_notifications','operator_notification_reads','administrative_email_notifications','administrative_email_receipts') ORDER BY tablename")]
    before=snapshot(c,tables);digest=hashlib.sha256(source.read_bytes()).hexdigest()
    name='schema/'+source.name
    prior=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
    if prior:assert prior[0]==digest
    else:
        c.execute(source.read_text());c.execute(source.read_text());c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
    assert snapshot(c,tables)==before
    assert c.execute('SELECT count(*) FROM administrative_email_notifications').fetchone()==(0,)
    current=c.execute("SELECT id::text,state,version,organization_id::text FROM institutional_requests WHERE id='d0e42f78-0f81-46b4-b36a-64fb49412457'").fetchone()
    assert current[1:] == ('approved',2,None),current
    result={'result':'PASS','domain_tables_preserved':len(tables),'current_request':current,'historical_email_jobs':0,
        'in_app_events':c.execute('SELECT count(*) FROM operator_notifications').fetchone()[0],'baseline':before}
(root/'notification-installation.json').write_text(json.dumps(result,indent=2))
print(json.dumps({k:v for k,v in result.items() if k!='baseline'}))
