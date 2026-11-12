"""Read-only installed UX checks; never print tokens or make business decisions."""
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request,urlopen

import psycopg

sys.path.insert(0,'/app')
from app.auth import issue_access_token
from app.auth_repository import Membership


def main():
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
    assert os.environ.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.read_only=True
        actor=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
        assert actor
        expected=c.execute("SELECT count(*) FROM organization_reviews r LEFT JOIN organization_classifications m ON m.organization_id=r.organization_id WHERE r.state<>'approved' AND m.deleted_at IS NULL AND m.purged_at IS NULL").fetchone()[0]
        assert c.execute('SELECT count(*) FROM organization_review_history').fetchone()[0]==0,'Live administrative decisions changed'
        migration=c.execute("SELECT sha256 FROM hooklight_schema_migrations WHERE name='schema/061_create_organization_reviews.sql'").fetchone()[0]
    token=issue_access_token(Membership(actor[0],actor[1],None,None,'platform_admin',False),lifetime=120)
    def read(path):
        with urlopen(Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=20) as response:return json.load(response)
    rows=[];cursor=None
    while True:
        result=read('/v1/operator/resources/pending?'+urlencode({'scope':'global','include_tests':'true','include_requests':'true','limit':3,**({'cursor':cursor} if cursor else {})}))
        rows+=result['items'];cursor=result['next_cursor']
        if not cursor:break
    assert len(rows)==result['total'] and len({(row['kind'],row['id']) for row in rows})==len(rows)
    organizations=[row for row in rows if row['kind']=='organization']
    assert len(organizations)==expected and all(row['state']!='approved' for row in organizations)
    sample=organizations[0]['id'] if organizations else None
    if sample:
        review=read('/v1/operator/organizations/'+sample+'/review')
        assert review['state']=='pending' and review['history']==[]
        assert 'employee_count_estimate' in review and 'industry' in review and review['sites']
    directory=read('/v1/operator/organization-directory?limit=100')
    for order in ['employees_asc','employees_desc']:
        ordered=read('/v1/operator/organization-directory?limit=100&sort='+order)
        # Preserve the existing current/archived/trash grouping within each order.
        for rank in [0,1,2]:
            values=[row['employee_count_estimate'] for row in ordered['items'] if (2 if row['deleted_at'] else 1 if row['archived'] else 0)==rank]
            known=[value for value in values if value is not None]
            assert known==sorted(known,reverse=order=='employees_desc')
            assert values==known+[None]*(len(values)-len(known))
    for location in directory['locations'][:3]:
        filters={key:value for key,value in location.items() if value}
        filtered=read('/v1/operator/organization-directory?'+urlencode({'limit':100,**filters}))
        assert filtered['matched_total']>0
    if sample:
        try:urlopen('http://127.0.0.1:8010/v1/operator/organizations/'+sample+'/review',timeout=10)
        except HTTPError as error:assert error.code==401
        else:raise AssertionError('Unauthenticated review exposed')
    ready=read('/health/ready')
    result={'result':'PASS','read_only':True,'pending_total':len(rows),'organization_reviews_pending':len(organizations),'directory_total':directory['matched_total'],'mode':ready['mode'],'transport':ready['email_transport'],'migration_sha256':migration,'business_decisions':0}
    Path('/tmp/operator-ux-runtime.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))


if __name__=='__main__':main()
