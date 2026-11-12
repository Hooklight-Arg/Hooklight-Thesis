"""Ingest a verified, selected public passage transiently; save only v2 features.

Browser-assisted ingestion is always pending. The selected-text hash is labelled
as such; it never pretends to be a hash of the HTTP response body.
"""
import argparse,base64,hashlib,json,sys
from datetime import datetime,timezone,date
from pathlib import Path


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--brand',required=True);p.add_argument('--selection-base64',required=True);p.add_argument('--published-on');a=p.parse_args()
    sys.path.insert(0,str(a.root/'api'))
    from app.research_seeds import catalog,extract_seed
    from app.phishing_research import PUBLISHERS
    from app.brand_reference import validate_url
    from app.research_v2 import CuratedReference
    from app.research_contracts import evidence_hash
    from urllib.parse import urlsplit
    seed=next(s for s in catalog() if s['brand']==a.brand);validate_url(seed['url'],list(PUBLISHERS))
    coverage=json.loads((a.output/'coverage.json').read_text(encoding='utf-8'));entry=next(e for e in coverage if e['brand']==a.brand)
    text=base64.b64decode(a.selection_base64,validate=True).decode('utf-8')
    if len(text)>16000:raise ValueError('Selección demasiado grande.')
    host=urlsplit(seed['url']).hostname;publisher=next(v for root,v in PUBLISHERS.items() if host==root or host.endswith('.'+root))
    doc={'url':seed['url'],'final_url':seed['url'],'title':a.brand+' · Alerta pública revisable','publisher':publisher,
        'published_on':date.fromisoformat(a.published_on) if a.published_on else None,'retrieved_at':datetime.now(timezone.utc),
        'content_sha256':hashlib.sha256(text.encode()).hexdigest(),'text':text}
    ref=extract_seed(seed,entry['brand_id'],doc)
    if not ref:raise ValueError('La selección no respalda los rasgos necesarios.')
    data=ref.model_dump(mode='json');data['sources'][0].update(hash_basis='selected_publication_text_sha256',locator='Selección de párrafos de la publicación recuperada mediante lectura web asistida.')
    ref=CuratedReference.model_validate(data)
    refs=json.loads((a.output/'references.json').read_text(encoding='utf-8'))
    refs=[r for r in refs if r['brand_id']!=entry['brand_id']]+[ref.model_dump(mode='json')]
    entry.update(state='pending_human_review',case_type=ref.case_type,channel=ref.channel,reference_id=str(ref.reference_id),reference_hash=evidence_hash(ref),retrieval_method='assisted_publication_selection')
    entry.pop('reason',None)
    (a.output/'references.json').write_text(json.dumps(refs,ensure_ascii=False,indent=2),encoding='utf-8')
    (a.output/'coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'brand':a.brand,'state':entry['state'],'approved':False,'reference_id':str(ref.reference_id)},ensure_ascii=False))


if __name__=='__main__':main()
