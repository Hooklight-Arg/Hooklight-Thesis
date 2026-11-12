"""Read-only deployed checks. Does not mark notifications read or replay commands."""
import hashlib,json,os,sys,urllib.request
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from validate_campaign_metrics import snapshot

root=Path(sys.argv[1]);baseline=json.loads((root/'notification-installation.json').read_text())
assert os.getenv('HOOKLIGHT_MODE')=='local_live_test' and os.getenv('HOOKLIGHT_EMAIL_TRANSPORT')=='mailgun'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
assert os.getenv('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED')=='true'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    admin=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.role='platform_admin' AND m.is_active) AND EXISTS(SELECT 1 FROM local_test_email_authorizations a WHERE a.email=lower(u.email) AND a.active) LIMIT 1").fetchone()
from app.auth_repository import resolve_global_membership
from app.auth import issue_access_token
token=issue_access_token(resolve_global_membership(user_id=admin['id'],email=admin['email']),lifetime=300)
def get(path):
    with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=10) as r:return r.read()
cid='d0e42f78-0f81-46b4-b36a-64fb49412457'
current=json.loads(get('/v1/operator/requests/'+cid))
assert (current['state'],current['version'],current['organization_id'])==('approved',2,None)
assert len(current['decisions'])==1 and current['email_notifications']==[]
pending=json.loads(get('/v1/operator/requests'))
assert cid not in {r['id'] for r in pending['items']}
news=json.loads(get('/v1/operator/notifications'))
assert any(r['request_id']==cid and not r['read_at'] for r in news['items'])
assert news['unread_count']>=1
for file in ['operator.html','operator.js','operator-navigation.js','operator-flow.js','operator-notifications.js','operator.css']:
    data=get('/operator/'+('' if file=='operator.html' else file))
    assert hashlib.sha256(data).hexdigest()==hashlib.sha256((Path('/app/app/static')/file).read_bytes()).hexdigest(),file
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
    c.read_only=True
    assert snapshot(c,baseline['baseline'])==baseline['baseline']
    assert c.execute('SELECT count(*) FROM administrative_email_notifications').fetchone()==(0,)
    assert c.execute('SELECT count(*) FROM administrative_email_receipts').fetchone()==(0,)
    assert c.execute('SELECT count(*) FROM operator_notification_reads').fetchone()==(0,)
report={'result':'PASS','current_request':{'id':cid,'state':current['state'],'version':2,'organization_id':None},
    'no_duplicated_organization':True,'not_in_pending':True,'unread_news':news['unread_count'],'email_for_current_request':'never_generated_before_fix_no_replay',
    'real_emails_during_fix':0,'administrative_email_jobs':0,'preserved_domain_tables':len(baseline['baseline']),
    'runtime':'local_live_test/mailgun','future_administrative_email_enabled':True,'worker':False}
(root/'runtime-notifications.json').write_text(json.dumps(report,indent=2));print(json.dumps(report))
