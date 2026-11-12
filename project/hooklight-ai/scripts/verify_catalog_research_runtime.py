"""Read-only installed LOCAL evidence; no review decisions or deliveries."""
import hashlib,json,os,sys,urllib.request,urllib.error
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
root=Path(sys.argv[1]);sys.path.insert(0,str(root/'scripts'));sys.path.insert(0,'/app')
from catalog_research_local import snapshot
from app.research_catalog import coverage
from app.main import app
assert any(r.path=='/v1/operator/research/coverage' for r in app.routes)
expected=json.loads((root/'output/installed-files.json').read_text())
for r in expected:assert hashlib.sha256((Path('/app/app')/r['file']).read_bytes()).hexdigest()==r['sha256']
ready=json.load(urllib.request.urlopen('http://127.0.0.1:8010/health/ready'))
assert ready['status']=='ready' and ready['mode']=='local_safe' and ready['email_transport']=='mailpit'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
try:urllib.request.urlopen('http://127.0.0.1:8010/v1/operator/research/coverage')
except urllib.error.HTTPError as error:assert error.code in (401,403)
else:raise AssertionError('Coverage endpoint allowed anonymous access')
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    report=coverage(c.cursor());before=json.loads((root/'output/coverage.json').read_text())
    assert snapshot(c)==before['preserved']
    assert report['totals']['catalog']==report['totals']['enrolled']
    assert report['totals']['approved_eligible']==0
    assert c.execute('SELECT count(*) n FROM brand_reference_reviews').fetchone()['n']==0
    f=root/'sql/schema/065_enroll_catalog_research.sql'
    assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(f.name,)).fetchone()['sha256']==hashlib.sha256(f.read_bytes()).hexdigest()
result={'result':'PASS','totals':report['totals'],'installed_files':len(expected),'coverage_endpoint_requires_session':True,
        'protected_tables_preserved':True,'mode':ready['mode'],'transport':ready['email_transport'],'worker_enabled':False,'automatic_approvals':0}
(root/'output/runtime.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
