"""Install an already-reviewed-for-integrity LOCAL candidate bundle, no approval."""
import argparse,json,os,sys
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--bundle',type=Path,required=True);a=p.parse_args()
sys.path.insert(0,str(a.root/'api'));sys.path.insert(0,str(a.root/'scripts'))
from app.research_v2 import CuratedReference
from app.research_contracts import evidence_hash
from curated_research_local import install
assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
refs=[CuratedReference.model_validate(r) for r in json.loads((a.bundle/'references.json').read_text(encoding='utf-8'))]
assert all(r.verification!='human_reviewed' and r.reviewed_by is None for r in refs)
coverage=json.loads((a.bundle/'coverage.json').read_text(encoding='utf-8'))
for entry in coverage:
    ref=next((r for r in refs if str(r.brand_id)==entry['brand_id']),None)
    if ref:entry['reference_hash']=evidence_hash(ref)
(a.bundle/'references.json').write_text(json.dumps([r.model_dump(mode='json') for r in refs],ensure_ascii=False,indent=2),encoding='utf-8')
(a.bundle/'coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf-8')
install(a.root,refs,a.bundle,coverage)
print(json.dumps({'result':'PASS','pending_references':len(refs),'real_approvals':0,'sends':0}))
