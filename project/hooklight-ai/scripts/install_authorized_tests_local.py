"""Install only additive 046/047 in LOCAL, proving domain preservation."""
import hashlib
import json
import os
from pathlib import Path
import sys
import psycopg
from psycopg.conninfo import conninfo_to_dict
from validate_campaign_metrics import snapshot

root=Path(sys.argv[1])
assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
assert os.environ.get('HOOKLIGHT_MODE')=='local_safe'
assert os.environ.get('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
assert os.environ.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
assert os.environ.get('HOOKLIGHT_LIVE_TEST_SEND_ENABLED')=='false'
assert conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])['dbname']=='hooklight_app'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
    c.execute('SELECT pg_advisory_xact_lock(742399)')
    c.execute("SET LOCAL lock_timeout='5s'")
    tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('hooklight_schema_migrations','simulation_workbook_sync') ORDER BY tablename")]
    before=snapshot(c,tables)
    applied=[]
    for number in ['046','047']:
        path=next((root/'sql/schema').glob(number+'_*.sql'));body=path.read_bytes();digest=hashlib.sha256(body).hexdigest()
        recorded=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+path.name,)).fetchone()
        if recorded:assert recorded[0]==digest,path.name
        else:
            c.execute(body.decode('utf-8'));c.execute(body.decode('utf-8'))
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',('schema/'+path.name,digest))
            applied.append(path.name)
    assert snapshot(c,tables)==before
    assert c.execute('SELECT count(*) FROM local_test_email_authorizations').fetchone()==(0,)
    result={'result':'PASS','domain_tables_preserved':len(tables),'applied':applied,'backfill':0,'real_sends':0,'baseline':before}
(root/'installation-evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='baseline'}))
