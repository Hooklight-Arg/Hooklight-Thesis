"""Additive LOCAL installation/verification; never generates or dispatches messages."""
import argparse,hashlib,json,os,sys
from pathlib import Path
import psycopg
from psycopg import sql
sys.path.insert(0,str(Path(__file__).parent))
from validate_phishing_research import snapshot

parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--verify',action='store_true');args=parser.parse_args()
assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
baseline=args.root/'evidence'/'installation-baseline.json';migration=args.root/'sql/schema/049_create_documented_phishing_research.sql'
name='schema/'+migration.name;digest=hashlib.sha256(migration.read_bytes()).hexdigest()
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
    assert c.execute('SELECT current_database()').fetchone()[0]=='hooklight_app'
    if args.verify:
        saved=json.loads(baseline.read_text());current=snapshot(c)
        assert {t:current[t] for t in saved['tables']}==saved['tables'],[t for t in saved['tables'] if current[t]!=saved['tables'][t]]
        assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()[0]==digest
        assert c.execute("SELECT count(*) FROM pg_database WHERE datname LIKE 'hooklight_qa_research_%'").fetchone()[0]==0
        print(json.dumps({'result':'PASS','preserved_tables':len(saved['tables']),'current_Email_and_QA':'unchanged','temporary_databases':0}))
    else:
        c.execute('SELECT pg_advisory_xact_lock(742391)');c.execute("SET LOCAL lock_timeout='5s'")
        before=snapshot(c);before.pop('hooklight_schema_migrations',None)
        for table in before:c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
        prior=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
        if prior:assert prior[0]==digest
        else:
            assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/048_create_operator_notifications.sql'
            c.execute(migration.read_text());c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        after=snapshot(c)
        assert {t:after[t] for t in before}==before
        baseline.write_text(json.dumps({'tables':before,'migration':name,'sha256':digest},indent=2),encoding='utf-8')
        print(json.dumps({'result':'PASS','migration':name,'existing_tables_preserved':len(before),'historical_backfill':0,'generation':0,'sends':0}))
