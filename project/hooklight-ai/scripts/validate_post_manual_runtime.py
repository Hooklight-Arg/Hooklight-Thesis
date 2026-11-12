"""Install additive LOCAL DDL or verify the running service read-only.

No real domain commands, email, worker, mode, guard or external service changes.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import urllib.request
from urllib.parse import urlencode
import psycopg
from psycopg.rows import dict_row

ROOT=Path('/tmp/hooklight-b13-2')
sys.path.insert(0,'/app')
spec=importlib.util.spec_from_file_location('baseline',Path('/tmp/hooklight-b13-2-baseline.py'))
baseline=importlib.util.module_from_spec(spec);spec.loader.exec_module(baseline)


def preserved():
    expected=json.loads((ROOT/'original-domain.json').read_text(encoding='utf-8-sig'))
    current=baseline.snapshot()
    tables=current['tables'];extra=tables.pop('manual_organization_requests',None)
    assert current==expected,{'changed_tables':[t for t in tables if tables[t]!=expected['tables'].get(t)],'runtime_changed':{k:v for k,v in current.items() if k!='tables' and expected[k]!=v}}
    assert extra is None or extra['count']==0
    return len(tables),extra,current


def apply():
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
    from psycopg.conninfo import conninfo_to_dict
    assert conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])['dbname']=='hooklight_app'
    preserved()
    name='044_create_manual_organization_command.sql';source=(ROOT/'sql/schema'/name).read_bytes();digest=hashlib.sha256(source).hexdigest()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        c.execute("SET LOCAL lock_timeout='5s'");c.execute('SELECT pg_advisory_xact_lock(742395)')
        stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+name,)).fetchone()
        if stored:assert stored[0]==digest
        else:
            assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/043_create_canonical_reads.sql'
            c.execute(source.decode('utf-8'));c.execute(source.decode('utf-8'))
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',('schema/'+name,digest))
    count,extra,runtime=preserved()
    result={'result':'PASS','migration':name,'sha256':digest,'previous_domain_tables_preserved':count,'new_request_table':extra,'backfill':0,'newly_applied':not bool(stored)}
    (ROOT/'migration-result.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))


def check():
    from app.auth import issue_access_token
    from app.auth_repository import Membership, resolve_global_membership
    from app.canonical_reads import read_cursor,tenant_cursor,resolve
    from app.operator_repository import _organization_cursor
    count,extra,runtime=preserved()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        c.read_only=True
        user=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
    membership=resolve_global_membership(user_id=user['id'],email=user['email'])
    from app.auth import AuthPrincipal
    principal=AuthPrincipal(membership.user_id,membership.email,membership.organization_id,membership.organization_name,membership.role,membership.analysis_enabled)
    token=issue_access_token(membership,lifetime=300)
    def get(path,authorization=None):
        request=urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+(authorization or token)})
        with urllib.request.urlopen(request,timeout=20) as response:return json.load(response)
    base='/v1/operator/resources/'
    summary=get(base+'summary?scope=global');default_orgs=get(base+'organizations?scope=global')
    assert summary['counts']['organization']==default_orgs['total']
    for key,state in [('active','active'),('preparation','preparation'),('closed','closed')]:
        assert summary['campaign_states'][key]==get(base+'campaigns?scope=global&state='+state)['total']
    get(base+'pending?scope=global&kind=intake&limit=1');get(base+'activity?scope=global&limit=5')
    organizations=get(base+'organizations?scope=global&include_tests=true&include_archived=true&limit=100')['items']
    emails=get(base+'emails?scope=global&include_tests=true&include_archived=true&limit=100')['items']
    candidates=[]
    # Exact requested legacy label selects a candidate; it is never interpreted
    # as a real company/classification or permission to change its name.
    for organization in organizations:
        if organization['name']!='QA visual circuito 20260923':continue
        detail=get(base+'organizations/'+organization['id']+'?scope=global')
        campaigns=get(base+'campaigns?'+urlencode({'scope':'global','organization_id':organization['id'],'include_tests':'true','include_archived':'true'}))['items']
        with read_cursor(principal,'global') as cur:
            row=resolve(cur,principal,'organization',organization['id']);actor=tenant_cursor(cur,principal,row)
        scoped=issue_access_token(Membership(actor.user_id,actor.email,actor.organization_id,actor.organization_name,actor.role,actor.analysis_enabled),lifetime=300)
        intakes=get('/v1/operator/intakes',scoped)['items']
        for intake in intakes[:1]:
            roster=get('/v1/operator/intakes/'+intake['id']+'/recipients?include_individual_detail=false',scoped)
            assert not roster['individual_detail_visible']
            assert all(member['email'] is None for member in roster['recipients'] if member['recipient_type']=='individual')
        for campaign in campaigns:
            path=base+'campaigns/'+campaign['id']
            get(path+'?scope=global&metrics=true')
            with _organization_cursor(actor,read_only=True) as cur:
                cur.execute('''SELECT (SELECT count(*) FROM campaign_deliveries WHERE campaign_id=%s) AS deliveries,
                  (SELECT count(*) FROM events WHERE campaign_id=%s) AS events,
                  (SELECT count(*) FROM campaign_email_revisions WHERE campaign_id=%s) AS versions,
                  (SELECT count(*) FROM campaign_revision_reviews WHERE campaign_id=%s) AS decisions,
                  (SELECT count(*) FROM live_test_runs WHERE campaign_id=%s) AS live_test_runs''',tuple([campaign['id']]*5))
                evidence=cur.fetchone()
            campaign_emails=[e for e in emails if e['campaign_id']==campaign['id'] and e['organization_id']==organization['id']]
            for email in campaign_emails[:3]:
                actual=get(base+'emails/'+email['id']+'?scope=global');assert actual['metadata']['revision_count']==email['metadata']['revision_count']
                revision=email['metadata']['latest_revision_id']
                # A real authorized tenant token uses the same B07 read contract.
                if revision:
                    req=urllib.request.Request('http://127.0.0.1:8010/v1/operator/campaigns/'+campaign['id']+'/emails/'+email['id']+'/revisions/'+revision+'/preview',headers={'Authorization':'Bearer '+scoped})
                    with urllib.request.urlopen(req,timeout=20) as response:preview=json.load(response)
                    assert preview['email']['email_id']==email['id'] and preview['revision']['revision_id']==revision
            candidates.append({'organization':{'id':organization['id'],'name':organization['name']},'campaign':{'id':campaign['id'],'name':campaign['name'],'state':campaign['state'],'is_active':campaign['metadata']['is_active']},
                'emails':[{'id':e['id'],'name':e['name'],'versions':e['metadata']['revision_count'],'version':e['metadata']['version']} for e in campaign_emails[:3]],'evidence_counts':evidence})
    for query in ['AXION','QA visual circuito 20260923']:
        get(base+'search?'+urlencode({'scope':'global','include_tests':'true','include_archived':'true','search':query,'limit':12}))
    assets=['operator.html','operator.css','operator.js','operator-navigation.js','operator-workspace.js','campaign-create.js','revision-review.js','intake-terms.html']
    for name in assets:
        url='http://127.0.0.1:8010'+('/intake/intake-terms.html' if name=='intake-terms.html' else '/operator/'+('' if name=='operator.html' else name))
        with urllib.request.urlopen(url,timeout=20) as response:
            actual=response.read()
        assert hashlib.sha256(actual).hexdigest()==hashlib.sha256((ROOT/'api/app/static'/name).read_bytes()).hexdigest(),name
    assert preserved()[0]==count
    result={'result':'PASS','domain_tables_preserved':count,'new_request_rows':extra['count'],'runtime':{k:v for k,v in runtime.items() if k!='tables'},
            'summary_counts':summary['counts'],'campaign_states':summary['campaign_states'],'HTTP_assets_match':assets,'legacy_candidates':candidates,'real_domain_writes':0,'external_calls':0}
    (ROOT/'runtime-result.json').write_text(json.dumps(result,indent=2,default=str));print(json.dumps(result,default=str))


if __name__=='__main__':
    apply() if sys.argv[1]=='apply' else check()
