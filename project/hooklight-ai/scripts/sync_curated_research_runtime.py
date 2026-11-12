"""Install only this change's modules into the existing LOCAL container."""
import hashlib,json,os,py_compile,shutil,sys
from pathlib import Path
root=Path(sys.argv[1]);backup=Path(sys.argv[2]);live=Path('/app/app');source=root/'api/app'
assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local' and os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
owned=['research_v2.py','research_contracts.py','brand_visual_identity.py','research_reviews.py','research_seeds.py','research_seed_catalog.json','research_feed_discovery.py',
 'campaign_generator.py','campaign_revisions.py','campaign_validator.py','prompt_builder.py','brand_reference.py',
 'phishing_research.py','research_generation.py','research_repository.py','research_service.py','research_reporting.py',
 'educational_templates.py','main.py','static/operator-flow.js','static/revision-review.js','static/operator.html']
assert hashlib.sha256((live/'static/brand-logos/manifest.json').read_bytes()).hexdigest()==hashlib.sha256((source/'static/brand-logos/manifest.json').read_bytes()).hexdigest(),'El caché visual instalado difiere; no se sobrescribe.'
for name in owned:
    if name.endswith('.py'):py_compile.compile(str(source/name),doraise=True)
report=[]
for name in owned:
    src=source/name;dst=live/name;old=backup/name
    if dst.exists():old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dst,old)
    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    assert hashlib.sha256(dst.read_bytes()).digest()==hashlib.sha256(src.read_bytes()).digest()
    report.append({'file':name,'sha256':hashlib.sha256(src.read_bytes()).hexdigest()})
backup.mkdir(parents=True,exist_ok=True);(backup/'installed-files.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({'copied_owned_files':len(report),'logo_cache_preserved':True,'worker_enabled':False,'sends':0}))
