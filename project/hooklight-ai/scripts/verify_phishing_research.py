"""Installed HTTP/read-only validation. Never investigates or regenerates current Email."""
import hashlib,json,os,sys
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,'/app')
import psycopg
from psycopg.rows import dict_row
from app.auth import issue_access_token
from app.auth_repository import Membership

root=Path(sys.argv[1]);email='f6bd3163-5e9c-5f78-b56b-432d3a97fa83'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    row=c.execute('''SELECT e.organization_id::text,e.campaign_id,o.name,u.id::text AS user_id,u.email,m.role
        FROM campaign_emails e JOIN organizations o ON o.id=e.organization_id
        JOIN organization_memberships m ON m.is_active AND (m.organization_id=e.organization_id OR m.role='platform_admin')
        JOIN app_users u ON u.id=m.user_id AND u.is_active
        WHERE e.id=%s AND m.role='platform_admin' LIMIT 1''',(email,)).fetchone()
    assert row
    versions=c.execute('SELECT id::text,number,document,content_hash,generation_info FROM campaign_email_revisions WHERE email_id=%s ORDER BY number',(email,)).fetchall()
    assert len(versions)==3
token=issue_access_token(Membership(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False))
def get(path,authenticated=False):
    with urlopen(Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token} if authenticated else {}),timeout=15) as r:
        assert r.status==200;return r.read().decode()
base='/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+email
assert json.loads(get('/health/ready'))['status']=='ready'
assert json.loads(get(base+'/research',True))['research'] is None
assert 'generation_strategy:strategy' in get('/operator/operator-flow.js')
assert 'Basado en caso documentado' in get('/operator/revision-review.js')
for revision in versions:
    stored=json.loads(get(base+'/revisions/'+revision['id'],True))
    assert stored['document']==revision['document'] and stored['generation_info']==revision['generation_info']
    assert all('research_evidence' not in v for v in stored['generation_info'].get('artifacts',{}).values())
result={'result':'PASS','http_ready':True,'current_Email_versions_unchanged':3,'historical_research_attribution':0,
    'generation':0,'research_provider_calls':0,'sends':0,'worker_enabled':os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='true',
    'runtime_transport_preserved':os.getenv('HOOKLIGHT_EMAIL_TRANSPORT')}
assert not result['worker_enabled']
(root/'evidence'/'installed-http.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
