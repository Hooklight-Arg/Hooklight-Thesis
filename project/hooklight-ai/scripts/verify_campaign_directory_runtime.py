"""Read-only LOCAL check: aggregate parity, authorization, HTTP and unchanged data."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import psycopg
from psycopg import sql

sys.path.insert(0,'/app')
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.canonical_reads import detail
from app.operator_repository import OperatorRepositoryError

ROOT=Path(os.getenv('HOOKLIGHT_CAMPAIGN_QA_ROOT','/tmp/hooklight-campaign-directory-backup'))


def snapshot():
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        conn.read_only=True
        names=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync','hooklight_schema_migrations') ORDER BY tablename")]
        result={}
        for name in names:
            rows=conn.execute(sql.SQL('SELECT to_jsonb(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(name))).fetchall()
            result[name]={'count':len(rows),'hash':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
        return result


assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
if sys.argv[1]=='capture':
    ROOT.mkdir(exist_ok=True)
    (ROOT/'data-before.json').write_text(json.dumps(snapshot()))
    print(json.dumps({'status':'captured','tables':len(json.loads((ROOT/'data-before.json').read_text()))}))
    sys.exit()

from app.campaign_directory import directory, EVIDENCE
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.read_only=True
    user=conn.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') ORDER BY u.id LIMIT 1").fetchone()
    memberships=conn.execute("SELECT u.id::text,u.email,m.organization_id::text,o.name,m.role FROM organization_memberships m JOIN app_users u ON u.id=m.user_id JOIN organizations o ON o.id=m.organization_id WHERE u.is_active AND m.is_active AND m.role IN ('campaign_manager','approver','analyst') LIMIT 3").fetchall()
    # Exercise the production SQL with synthetic relational inputs, without writing any table.
    import re
    fixtures="""WITH fixture_campaigns(id,organization_id,authorization_id,start_date,results_closed_at,results_close_at,status) AS (
      VALUES ('r','org','authorization','2026-10-01'::timestamptz,'2026-10-15'::timestamptz,NULL::timestamptz,'running'),
             ('d','org','authorization',NULL::timestamptz,NULL::timestamptz,NULL::timestamptz,'draft'),
             ('c','org','authorization','2026-10-01'::timestamptz,NULL::timestamptz,NULL::timestamptz,'cancelled'),
             ('k','org','authorization','2026-10-01'::timestamptz,'2026-10-15'::timestamptz,NULL::timestamptz,'completed')
    ), fixture_participants(id,organization_id,intake_submission_id,consent,recipient_type) AS (
      VALUES ('p1','org','authorization',true,'individual'),('p2','org','authorization',true,'individual'),('p3','org','authorization',true,'shared_mailbox')
    ), fixture_campaign_email_recipient_sets(id,version,organization_id,campaign_id,email_id) AS (
      VALUES ('set',1,'org','d','email'),('set',2,'org','d','email')
    ), fixture_campaign_email_recipient_members(set_id,set_version,participant_id,recipient_type) AS (
      VALUES ('set',1,'p1','individual'),('set',2,'p2','individual'),('set',2,'p3','shared_mailbox')
    ), fixture_campaign_delivery_attribution(campaign_id,organization_id,delivery_id,participant_id,recipient_type,recipient_key,sent_at) AS (
      VALUES ('r','org','d1','p1','individual','one','2026-10-02'::timestamptz),
             ('r','org','d2','p1','individual','one','2026-10-03'::timestamptz),
             ('r','org','d3','p2','individual','two',NULL::timestamptz),
             ('r','org','d4','p3','shared_mailbox','shared','2026-10-03'::timestamptz),
             ('c','org','d5','p1','individual','one','2026-10-03'::timestamptz),
             ('k','org','d6','p1','individual','one','2026-10-03'::timestamptz)
    ), fixture_campaign_event_attribution(campaign_id,organization_id,delivery_id,event_type,event_at) AS (
      VALUES ('r','org','d1','click','2026-10-03'::timestamptz),('r','org','d1','click','2026-10-03'::timestamptz),
             ('r','org','d2','open','2026-10-03'::timestamptz),('r','org','d2','open','2026-10-20'::timestamptz),
             ('r','org','d3','click','2026-10-03'::timestamptz),('c','org','d5','click','2026-10-03'::timestamptz),
             ('k','org','d6','click','2026-10-03'::timestamptz),('k','org','d6','click','2026-10-03'::timestamptz)
    ), """
    fixture_sql=EVIDENCE.replace('WITH cs AS','cs AS').replace('%s::uuid','%s::text')
    for table in ['campaigns','participants','campaign_email_recipient_sets','campaign_email_recipient_members','campaign_delivery_attribution','campaign_event_attribution']:
        fixture_sql=re.sub(r'\b(FROM|JOIN) '+table+r'\b',r'\1 fixture_'+table,fixture_sql)
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(fixtures+fixture_sql,('org',))
        facts={r['id']:r for r in cur.fetchall()}
    assert facts['r']['participants']==2 and facts['r']['click_rate']==50 and facts['r']['open_rate']==50, facts
    assert facts['d']['participants']==1 and facts['d']['click_rate'] is None
    assert facts['c']['click_rate'] is None
    assert facts['k']['click_rate']==100 and facts['k']['open_rate']==100

actor=AuthPrincipal(user[0],user[1],None,None,'platform_admin',False)
all_rows=directory(actor,scope='global',limit=100)['items']
checked=0
for row in all_rows:
    metric=detail(actor,'campaign',row['id'],scope='global',metrics=True)['metrics']['total']
    for click in (r for r in metric['rates'] if r['metric']=='clicked_unique'):
        opened=next(r for r in metric['rates'] if r['metric']=='opened_unique' and r['unit']==click['unit'] and r['population']==click['population'])
        assert opened['denominator']==click['denominator'] and opened['numerator']>=click['numerator']
    if row['click_rate'] is not None:
        assert row['open_rate']>=row['click_rate']
    for field,key in [('click_rate','clicked_unique'),('open_rate','opened_unique')]:
        rate=next((r['percent'] for r in metric['rates'] if r['metric']==key and r['unit']=='unique_recipients' and r['population']=='accepted'),None)
        assert row[field]==(rate if row['state'] in ('running','completed') else None), (row['state'],field)
    checked+=1
if all_rows:
    owner=all_rows[0]['organization_id']
    filtered=directory(actor,scope='global',organization_id=owner,limit=100)
    assert all(r['organization_id']==owner for r in filtered['items'])
    for sort in ['newest','oldest','clicks_desc','clicks_asc','opens_desc','opens_asc','participants_desc','participants_asc']:
        directory(actor,scope='global',sort=sort,limit=1)
for uid,email,owner,name,role in memberships:
    member=AuthPrincipal(uid,email,owner,name,role,False)
    scoped=directory(member,scope='organization',limit=100)
    assert all(r['organization_id']==owner for r in scoped['items'])
    try: directory(member,scope='global')
    except OperatorRepositoryError as e: assert e.status_code==403
    else: raise AssertionError('global scope escaped')

if sys.argv[1]=='http':
    token=issue_access_token(Membership(user[0],user[1],None,None,'platform_admin',False),lifetime=120)
    def read(params):
        req=Request('http://127.0.0.1:8010/v1/operator/campaign-directory?'+urlencode(params,doseq=True),headers={'Authorization':'Bearer '+token})
        with urlopen(req,timeout=30) as response:return json.load(response)
    response=read({'scope':'global','limit':15})
    assert response['total']>=len(response['items'])
    filtered=read({'scope':'global','states':['draft','approved'],'sort':'participants_desc','limit':10})
    assert all(r['state'] in ('draft','approved') for r in filtered['items'])
    for asset in ['campaign-directory.js','operator-navigation.js','operator.css','']:
        with urlopen('http://127.0.0.1:8010/operator/'+asset,timeout=10) as response:
            body=response.read()
        assert body==Path('/app/app/static/'+(asset or 'operator.html')).read_bytes()

before=json.loads((ROOT/'data-before.json').read_text())
after=snapshot()
assert before==after, [name for name in before if before[name]!=after.get(name)]
print(json.dumps({'status':'PASS','campaigns_compared_with_B11':checked,'member_scopes_checked':len(memberships),
    'synthetic_SQL':'duplicates, shared mailboxes, unaccepted clicks, period, latest recipient scope, cancelled',
    'tables_unchanged':len(before),'mode':os.environ['HOOKLIGHT_MODE'],'worker_enabled':False,'http_checked':sys.argv[1]=='http'}))
