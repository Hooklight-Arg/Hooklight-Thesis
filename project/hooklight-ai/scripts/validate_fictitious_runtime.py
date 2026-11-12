"""LOCAL installation/preservation evidence. Never activates, sends or resets guards."""
import hashlib
import json
import os
from pathlib import Path
from collections import Counter
import sys
import psycopg
from psycopg.conninfo import conninfo_to_dict,make_conninfo

BASE=Path('/tmp/fictional-before.json')
RESULT=Path('/tmp/fictional-runtime-result.json')


def snapshot():
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.read_only=True;c.isolation_level=psycopg.IsolationLevel.REPEATABLE_READ
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'simulation_workbook_sync' ORDER BY tablename")]
        rows={}
        for table in tables:
            rows[table]=[hashlib.sha256(r[0].encode()).hexdigest() for r in c.execute('SELECT row_to_json(t)::text FROM "'+table+'" t ORDER BY row_to_json(t)::text')]
        guards={name:hashlib.sha256(source.encode()).hexdigest() for name,source in c.execute("SELECT proname,pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND proname ILIKE '%guard%'")}
    config=conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL']);workflows=[]
    with psycopg.connect(make_conninfo(**{**config,'dbname':'postgres'})) as c:
        c.read_only=True;names=[r[0] for r in c.execute("SELECT datname FROM pg_database WHERE NOT datistemplate AND datallowconn")]
    for name in names:
        with psycopg.connect(make_conninfo(**{**config,'dbname':name})) as c:
            c.read_only=True
            if c.execute("SELECT to_regclass('public.workflow_entity')").fetchone()[0]:
                workflows += [bool(r[0]) for r in c.execute("SELECT active FROM workflow_entity WHERE name LIKE 'Workflow 9%%' OR name ILIKE '%%Hooklight LOCAL Safe and Live%%'")]
    return {'tables':rows,'guard_functions':guards,'WF9_active':workflows}


def baseline():
    assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
    BASE.write_text(json.dumps(snapshot(),indent=2))
    print(json.dumps({'baseline':'saved','tables':len(json.loads(BASE.read_text())['tables'])}))


def preserve():
    before=json.loads(BASE.read_text());current=snapshot()
    assert current['guard_functions']==before['guard_functions']
    assert current['WF9_active']==before['WF9_active'] and not any(current['WF9_active'])
    result={}
    for table,rows in before['tables'].items():
        remaining=Counter(rows)-Counter(current['tables'][table]);assert not remaining,('Original rows changed',table,len(remaining))
        result[table]={'original_rows_preserved':len(rows),'new_rows':len(current['tables'][table])-len(rows)}
    return result,current


def apply():
    assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
    assert conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])['dbname']=='hooklight_app'
    preserve();source=Path(sys.argv[2]).read_bytes();name='schema/045_create_institutional_request_inbox.sql';digest=hashlib.sha256(source).hexdigest()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.execute("SET LOCAL lock_timeout='5s'")
        stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
        if stored:assert stored[0]==digest
        else:
            c.execute(source.decode());c.execute(source.decode())
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
    rows,_=preserve();RESULT.write_text(json.dumps({'migration':'PASS','sha256':digest,'backfill':0,'preservation':rows},indent=2));print(json.dumps({'migration':'PASS','backfill':0,'sha256':digest}))


def check():
    rows,current=preserve()
    assert os.getenv('HOOKLIGHT_MODE')=='local_safe' and os.getenv('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
    assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
    assert os.getenv('HOOKLIGHT_LIVE_TEST_SEND_ENABLED')=='false'
    protected=['live_test_send_guard','live_test_runs','live_test_authorizations','mailgun_webhook_receipts','organization_entitlements','email_ai_analyses']
    for t in protected:assert rows[t]['new_rows']==0
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.read_only=True
        before=json.loads(BASE.read_text())
        mailgun_hashes=[hashlib.sha256(r[0].encode()).hexdigest() for r in c.execute("SELECT row_to_json(d)::text FROM campaign_deliveries d WHERE transport='mailgun'")]
        assert not Counter(mailgun_hashes)-Counter(before['tables']['campaign_deliveries'])
        counters=c.execute("SELECT transport,status,count(*) FROM campaign_deliveries GROUP BY transport,status ORDER BY transport,status").fetchall()
        assert c.execute("SELECT count(*) FROM pg_roles WHERE rolname='hooklight_rls_runtime' AND NOT rolsuper AND NOT rolbypassrls AND NOT rolinherit").fetchone()==(1,)
    result={'result':'PASS','original_tables_preserved':len(rows),'preservation':rows,'guard_functions_preserved':True,
        'WF9_active':current['WF9_active'],'mode':'local_safe','transport':'mailpit','worker':False,'external_send_enabled':False,
        'delivery_counters':counters,'external_emails_added':0,'guard_consumed_reset':0}
    RESULT.write_text(json.dumps(result,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='preservation'}))


if __name__=='__main__':{'baseline':baseline,'apply':apply,'check':check}[sys.argv[1]]()
