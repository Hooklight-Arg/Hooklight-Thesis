"""Read-only evidence against the effective LOCAL service and existing database."""
import hashlib,json,os,sys,urllib.request
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
bundle=Path(sys.argv[1]);sys.path.insert(0,'/app')
from app.research_v2 import CuratedReference
from app.research_contracts import evidence_hash
expected=json.loads((bundle/'expected-runtime-files.json').read_text())
for item in expected:
    actual=hashlib.sha256((Path('/app/app')/item['file']).read_bytes()).hexdigest()
    assert actual==item['sha256'],item['file']
for name in ['operator-flow.js','revision-review.js','operator.html']:
    url='http://127.0.0.1:8010/operator/'+('' if name=='operator.html' else name)
    body=urllib.request.urlopen(url,timeout=10).read()
    wanted=next(item['sha256'] for item in expected if item['file']=='static/'+name)
    assert hashlib.sha256(body).hexdigest()==wanted,name
ready=json.load(urllib.request.urlopen('http://127.0.0.1:8010/health/ready',timeout=10))
assert ready['status']=='ready' and ready['mode']=='local_safe' and ready['email_transport']=='mailpit'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
refs=[CuratedReference.model_validate(r) for r in json.loads((bundle/'references.json').read_text())]
assert len(refs)==8
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    assert c.execute('SELECT count(*) n FROM brand_reference_reviews').fetchone()['n']==0
    assert c.execute("SELECT count(*) n FROM brand_phishing_references WHERE document->>'policy_version'='hooklight.documented-phishing.v2' AND document->>'verification'='human_reviewed'").fetchone()['n']==0
    for ref in refs:
        stored=c.execute('SELECT document,content_hash FROM brand_phishing_references WHERE id=%s',(ref.reference_id,)).fetchone()
        assert stored['document']==ref.model_dump(mode='json') and stored['content_hash']==evidence_hash(ref)
    install=json.loads((bundle/'installation.json').read_text())
    assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(install['migration'],)).fetchone()['sha256']==install['sha256']
    for table,expected_snapshot in install['historical_evidence_preserved'].items():
        actual=c.execute('SELECT count(*) AS n,md5(COALESCE(string_agg(v,\'\' ORDER BY v),\'\')) AS hash FROM (SELECT to_jsonb(t)::text v FROM '+table+' t) s').fetchone()
        assert actual==expected_snapshot,table
result={'result':'PASS','runtime_files_matched':len(expected),'served_assets_matched':3,'pending_references_matched':8,
    'reference_review_decisions':0,'approved_v2_references':0,'historical_pipeline_tables_unchanged':5,
    'mode':ready['mode'],'transport':ready['email_transport'],'worker_enabled':False,'sends':0}
(bundle/'runtime-v2.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
