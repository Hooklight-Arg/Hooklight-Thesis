"""Read-only installed LOCAL queue checks. Never expose tokens or decide reviews."""
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request,urlopen

import psycopg

sys.path.insert(0,'/app')
from app.auth import issue_access_token
from app.auth_repository import Membership

def main():
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED']=='false'
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.read_only=True
        actor=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
        assert actor
        registered=c.execute("SELECT sha256 FROM hooklight_schema_migrations WHERE name='schema/063_create_pending_campaign_status.sql'").fetchone();assert registered
        history=c.execute('SELECT count(*) FROM organization_review_history').fetchone()[0]
    token=issue_access_token(Membership(actor[0],actor[1],None,None,'platform_admin',False),lifetime=180)
    def read(path,authorization=token):
        with urlopen(Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+authorization}),timeout=30) as response:return json.load(response)
    items=[];cursor=None;seen=set();pages=0
    while True:
        page=read('/v1/operator/resources/pending?'+urlencode({'scope':'global','include_tests':'true','include_requests':'true','include_archived':'false','limit':3,**({'cursor':cursor} if cursor else {})}))
        items+=page['items'];pages+=1;cursor=page['next_cursor']
        if not cursor:break
        assert cursor not in seen;seen.add(cursor)
    assert len(items)==page['total']
    assert all(i['waiting_since'] for i in items)
    assert not any(i['reason']=='live_test_attention' and i['state'] not in ['accepted_unconfirmed','failed_or_uncertain'] for i in items)
    assert all(i['metadata'].get('campaign_name') for i in items if i['kind']=='revision')
    assert all(i['metadata'].get('review_purpose') in ['new_organization','authorization_renewal'] for i in items if i['kind'] in ['request','intake'])
    organizations=[i for i in items if i['kind']=='organization']
    if organizations:
        detail=read('/v1/operator/organizations/'+organizations[0]['id']+'/review');assert all(k in detail for k in ['state','version','history','sites','employee_count_estimate'])
    campaign_reads=0
    for item in [i for i in items if i['kind']=='campaign' and i['reason']=='campaign_schedule_review'][:2]:
        scoped=issue_access_token(Membership(actor[0],actor[1],item['organization_id'],item['organization_name'],'platform_admin',False),lifetime=120)
        for suffix in ['settings','execution-selection','schedule']:
            data=read('/v1/operator/campaigns/'+item['campaign_id']+'/'+suffix,scoped);assert isinstance(data,dict)
        campaign_reads+=1
    ready=read('/health/ready');assert ready['environment']=='local'
    Path('/tmp/pending-runtime-rows.json').write_text(json.dumps(items))
    result={'status':'PASS','read_only':True,'canonical_rows':len(items),'pages_read':pages,'organization_reviews':len(organizations),'campaign_details_read':campaign_reads,
            'review_history_rows':history,'migration_sha256':registered[0],'mode':ready['mode'],'transport':ready['email_transport'],'business_decisions':0}
    Path('/tmp/pending-runtime-check.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

if __name__=='__main__':main()
