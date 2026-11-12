"""Read-only installed API check. Never print or persist an access token."""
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
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    person=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    assert person
token=issue_access_token(Membership(person[0],person[1],None,None,'platform_admin',False),lifetime=60)
result={'read_only':True,'queries':[],'assets':[]}
for query in ['limit=2','search=not-a-real-organization-xyz&sort=newest','active_campaigns=yes','status=archived','status=trash','limit=10&offset=10','sort=name_desc&limit=6','sort=campaigns_desc&limit=6','sort=campaigns_asc&limit=6','completed_campaigns=yes','completed_campaigns=no','completed_campaigns=yes&active_campaigns=no','campaign_states=running&campaign_states=scheduled','campaign_states=none','needs_attention=true&limit=6','industries=Educaci%C3%B3n&industries=Salud&statuses=current&statuses=archived&status=all']:
    req=Request('http://127.0.0.1:8010/v1/operator/organization-directory?'+query,headers={'Authorization':'Bearer '+token})
    with urlopen(req,timeout=15) as response:
        data=json.load(response)
        assert response.status==200 and len(data['items'])<=data['limit']
        assert all(isinstance(row['completed_campaigns'],int) and 0<=row['completed_campaigns']<=row['campaigns'] for row in data['items'])
        assert all(row['preparation_campaigns']+row['running_campaigns']+row['completed_campaigns']+row['cancelled_campaigns']==row['campaigns'] for row in data['items'])
        if 'campaign_states=running&campaign_states=scheduled' in query:assert all(row['campaign_status_counts'].get('running',0)>0 or row['campaign_status_counts'].get('scheduled',0)>0 for row in data['items'])
        if 'campaign_states=none' in query:assert all(row['campaigns']==0 for row in data['items'])
        if 'completed_campaigns=yes' in query:assert all(row['completed_campaigns']>0 for row in data['items'])
        if 'completed_campaigns=no' in query:assert all(row['completed_campaigns']==0 for row in data['items'])
        rank=lambda row:2 if row['deleted_at'] else 1 if row['archived'] else 0
        assert [rank(row) for row in data['items']]==sorted(rank(row) for row in data['items'])
        if 'sort=campaigns_' in query:
            for group in [0,1,2]:
                values=[row['campaigns'] for row in data['items'] if rank(row)==group]
                assert values==sorted(values,reverse='sort=campaigns_desc' in query)
        if query=='limit=2':sample=next((row for row in data['items'] if not row['deleted_at']),None)
        result['queries'].append({'query':query,'status':response.status,'returned':len(data['items']),'matched_total':data['matched_total'],'total':data['total']})
if sample:
    for stage,count_field,states in [('preparation','preparation_campaigns',['draft','approved','scheduled']),('running','running_campaigns',['running']),('completed','completed_campaigns',['completed']),('cancelled','cancelled_campaigns',['cancelled'])]:
        request=Request('http://127.0.0.1:8010/v1/operator/organization-directory/'+sample['id']+'/campaigns?stage='+stage,headers={'Authorization':'Bearer '+token})
        with urlopen(request,timeout=15) as response:
            campaigns=json.load(response)
            assert campaigns['total']==sample[count_field] and all(row['state'] in states for row in campaigns['items'])
            result['queries'].append({'stage':stage,'status':response.status,'returned':len(campaigns['items']),'total':campaigns['total']})
for name in ['organization-directory.js','operator-workspace.js','operator-navigation.js','operator.js','operator.css','operator.html']:
    with urlopen('http://127.0.0.1:8010/operator/'+('' if name=='operator.html' else name),timeout=15) as response:
        body=response.read()
        assert body==Path('/app/app/static',name).read_bytes()
        result['assets'].append({'file':name,'status':response.status,'sha256':hashlib.sha256(body).hexdigest()})
print(json.dumps(result))
