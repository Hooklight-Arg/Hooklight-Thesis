"""Read-only live LOCAL verification; no login secrets or external providers."""
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request
import psycopg
from psycopg.rows import dict_row
from validate_campaign_metrics import snapshot

root=Path(sys.argv[1])
baseline=json.loads((root/'installation-evidence.json').read_text(encoding='utf-8'))
config={k:os.getenv(k) for k in ['HOOKLIGHT_ENVIRONMENT','HOOKLIGHT_MODE','HOOKLIGHT_EMAIL_TRANSPORT','HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','HOOKLIGHT_LIVE_TEST_SEND_ENABLED']}
assert config=={'HOOKLIGHT_ENVIRONMENT':'local','HOOKLIGHT_MODE':'local_safe','HOOKLIGHT_EMAIL_TRANSPORT':'mailpit','HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED':'false','HOOKLIGHT_LIVE_TEST_SEND_ENABLED':'false'}
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    user=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.role='platform_admin' AND m.is_active) LIMIT 1").fetchone()
from app.auth import issue_access_token
from app.auth_repository import resolve_global_membership
membership=resolve_global_membership(user_id=user['id'],email=user['email'])
token=issue_access_token(membership,lifetime=300)
def get(path):
    request=urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token})
    with urllib.request.urlopen(request,timeout=10) as r:return r.read()
ready=json.loads(get('/health/ready'));assert ready['status']=='ready' and ready['mode']=='local_safe'
registry=json.loads(get('/v1/operator/local/authorized-tests'));assert registry['items']==[] and registry['history']==[]
assets=['operator.html','operator.css','operator-navigation.js','operator-flow.js','local-authorized-tests.js','manifest-schedule.js','intake.html','intake.js']
for name in assets:
    prefix='/intake/' if name.startswith('intake') else '/operator/'
    actual=get(prefix+('' if name in ('operator.html','intake.html') else name))
    assert hashlib.sha256(actual).hexdigest()==hashlib.sha256((Path('/app/app/static')/name).read_bytes()).hexdigest(),name
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
    c.read_only=True
    assert snapshot(c,baseline['baseline'])==baseline['baseline']
    assert c.execute('SELECT count(*) FROM local_test_execution_runs').fetchone()==(0,)
    assert c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'hooklight_qa_b11_%'").fetchone()==(0,)
    sent=c.execute("SELECT count(*) FROM campaign_deliveries WHERE transport='mailgun' AND status='sent'").fetchone()[0]
result={'result':'PASS','domain_tables_preserved':len(baseline['baseline']),'configuration':config,'HTTP_assets':assets,
    'registry_empty_waiting_for_human':True,'new_real_execution_runs':0,'real_sends_during_implementation':0,'historical_mailgun_sent_deliveries':sent,'ready':'local_safe'}
(root/'runtime-evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result))
