"""Read-only installed profile/options/assets checks; never submit a real creation."""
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
from app.organization_form import organization_form_options

assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    before=conn.execute('SELECT count(*) FROM organizations').fetchone()[0]
    person=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    assert conn.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND table_name='organizations' AND column_name='department'").fetchone()==(1,)
    assert conn.execute("SELECT has_function_privilege('public','hooklight_create_manual_organization_profile(uuid,uuid,text,text,text,text,text,text,text)','EXECUTE')").fetchone()==(False,)
token=issue_access_token(Membership(person[0],person[1],None,None,'platform_admin',False),lifetime=60)
def get(path):
    with urlopen(Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=15) as response:
        assert response.status==200
        return json.load(response)
assert get('/v1/operator/organization-directory/form-options')==organization_form_options()
assert len(get('/v1/operator/organization-directory?limit=15')['items'])<=15
schema=get('/openapi.json')['components']['schemas']['OrganizationCreateInput']
assert {'country','province','department','logo_data_url'}.issubset(schema['properties'])
assets=[]
for name in ['operator.html','operator.css','operator-workspace.js','organization-directory.js']:
    with urlopen('http://127.0.0.1:8010/operator/'+('' if name=='operator.html' else name),timeout=15) as response:
        content=response.read();assert content==Path('/app/app/static',name).read_bytes()
        assets.append({'file':name,'sha256':hashlib.sha256(content).hexdigest()})
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    assert conn.execute('SELECT count(*) FROM organizations').fetchone()[0]==before
print(json.dumps({'status':'PASS','read_only':True,'real_creations':0,'profile_options_match':True,'schema_ready':True,'assets':assets}))
