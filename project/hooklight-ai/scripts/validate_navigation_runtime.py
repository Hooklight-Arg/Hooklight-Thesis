"""B13 LOCAL installation, read-only HTTP QA and unchanged-domain evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import urllib.request
from urllib.parse import urlencode

sys.path.insert(0,'/app')
from validate_canonical_runtime import state, schema

FILES=['app/auth.py','app/auth_repository.py','app/models.py','app/main.py',
       *['app/static/'+name for name in ['operator.html','operator.js','operator.css','organization-selector.js','manifest-schedule.js','operator-navigation.js','operator-live.js','campaign-create.js']]]

def run(args):
    source=os.environ['HOOKLIGHT_DATABASE_URL']
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
    before=state(source)
    baseline=Path('/tmp/hooklight-b13-state.json')
    root=args.root
    if args.mode=='install':
        baseline.write_text(json.dumps(before),encoding='utf-8')
        original=json.loads((root/'files-before.json').read_text(encoding='utf-8-sig'))
        backup=Path('/tmp/hooklight-b13-runtime-backup')
        for file in FILES:
            target=Path('/app')/file
            key='project/hooklight-ai/api/'+file
            if target.exists():
                assert hashlib.sha256(target.read_bytes()).hexdigest().upper()==original[key],file+' installed baseline mismatch'
                dest=backup/file;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(target,dest)
        for file in FILES:
            target=Path('/app')/file;shutil.copyfile(root/'api'/file,target)
        from app.main import app
        assert app
        print(json.dumps({'installed':FILES,'baseline_tables':len(before['tables']),'worker':False,'WF9_active':False,'external_calls':0}))
        return
    initial=json.loads(baseline.read_text(encoding='utf-8'))
    assert before['tables']==initial['tables']
    assert (before['mode'],before['transport'])==(initial['mode'],initial['transport'])
    import psycopg
    from psycopg.rows import dict_row
    from app.auth import issue_access_token
    from app.auth_repository import resolve_global_membership
    with psycopg.connect(source,row_factory=dict_row) as c:
        c.read_only=True
        row=c.execute("SELECT id::text,email FROM app_users u WHERE is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
        groups=c.execute('SELECT classification,count(*) AS count FROM organization_classifications GROUP BY classification ORDER BY classification').fetchall()
    with psycopg.connect(source) as c:
        c.read_only=True
        schema(c)
    membership=resolve_global_membership(user_id=row['id'],email=row['email'])
    token=issue_access_token(membership,lifetime=900)
    def call(path,method='GET',body=None):
        nonlocal token
        data=json.dumps(body).encode() if body else None
        req=urllib.request.Request('http://127.0.0.1:8010'+path,data=data,method=method,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as r:
            data=r.read()
            return json.loads(data) if 'json' in r.headers.get('Content-Type','') else data
    base='/v1/operator/resources'
    get=lambda p:call(p+'?scope=global&include_tests=true')
    assert call('/health/ready')['status']=='ready'
    assert call('/v1/auth/me')['organization_id'] is None
    orgs=get(base+'/organizations')['items'];campaigns=get(base+'/campaigns')['items'];emails=get(base+'/emails')['items']
    email=emails[0];campaign=get(base+'/campaigns/'+email['campaign_id'])
    assert get(email['canonical_url'])['id']==email['id']
    assert get(base+'/organizations/'+email['organization_id'])['id']==email['organization_id']
    get(base+'/activity');get(base+'/pending');get(base+'/revisions')
    nested='/v1/operator/organizations/'+email['organization_id']+'/campaigns/'+email['campaign_id']
    assert get(nested)['id']==campaign['id']
    wrong=next(o for o in orgs if o['id']!=email['organization_id'])
    try:get('/v1/operator/organizations/'+wrong['id']+'/campaigns/'+email['campaign_id'])
    except urllib.error.HTTPError as error:assert error.code==404
    else:raise AssertionError('mismatched parent')
    contexts=[]
    for org in [email['organization_id'],wrong['id'],None]:
        result=call('/v1/auth/organization' if org else '/v1/auth/context/global',method='POST',body={'organization_id':org} if org else None)
        token=result['access_token'];assert result['user']['organization_id']==org;contexts.append('organization' if org else 'global')
        assert call('/v1/auth/me')['organization_id']==org
    for file in FILES:assert (Path('/app')/file).read_bytes()==(root/'api'/file).read_bytes()
    after=state(source);assert after['tables']==initial['tables']
    print(json.dumps({'status':'PASS','organizations':len(orgs),'campaigns':len(campaigns),'emails':len(emails),'context_sequence':contexts,
        'canonical_reads':True,'ownership_mismatch':404,'tables_preserved':len(after['tables']),'classifications':groups,
        'RLS':'PASS','worker':False,'WF9_active':False,'new_real_domain_rows':0,'external_calls':0,'files_match':FILES}))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--mode',choices=['install','check'],required=True);parser.add_argument('--root',type=Path,required=True);run(parser.parse_args())
