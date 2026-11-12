"""Read-only installed logo contract and assets; never expose access tokens."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import Request,urlopen

import psycopg

sys.path.insert(0,'/app')
from app.auth import issue_access_token
from app.auth_repository import Membership
from app.runtime_config import is_local_environment

assert is_local_environment()
assert os.environ.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    actor=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    assert actor
token=issue_access_token(Membership(actor[0],actor[1],None,None,'platform_admin',False),lifetime=60)
request=Request('http://127.0.0.1:8010/v1/operator/organization-directory?limit=2',headers={'Authorization':'Bearer '+token})
with urlopen(request,timeout=15) as response:
    data=json.load(response)
    assert response.status==200 and all('logo_data_url' in row for row in data['items'])
result={'read_only':True,'total_organizations':data['total'],'logo_contract':True,'worker_enabled':False,'assets':[]}
for name in ['intake.html','intake.css','intake.js','organization-directory.js','operator-flow.js','operator.css','operator.html']:
    url='/intake/'+name if name.startswith('intake') else '/operator/'+('' if name=='operator.html' else name)
    with urlopen('http://127.0.0.1:8010'+url,timeout=15) as response:
        body=response.read()
        assert response.status==200 and body==Path('/app/app/static',name).read_bytes()
        result['assets'].append({'file':name,'status':response.status,'sha256':hashlib.sha256(body).hexdigest()})
print(json.dumps(result))
