"""Read-only LOCAL activity check. No token, names or addresses in the output."""
import json
import os
import sys
from urllib.parse import urlencode
from urllib.request import Request,urlopen
import psycopg

sys.path.insert(0,'/app')
from app.auth import issue_access_token
from app.auth_repository import Membership
from app.runtime_config import is_local_environment,hooklight_mode

assert is_local_environment()
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    person=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    assert person
    actions=[row[0] for row in conn.execute('SELECT DISTINCT action FROM security_audit_logs ORDER BY action')]
token=issue_access_token(Membership(person[0],person[1],None,None,'platform_admin',False),lifetime=60)

def read(**params):
    request=Request('http://127.0.0.1:8010/v1/operator/resources/activity?'+urlencode({'scope':'global',**params}),headers={'Authorization':'Bearer '+token})
    with urlopen(request,timeout=20) as response:
        assert response.status==200
        result=json.load(response)
    assert len(result['items'])<=int(params.get('limit',50))
    for item in result['items']:
        assert isinstance(item['resource_type'],str)
        assert set(item['event_context'])<={'recipient_count','persisted','intentions','stopped_deliveries','brands','systems_for_organization','draft_count','previous_name','name','choice'}
        assert not {'event_facts','details','actor_email','contact_email','recipient_email','notes','token'} & set(item)
    return result

initial=read(include_archived='true',include_tests='false',limit=5)
all_items=read(include_archived='true',include_tests='true',limit=100)
first=read(include_archived='true',limit=2)
if first['next_cursor']:
    second=read(include_archived='true',limit=2,cursor=first['next_cursor'])
    assert not {row['id'] for row in first['items']} & {row['id'] for row in second['items']}
if initial['items']:
    owner=initial['items'][0]['organization_id']
    filtered=read(include_archived='true',organization_id=owner,limit=5)
    assert all(row['organization_id']==owner for row in filtered['items'])
print(json.dumps({'status':'PASS','read_only':True,'recent_checked':len(initial['items']),
    'history_checked':len(all_items['items']),'registered_actions':actions,
    'environment':'local','mode':hooklight_mode(),
    'worker_enabled':os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')}))
