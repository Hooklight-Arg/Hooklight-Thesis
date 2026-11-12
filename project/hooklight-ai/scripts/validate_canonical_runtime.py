"""B12 real LOCAL migration/preservation/HTTP. Never prints tokens or DSNs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request
from urllib.parse import urlencode

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from psycopg.rows import dict_row

from validate_campaign_metrics import snapshot

MIGRATION='043_create_canonical_reads.sql'


def schema(c):
    assert c.execute("SELECT count(*) FROM pg_policies WHERE policyname='b12_global_read' AND cmd='SELECT'").fetchone()[0]==9
    assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN (SELECT tablename FROM pg_policies WHERE policyname='b12_global_read') AND relrowsecurity AND relforcerowsecurity").fetchone()[0]==9
    assert c.execute("SELECT rolsuper,rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False,False)
    assert c.execute("SELECT prosecdef,proconfig FROM pg_proc WHERE proname='hooklight_read_authority'").fetchone()==(True,['search_path=pg_catalog, public, pg_temp'])
    assert c.execute("SELECT has_function_privilege('public','hooklight_read_authority(uuid,text)','EXECUTE')").fetchone()[0] is False
    assert c.execute("SELECT has_function_privilege('hooklight_rls_runtime','hooklight_read_authority(uuid,text)','EXECUTE')").fetchone()[0] is True
    assert c.execute("SELECT prosecdef FROM pg_proc WHERE proname='hooklight_global_read_allowed'").fetchone()[0] is False
    assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN ('campaign_delivery_attribution','campaign_event_attribution','campaign_receipt_attribution') AND 'security_invoker=true'=ANY(reloptions)").fetchone()[0]==3


def wf9(source):
    # Find the existing n8n DB through catalogs, read-only; no n8n execution/API.
    config=conninfo_to_dict(source)
    with psycopg.connect(make_conninfo(**{**config,'dbname':'postgres'})) as c:
        databases=[r[0] for r in c.execute("SELECT datname FROM pg_database WHERE NOT datistemplate AND datallowconn")]
    matches=[]
    for name in databases:
        with psycopg.connect(make_conninfo(**{**config,'dbname':name})) as c:
            c.read_only=True
            if c.execute("SELECT to_regclass('public.workflow_entity')").fetchone()[0]:
                matches+=c.execute('''SELECT id,name,active FROM workflow_entity
                    WHERE name LIKE 'Workflow 9%%' OR name ILIKE '%%Hooklight LOCAL Safe and Live%%' ''').fetchall()
    assert matches and all(not r[2] for r in matches), 'WF9 must stay inactive'
    return {'matching_workflows':len(matches),'WF9_active':False}


def state(source):
    from app.local_delivery_worker import local_delivery_worker_enabled
    assert not local_delivery_worker_enabled()
    with psycopg.connect(source) as c:
        c.read_only=True
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync','hooklight_schema_migrations') ORDER BY tablename")]
        rows=snapshot(c,tables)
        periodic=snapshot(c,['simulation_workbook_sync'])
        assert c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'hooklight_qa_b11_%'").fetchone()[0]==0
    return {'tables':rows,'periodic_workbook':periodic,'worker':False,
            'mode':os.getenv('HOOKLIGHT_MODE'),'transport':os.getenv('HOOKLIGHT_EMAIL_TRANSPORT'),**wf9(source)}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['capture','apply','check','install'],required=True)
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--baseline',type=Path,required=True)
    args=p.parse_args()
    sys.path.insert(0,'/app')
    source=os.environ['HOOKLIGHT_DATABASE_URL']
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local' and conninfo_to_dict(source)['dbname']=='hooklight_app'
    before=state(source)
    if args.mode=='capture':
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').glob('*.py')}
        before['runtime_hashes']=hashes
        args.baseline.write_text(json.dumps(before),encoding='utf-8')
        print(json.dumps({'baseline_saved':True,'tables':len(before['tables']),'worker':False,**wf9(source)}));return
    baseline=json.loads(args.baseline.read_text(encoding='utf-8'))
    assert before['tables']==baseline['tables'], [t for t in before['tables'] if before['tables'][t]!=baseline['tables'][t]]
    assert (before['mode'],before['transport'])==(baseline['mode'],baseline['transport'])
    text=(args.root/'sql/schema'/MIGRATION).read_text(encoding='utf-8')
    checksum=hashlib.sha256(text.encode()).hexdigest()
    if args.mode=='apply':
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)'); c.execute("SET LOCAL lock_timeout='5s'")
            for table in sorted(before['tables']):
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            c.execute('LOCK TABLE simulation_workbook_sync IN SHARE MODE')
            frozen=snapshot(c,list(before['tables'])+['simulation_workbook_sync'])
            old=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()
            if old:assert old[0]==checksum
            else:
                assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/042_create_email_revision_metrics.sql'
                c.execute(text)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',('schema/'+MIGRATION,checksum))
            assert snapshot(c,list(frozen))==frozen
            schema(c)
        print(json.dumps({'migration':MIGRATION,'sha256':checksum,'newly_applied':not bool(old),
            'tables_preserved':len(frozen),'backfill':0,'worker':False,**wf9(source)}));return
    if args.mode=='install':
        files=['auth.py','auth_repository.py','models.py','operator_repository.py','main.py','canonical_reads.py','canonical_api.py']
        backup=Path('/tmp/hooklight-b12-runtime-backup'); backup.mkdir(exist_ok=True)
        for name in files:
            path=Path('/app/app')/name
            if path.exists():
                assert hashlib.sha256(path.read_bytes()).hexdigest()==baseline['runtime_hashes'][name],name
        # All preconditions checked before any installed source mutation.
        for name in files:
            path=Path('/app/app')/name
            if path.exists():(backup/name).write_bytes(path.read_bytes())
            path.write_bytes((args.root/'api/app'/name).read_bytes())
        print(json.dumps({'installed':files,'backup':str(backup),'worker':False}));return
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    with psycopg.connect(source,row_factory=dict_row) as c:
        row=c.execute("SELECT id::text,email FROM app_users u WHERE is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
        assert row
        known_alerts={r['campaign_id'] for r in c.execute("SELECT campaign_id FROM live_test_runs WHERE state IN ('armed','reserved','accepted_unconfirmed','failed_or_uncertain')")}
        assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()['sha256']==checksum
    with psycopg.connect(source) as c:
        schema(c)
    installed=['auth.py','auth_repository.py','models.py','operator_repository.py','main.py','canonical_reads.py','canonical_api.py']
    assert all((Path('/app/app')/n).read_bytes()==(args.root/'api/app'/n).read_bytes() for n in installed)
    token=issue_access_token(Membership(row['id'],row['email'],None,None,'platform_admin',False))
    reads=0
    def get(path):
        nonlocal reads
        req=urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token})
        with urllib.request.urlopen(req,timeout=10) as response:
            assert response.status==200
            data=response.read();reads+=1
            return data if path.split('?')[0].endswith('.pdf') else json.loads(data)
    assert get('/health/ready')['status']=='ready'
    base='/v1/operator/resources'; scope='?scope=global'
    assert get('/v1/auth/me')['organization_id'] is None
    assert get(base+'/context'+scope)['organization_id'] is None
    orgs=get(base+'/organizations'+scope+'&include_tests=true')['items']
    campaigns=get(base+'/campaigns'+scope+'&include_tests=true')['items']
    assert len(orgs)>1 and len({c['organization_id'] for c in campaigns})>1
    summary=get(base+'/summary'+scope+'&include_tests=true')['counts']
    assert summary['organization']==len(orgs) and summary['campaign']==len(campaigns)
    emails=get(base+'/emails'+scope+'&include_tests=true')['items']; assert emails
    email=emails[0]; campaign=get(base+'/campaigns/'+email['campaign_id']+scope)
    detail=get(email['canonical_url']+scope)
    assert detail['id']==email['id'] and detail['organization_id']==campaign['organization_id']
    nested='/v1/operator/organizations/'+email['organization_id']+'/campaigns/'+email['campaign_id']
    assert get(nested+scope)==campaign
    assert get(nested+'/emails/'+email['id']+scope)['id']==email['id']
    revisions=get(base+'/revisions'+scope+'&include_tests=true&email_id='+email['id'])['items'];assert revisions
    assert get(revisions[0]['canonical_url']+scope)['email_id']==email['id']
    assert get(base+'/search'+scope+'&include_tests=true&'+urlencode({'search':campaign['name']}))['total']>=1
    activity=get(base+'/activity'+scope+'&include_tests=true')
    pending=get(base+'/pending'+scope+'&include_tests=true')
    assert known_alerts=={r['id'] for r in pending['items'] if r.get('reason')=='live_test_attention'}
    assert not any(k in json.dumps([activity,pending]) for k in ('"details"','"payload"','"recipient_email"','"actor_email"','"contact_email"'))
    # B11 metrics and closed legacy report keep their existing loaders/semantics.
    for c in campaigns:
        if c['metadata']['results_closed_at']:
            m=get(c['canonical_url']+scope+'&metrics=true')['metrics']
            assert m['schema_version']=='hooklight.metrics.v1'
            assert get(c['canonical_url']+'/report.pdf'+scope).startswith(b'%PDF')
    after=state(source)
    assert after['tables']==baseline['tables']
    assert (after['mode'],after['transport'])==(baseline['mode'],baseline['transport'])
    print(json.dumps({'running_http_reads':reads,'organizations':len(orgs),'campaigns':len(campaigns),
        'canonical_email_revision':True,'live_alerts':len(known_alerts),'tables_preserved':len(after['tables']),
        'migration_sha256':checksum,'periodic_workbook':{'before':baseline['periodic_workbook'],'after':after['periodic_workbook']},
        'runtime_files_match':installed,'RLS_grants_search_path_invoker':'PASS',
        'worker':False,**wf9(source),'external_calls':0,'new_real_rows':0}))


if __name__=='__main__':main()
