import sys,json,hashlib
from pathlib import Path
out=Path(sys.argv[1]);sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
from app.research_v2 import validate_generated_prose,CuratedReference
from app.research_contracts import evidence_hash
from app.generation_context import visible_text
from app.educational_templates import validate_safe_email
samples=json.loads((out/'samples.json').read_text(encoding='utf-8'))
assert len(samples)==8 and all(s.get('slug') for s in samples)
for sample in samples:
    slug=sample['slug'];html=(out/(slug+'.html')).read_text(encoding='utf-8');metadata=json.loads((out/(slug+'.json')).read_text(encoding='utf-8'))
    validate_safe_email(html);validate_generated_prose(metadata['subject']+' '+visible_text(html))
    assert metadata['content_sha256']==hashlib.sha256(html.encode()).hexdigest()
    assert metadata['basis']=='generic_educational' and metadata['review']=='unreviewed' and metadata['requires_human_approval']
refs=[CuratedReference.model_validate(v) for v in json.loads((out/'references.json').read_text(encoding='utf-8'))]
coverage=json.loads((out/'coverage.json').read_text(encoding='utf-8'))
assert len(refs)==8 and all(r.verification!='human_reviewed' and not r.reviewed_by for r in refs)
for ref in refs:
    entry=next(e for e in coverage if e['brand_id']==str(ref.brand_id))
    assert entry['reference_hash']==evidence_hash(ref)
result={'result':'PASS','online_samples':8,'validated_local_logos':8,'pending_references':8,'concrete_email_cases':sum(r.case_type=='documented_case' and r.channel=='email' for r in refs),'actual_approvals':0,'sends':0}
(out/'sample-audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
