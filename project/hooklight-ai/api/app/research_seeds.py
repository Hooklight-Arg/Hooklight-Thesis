"""Bounded bibliography ingestion; every newly extracted case remains pending."""
import hashlib
import json
import re
from pathlib import Path
from uuid import UUID,uuid5,NAMESPACE_URL
from .research_v2 import CuratedReference,PublicSource,PatternFeature,fingerprints,normalized,POLICY
from .research_contracts import evidence_hash


def catalog():return json.loads(Path(__file__).with_name('research_seed_catalog.json').read_text(encoding='utf-8'))


def matching_seeds(brand):
    names={normalized(n) for n in brand.get('names',[brand['canonical_name']])}
    return [s for s in catalog() if names & {normalized(n) for n in s['names']}]


def extract_seed(seed,brand_id,document):
    text=document['text'];features=[]
    for kind,key,description,witness in seed['features']:
        match=re.search(re.escape(witness),text,re.I)
        if match:
            features.append(PatternFeature(key=key,kind=kind,description=description,source_index=0,
                locator=f'normalized-text:{match.start()}:{match.end()}',witness_sha256=hashlib.sha256(match[0].encode()).hexdigest()))
    kind=seed['case_type']
    if kind=='documented_case' and not {'scenario','technique','warning'}<={f.kind for f in features}:return None
    # Seed attribution must have a fresh witness, not just a search snippet.
    names={normalized(n) for n in seed['names']}
    if seed['brand']=='ARCA':names.add('afip')
    checked_text=normalized(text).replace('banco de galicia','banco galicia')
    if not any(re.search(r'(?<!\w)'+re.escape(n)+r'(?!\w)',checked_text) for n in names):return None
    if seed['country_code']=='AR' and kind=='documented_case' and not any(w in normalized(text) for w in ['argentina','ufeci']):return None
    source=PublicSource(**{k:v for k,v in document.items() if k!='text'},paraphrase=seed['summary'],
        locator='article/main; normalized-text',date_status='published' if document['published_on'] else 'not_stated',
        text_sha256=hashlib.sha256(normalized(text).encode()).hexdigest(),text_fingerprints=fingerprints(text))
    identity=evidence_hash({'brand_id':str(brand_id),'url':document['final_url'],'source_hash':source.text_sha256,
        'features':[f.model_dump(mode='json') for f in features],'policy':POLICY})
    return CuratedReference(reference_id=uuid5(NAMESPACE_URL,identity),brand_id=brand_id,
        documented_brand=seed['documented_brand'],country=seed['country'],country_code=seed['country_code'],channel=seed['channel'],
        case_type=kind,title=document['title'],summary=seed['summary'],verification='documented' if kind=='documented_case' else 'insufficient',
        sources=(source,),features=tuple(features),analysis_method='curated_paraphrase',
        visual_evidence='described' if any(f.kind=='visual' for f in features) else 'unavailable')
