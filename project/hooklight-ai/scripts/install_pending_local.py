"""Bounded LOCAL pending queue installation, with isolated query QA and evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import urlopen

FILES=['canonical_reads.py','static/operator-navigation.js','static/operator-flow.js','static/operator.css','static/operator.html']
MIGRATION='063_create_pending_campaign_status.sql'
REMOTE='/tmp/hooklight-pending-20261022'
digest=lambda data:hashlib.sha256(data).hexdigest()

def runtime_apply(package):
    import psycopg
    from psycopg import sql
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED']=='false'
    assert urlparse(os.environ['HOOKLIGHT_DATABASE_URL']).path=='/hooklight_app'
    expected=json.loads((package/'expected.json').read_text())
    for name in FILES:
        actual=digest((Path('/app/app')/name).read_bytes())
        assert actual in {expected['runtime_files'][name],digest((package/'source/app'/name).read_bytes())},'Concurrent runtime change: '+name
    migration=(package/MIGRATION).read_bytes();name='schema/'+MIGRATION
    def snapshot(c,tables):
        values={}
        for table in tables:
            values[table]=c.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(h,'|' ORDER BY h),'')) FROM (SELECT md5(to_jsonb(t)::text) h FROM public.{} t) r").format(sql.Identifier(table))).fetchone()
        return values
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.execute('SELECT pg_advisory_xact_lock(742391)');c.execute("SET LOCAL lock_timeout='5s'")
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'hooklight_schema_migrations' ORDER BY tablename")]
        for table in tables:c.execute(sql.SQL('LOCK TABLE public.{} IN SHARE MODE').format(sql.Identifier(table)))
        before=snapshot(c,tables);stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
        if stored:assert stored[0]==digest(migration),'Installed migration differs'
        else:
            c.execute(migration.decode(),prepare=False)
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest(migration)))
        assert snapshot(c,tables)==before,'Business data changed'
    for name in FILES:
        dest=Path('/app/app')/name;data=(package/'source/app'/name).read_bytes()
        if dest.read_bytes()!=data:dest.write_bytes(data)
    print(json.dumps({'status':'installed','migration':MIGRATION,'migration_sha256':digest(migration),'business_tables_preserved':len(tables),'business_writes':0,'runtime_hashes':{name:digest((Path('/app/app')/name).read_bytes()) for name in FILES}}))

def main():
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['prepare','apply','verify','runtime'],required=True);p.add_argument('--evidence',type=Path);p.add_argument('--package',type=Path);a=p.parse_args()
    if a.mode=='runtime':runtime_apply(a.package);return
    root=Path(__file__).resolve().parents[3];evidence=a.evidence.resolve();evidence.mkdir(parents=True,exist_ok=True)
    compose=['docker','compose','-f','docker-compose.yml','-f','docker-compose.hooklight-ai.yml']
    def run(args,**kw):
        try:return subprocess.run(args,cwd=root,check=True,**kw)
        except subprocess.CalledProcessError as error:
            if isinstance(error.stderr,str):sys.stderr.write(error.stderr)
            raise
    def service(args,**kw):return run(compose+args,**kw)
    def inspect(name):return json.loads(run(['docker','inspect',name],capture_output=True,text=True).stdout)[0]
    def configuration():
        api=inspect('hooklight-ai');env=dict(v.split('=',1) for v in api['Config']['Env'])
        assert env['HOOKLIGHT_ENVIRONMENT']=='local' and env['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED']=='false'
        return api,env
    def grafana_state():
        info=inspect('grafana');folder=root/'project/grafana'
        return {'id':info['Id'],'started_at':info['State']['StartedAt'],'config_sha256':digest(json.dumps(info['Config'],sort_keys=True).encode()),
                'files':{str(f.relative_to(root)):digest(f.read_bytes()) for f in folder.rglob('*') if f.is_file()}}
    api,env=configuration()
    state_path=evidence/'install-state.json'
    if a.mode=='prepare':
        snapshot=evidence/'runtime-before';snapshot.mkdir(exist_ok=True)
        hashes={}
        for name in FILES:
            data=service(['exec','-T','hooklight-ai','python','-c',f"from pathlib import Path; import sys; sys.stdout.buffer.write(Path('/app/app/{name}').read_bytes())"],capture_output=True).stdout
            target=snapshot/name;target.parent.mkdir(parents=True,exist_ok=True)
            if not target.exists():target.write_bytes(data)
            assert target.read_bytes()==data,'Concurrent runtime change before validation: '+name
            hashes[name]=digest(data)
        state={'runtime_files':hashes,'env_sha256':digest(json.dumps(api['Config']['Env']).encode()),'mode':env['HOOKLIGHT_MODE'],'transport':env['HOOKLIGHT_EMAIL_TRANSPORT'],'grafana':grafana_state()}
        if state_path.exists():assert json.loads(state_path.read_text())==state,'Concurrent environment/Grafana change before validation'
        else:state_path.write_text(json.dumps(state,indent=2))
        with (evidence/'schema-before.sql').open('wb') as f:service(['exec','-T','postgres','pg_dump','-U',urlparse(env['HOOKLIGHT_DATABASE_URL']).username,'-d','hooklight_app','--schema-only'],stdout=f)
        archive=evidence/'pending-install.tar'
        with tarfile.open(archive,'w') as tar:
            tar.add(state_path,arcname='expected.json');tar.add(evidence/'schema-before.sql',arcname='schema.sql')
            for f in (root/'project/hooklight-ai/api/app').glob('*.py'):tar.add(f,arcname='source/app/'+f.name)
            for name in FILES:
                if name.startswith('static/'):tar.add(root/'project/hooklight-ai/api/app'/name,arcname='source/app/'+name)
            for script in ['validate_pending_queue.py','install_pending_local.py']:tar.add(root/'project/hooklight-ai/scripts'/script,arcname=script)
            tar.add(root/'project/sql/schema'/MIGRATION,arcname=MIGRATION)
        service(['cp',str(archive),'hooklight-ai:'+REMOTE+'.tar'],capture_output=True)
        service(['exec','-T','hooklight-ai','python','-c',f"import tarfile; tarfile.open('{REMOTE}.tar').extractall('{REMOTE}',filter='data')"],capture_output=True)
        command=f"import sys,runpy; sys.path.insert(0,'{REMOTE}/source'); sys.argv=['validate_pending_queue.py','--schema','{REMOTE}/schema.sql','--migration','{REMOTE}/{MIGRATION}','--output','{REMOTE}/backend.json']; runpy.run_path('{REMOTE}/validate_pending_queue.py',run_name='__main__')"
        result=service(['exec','-T','hooklight-ai','python','-c',command],capture_output=True,text=True)
        (evidence/'backend-output.txt').write_text(result.stdout);service(['cp','hooklight-ai:'+REMOTE+'/backend.json',str(evidence/'backend.json')],capture_output=True)
        print(result.stdout);print(json.dumps({'prepared':True,'mode_preserved':state['mode'],'runtime_drift_from_checkout_before':[name for name in FILES if digest((evidence.parent/'checkout-before'/name).read_bytes())!=hashes[name]]}))
        return
    state=json.loads(state_path.read_text());assert digest(json.dumps(api['Config']['Env']).encode())==state['env_sha256'],'Runtime configuration changed concurrently'
    if a.mode=='apply':
        assert json.loads((evidence/'backend.json').read_text())['status']=='PASS'
        # Never publish stale packaged source over edits made during validation.
        with tarfile.open(evidence/'pending-install.tar') as tar:
            for name in FILES:assert tar.extractfile('source/app/'+name).read()==(root/'project/hooklight-ai/api/app'/name).read_bytes(),'Checkout changed after packaging: '+name
        backup=evidence/'database-before-063.sql'
        if not backup.exists():
            with backup.open('wb') as f:service(['exec','-T','postgres','pg_dump','-U',urlparse(env['HOOKLIGHT_DATABASE_URL']).username,'-d','hooklight_app'],stdout=f)
        result=service(['exec','-T','hooklight-ai','python',REMOTE+'/install_pending_local.py','--mode','runtime','--package',REMOTE],capture_output=True,text=True)
        (evidence/'installed.json').write_text(result.stdout);print(result.stdout)
        service(['restart','--no-deps','hooklight-ai'],capture_output=True)
    for attempt in range(30):
        try:
            with urlopen('http://127.0.0.1:8010/health/ready',timeout=3) as response:health=json.load(response)
            break
        except HTTPError as error:
            health=json.load(error)
            if health.get('environment')=='local':break
            raise
        except Exception:
            if attempt==29:raise
            time.sleep(1)
    after,_=configuration();assert digest(json.dumps(after['Config']['Env']).encode())==state['env_sha256']
    assert health['environment']=='local' and health['mode']==state['mode'] and health['email_transport']==state['transport']
    hashes={}
    for name in FILES:
        if not name.startswith('static/'):continue
        filename=Path(name).name;url='http://127.0.0.1:8010/operator/'+('' if filename=='operator.html' else filename)
        with urlopen(url,timeout=10) as response:data=response.read()
        assert data==(root/'project/hooklight-ai/api/app'/name).read_bytes(),name
        hashes[name]=digest(data)
    grafana=grafana_state();assert grafana==state['grafana'],'Grafana changed since baseline'
    result={'status':'PASS','served_assets':hashes,'environment_unchanged':True,'mode':state['mode'],'transport':state['transport'],'grafana_unchanged':True,'production_touched':False}
    (evidence/'served.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))

if __name__=='__main__':main()
