"""Selective LOCAL installation, with baseline guards and backups."""
import hashlib,json,os,py_compile,shutil,sys
from pathlib import Path
root=Path(sys.argv[1]);live=Path('/app/app');source=root/'api/app'
assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local' and os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
baseline={r['file']:r['sha256'] for r in json.loads((root/'output/baseline-runtime.json').read_text())}
owned=['research_catalog.py','research_discovery_catalog.json','research_v2.py','research_repository.py',
       'research_reviews.py','research_generation.py','campaign_generator.py','main.py',
       'research_service.py','phishing_research.py','research_feed_discovery.py']
for name in owned:
    if name.endswith('.py'):py_compile.compile(str(source/name),doraise=True)
    dst=live/name
    if name in baseline:assert hashlib.sha256(dst.read_bytes()).hexdigest()==baseline[name], 'Cambio concurrente en runtime: '+name
    else:assert not dst.exists(),'Archivo nuevo ya existe: '+name
report=[]
for name in owned:
    dst=live/name;backup=root/'backup'/name
    if dst.exists():backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dst,backup)
    shutil.copy2(source/name,dst)
    report.append({'file':name,'sha256':hashlib.sha256(dst.read_bytes()).hexdigest()})
(root/'output/installed-files.json').write_text(json.dumps(report,indent=2))
print(json.dumps({'owned_files_installed':len(report),'baseline_preserved':True,'worker_enabled':False}))
