"""Use the existing container's Python dependencies; no installation or provider calls."""
import argparse
import json
from pathlib import Path
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[3]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();args.evidence.mkdir(parents=True,exist_ok=True)
    def run(arguments,**kw):return subprocess.run(arguments,cwd=ROOT,check=True,**kw)
    raw=json.loads(run(['docker','inspect','hooklight-ai'],capture_output=True,text=True).stdout)[0]
    env=dict(item.split('=',1) for item in raw['Config']['Env'])
    assert env.get('HOOKLIGHT_ENVIRONMENT')=='local'
    assert env.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
    from urllib.parse import urlparse
    database=urlparse(env['HOOKLIGHT_DATABASE_URL'])
    assert database.path=='/hooklight_app'
    schema=args.evidence/'operator-schema-before.sql'
    if not schema.exists():
        with schema.open('wb') as file:run(['docker','compose','exec','-T','postgres','pg_dump','-U',database.username,'-d','hooklight_app','--schema-only'],stdout=file)
    if args.apply and not (args.evidence/'operator-before-061.sql').exists():
        with (args.evidence/'operator-before-061.sql').open('wb') as file:run(['docker','compose','exec','-T','postgres','pg_dump','-U',database.username,'-d','hooklight_app'],stdout=file)
    archive=args.evidence/'operator-validation.tar'
    with tarfile.open(archive,'w') as tar:
        for path in (ROOT/'project/hooklight-ai/api/app').glob('*.py'):tar.add(path,arcname='app/'+path.name)
        tar.add(ROOT/'project/hooklight-ai/scripts/validate_operator_ux.py',arcname='validate_operator_ux.py')
        tar.add(ROOT/'project/sql/schema/061_create_organization_reviews.sql',arcname='061.sql')
        tar.add(schema,arcname='schema.sql')
    run(['docker','compose','cp',str(archive),'hooklight-ai:/tmp/operator-ux-validation.tar'],capture_output=True)
    run(['docker','compose','exec','-T','hooklight-ai','python','-c',"import tarfile; tarfile.open('/tmp/operator-ux-validation.tar').extractall('/tmp/operator-ux-validation',filter='data')"])
    command=['docker','compose','exec','-T','hooklight-ai','python','/tmp/operator-ux-validation/validate_operator_ux.py','--evidence','/tmp/operator-ux-validation/evidence','--schema','/tmp/operator-ux-validation/schema.sql','--migration','/tmp/operator-ux-validation/061.sql']
    if args.apply:command.append('--apply')
    run(command)
    run(['docker','compose','cp','hooklight-ai:/tmp/operator-ux-validation/evidence/backend-ux.json',str(args.evidence/'backend-ux.json')],capture_output=True)


if __name__=='__main__':main()
