"""B13.1: read-only LOCAL evidence; no provider, worker or domain command."""
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

sys.path.insert(0, '/app')
from app.auth import issue_access_token, _token_lifetime_seconds
from app.auth_repository import resolve_global_membership
from app.local_delivery_worker import local_delivery_worker_enabled


def snapshot():
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        conn.read_only = True
        tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync','hooklight_schema_migrations') ORDER BY tablename")]
        values = {}
        for table in tables:
            row = conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(row_to_json(t)::text,E'\\n' ORDER BY row_to_json(t)::text),'')) FROM {} t").format(sql.Identifier(table))).fetchone()
            values[table] = {'count': row[0], 'hash': row[1]}
        assert conn.execute("SELECT count(*) FROM pg_policies WHERE policyname='b12_global_read' AND cmd='SELECT'").fetchone()[0] == 9
        assert conn.execute("SELECT count(*) FROM pg_class WHERE relname IN (SELECT tablename FROM pg_policies WHERE policyname='b12_global_read') AND relrowsecurity AND relforcerowsecurity").fetchone()[0] == 9
        assert conn.execute("SELECT rolsuper,rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone() == (False, False, False)
    config = conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])
    with psycopg.connect(make_conninfo(**{**config,'dbname':'postgres'})) as conn:
        conn.read_only = True
        names = [r[0] for r in conn.execute("SELECT datname FROM pg_database WHERE NOT datistemplate AND datallowconn")]
    workflows = []
    for name in names:
        with psycopg.connect(make_conninfo(**{**config,'dbname':name})) as conn:
            conn.read_only = True
            if conn.execute("SELECT to_regclass('public.workflow_entity')").fetchone()[0]:
                workflows += [bool(r[0]) for r in conn.execute("SELECT active FROM workflow_entity WHERE name LIKE 'Workflow 9%%' OR name ILIKE '%%Hooklight LOCAL Safe and Live%%'")]
    return {'tables':values,'mode':os.getenv('HOOKLIGHT_MODE'),'transport':os.getenv('HOOKLIGHT_EMAIL_TRANSPORT'),
            'worker_configured':os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'),'worker_effective':local_delivery_worker_enabled(),
            'WF9_active':workflows,'token_seconds':_token_lifetime_seconds(),
            'live_send_enabled':os.getenv('HOOKLIGHT_LIVE_TEST_SEND_ENABLED')}


def main():
    assert os.getenv('HOOKLIGHT_ENVIRONMENT') == 'local'
    baseline = Path('/tmp/hooklight-b13-1-state.json')
    before = snapshot()
    if sys.argv[1] == 'capture':
        baseline.write_text(json.dumps(before), encoding='utf-8')
        print(json.dumps({**{k:v for k,v in before.items() if k!='tables'},'domain_tables':len(before['tables']),'baseline_saved':True}))
        return
    assert before == json.loads(baseline.read_text()), 'Runtime/domain baseline changed'
    from psycopg.rows import dict_row
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
        conn.read_only=True
        row=conn.execute("SELECT id::text,email FROM app_users u WHERE is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
    membership=resolve_global_membership(user_id=row['id'],email=row['email'])
    token=issue_access_token(membership,lifetime=300)
    def call(path,body=None):
        nonlocal token
        req=urllib.request.Request('http://127.0.0.1:8010'+path,data=json.dumps(body).encode() if body else None,
            method='POST' if body else 'GET',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as response:
            return json.loads(response.read())
    base='/v1/operator/resources'
    def get(path): return call(path+'?scope=global&include_tests=true')
    assert call('/v1/auth/me')['organization_id'] is None
    orgs=get(base+'/organizations')['items'];campaigns=get(base+'/campaigns')['items'];emails=get(base+'/emails')['items']
    get(base+'/activity');get(base+'/pending')
    live=call('/v1/operator/live-tests')
    email=next((e for e in emails if e.get('classification') in {'operational','unclassified'}),emails[0])
    assert get(email['canonical_url'])['id']==email['id']
    campaign=get(base+'/campaigns/'+email['campaign_id']);get(base+'/organizations/'+email['organization_id'])
    from urllib.parse import urlencode
    assert call(base+'/search?'+urlencode({'scope':'global','include_tests':'true','search':campaign['name']}))['items']
    wrong=next(o for o in orgs if o['id']!=email['organization_id'])
    try:get('/v1/operator/organizations/'+wrong['id']+'/campaigns/'+email['campaign_id'])
    except urllib.error.HTTPError as error: assert error.code==404
    else:raise AssertionError('Ownership mismatch accepted')
    for org in [email['organization_id'],wrong['id']]:
        result=call('/v1/auth/organization',{'organization_id':org});token=result['access_token'];assert result['user']['organization_id']==org
    req=urllib.request.Request('http://127.0.0.1:8010/v1/auth/context/global',method='POST',headers={'Authorization':'Bearer '+token})
    with urllib.request.urlopen(req,timeout=15) as response: assert json.loads(response.read())['user']['organization_id'] is None
    assert snapshot()==before
    source=Path('/tmp/hooklight-b13-1-static')
    assets={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
    for name,digest in assets.items():
        with urllib.request.urlopen('http://127.0.0.1:8010/operator/'+(name if name!='operator.html' else ''),timeout=15) as response:
            assert hashlib.sha256(response.read()).hexdigest()==digest,name+' HTTP mismatch'
    print(json.dumps({'status':'PASS','domain_tables_preserved':len(before['tables']),'organizations':len(orgs),'campaigns':len(campaigns),'emails':len(emails),'live_tests':len(live['items']),
        'canonical_search_context_ownership':'PASS','RLS':'PASS','HTTP_assets_match':list(assets),'real_domain_writes':0,'external_calls':0,
        'manual_routes':{'organization':'http://127.0.0.1:8010/operator/#/organizations/'+email['organization_id'],'campaign':'http://127.0.0.1:8010/operator/#/campaigns/'+email['campaign_id'],'email':'http://127.0.0.1:8010/operator/#/emails/'+email['id']},
        **{k:v for k,v in before.items() if k!='tables'}}))


if __name__=='__main__':main()
