"""Synchronize only approved UX files to development and preserve runtime configuration."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[3]
FILES=['main.py','canonical_reads.py','organization_directory.py','organization_reviews.py','runtime_config.py',
       'static/operator.html','static/operator.css','static/operator-navigation.js','static/organization-directory.js',
       'static/organization-selector.js','static/operator.js']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();args.evidence.mkdir(parents=True,exist_ok=True)
    def run(arguments,**kwargs):
        if arguments[:2]==['docker','compose']:
            arguments=arguments[:2]+['-f','docker-compose.yml','-f','docker-compose.hooklight-ai.yml']+arguments[2:]
        return subprocess.run(arguments,cwd=ROOT,check=True,**kwargs)
    before=json.loads(run(['docker','inspect','hooklight-ai'],capture_output=True,text=True).stdout)[0]
    env=dict(item.split('=',1) for item in before['Config']['Env'])
    assert env.get('HOOKLIGHT_ENVIRONMENT')=='local' and env.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
    snapshot=args.evidence/'runtime-files-before';snapshot.mkdir(exist_ok=True)
    rows=[]
    for name in FILES:
        local=ROOT/'project/hooklight-ai/api/app'/name
        remote=run(['docker','compose','exec','-T','hooklight-ai','python','-c',f"from pathlib import Path; import sys; p=Path('/app/app/{name}'); sys.stdout.buffer.write(p.read_bytes() if p.exists() else b'')"],capture_output=True).stdout
        copy=snapshot/name;copy.parent.mkdir(parents=True,exist_ok=True)
        if not copy.exists():copy.write_bytes(remote)
        rows.append({'file':name,'changed':remote!=local.read_bytes(),'before_sha256':hashlib.sha256(remote).hexdigest(),'after_sha256':hashlib.sha256(local.read_bytes()).hexdigest()})
    print(json.dumps({'files':rows,'apply':args.apply}),flush=True)
    if not args.apply:return
    for name in FILES:run(['docker','compose','cp',str(ROOT/'project/hooklight-ai/api/app'/name),'hooklight-ai:/app/app/'+name],capture_output=True)
    run(['docker','compose','restart','--no-deps','hooklight-ai'],capture_output=True)
    for attempt in range(30):
        try:
            with urlopen('http://127.0.0.1:8010/health/ready',timeout=2) as response:health=json.load(response)
            break
        except Exception:
            if attempt==29:raise
            time.sleep(1)
    after=json.loads(run(['docker','inspect','hooklight-ai'],capture_output=True,text=True).stdout)[0]
    assert before['Config']['Env']==after['Config']['Env'],'Runtime configuration changed'
    assert health['environment']=='local' and health['mode']==env['HOOKLIGHT_MODE'] and health['email_transport']==env['HOOKLIGHT_EMAIL_TRANSPORT']
    for row in rows:
        if row['file'].startswith('static/'):
            filename=Path(row['file']).name
            url='http://127.0.0.1:8010/operator/'+('' if filename=='operator.html' else filename)
            with urlopen(url,timeout=10) as response:assert hashlib.sha256(response.read()).hexdigest()==row['after_sha256'],filename
    evidence={'result':'PASS','files':rows,'environment_unchanged':True,'mode':health['mode'],'transport':health['email_transport'],'worker_enabled':False}
    (args.evidence/'served-ux.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    print(json.dumps({'result':'PASS','files_synced':len(rows),'mode':health['mode'],'transport':health['email_transport'],'environment_unchanged':True}))


if __name__=='__main__':main()
