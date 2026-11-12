"""Read-only LOCAL endpoint check: explain blockers without changing consent."""
from collections import Counter
import json
import os
from pathlib import Path
import sys
from urllib.request import Request,urlopen

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0,'/app')
from app.auth import issue_access_token
from app.auth_repository import Membership

assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
    conn.read_only=True
    user=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    organizations=conn.execute("SELECT o.id::text,o.name FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id WHERE m.deleted_at IS NULL AND m.purged_at IS NULL AND NOT COALESCE(m.archived,false) AND COALESCE(m.classification,'unclassified') IN ('operational','unclassified')").fetchall()
counts=Counter()
for org in organizations:
    token=issue_access_token(Membership(user['id'],user['email'],org['id'],org['name'],'platform_admin',False),lifetime=120)
    request=Request('http://127.0.0.1:8010/v1/operator/organizations/'+org['id']+'/campaign-options',headers={'Authorization':'Bearer '+token})
    with urlopen(request,timeout=15) as response: data=json.load(response)
    assert data['organization']['id']==org['id']
    code=data['authorization_availability']['code'];counts[code]+=1
    if code=='ready': assert data['authorizations']
    else: assert not data['authorizations'] and code in {'missing','expired','review_required','unavailable'}
    if code=='expired': assert data['authorization_availability']['latest_end']
for file in ['campaign-create.js','operator.css','operator.html']:
    with urlopen('http://127.0.0.1:8010/operator/'+('' if file=='operator.html' else file),timeout=10) as response:
        assert response.read()==(Path('/app/app/static')/file).read_bytes()
summary={'status':'PASS','organizations_checked':len(organizations),'authorization_statuses':dict(counts),'raw_data_writes':0}
Path('/tmp/hooklight-campaign-authorization-diagnosis-backup/result.json').write_text(json.dumps(summary))
print(json.dumps(summary))
