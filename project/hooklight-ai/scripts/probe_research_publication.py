"""Read-only diagnostics of bibliography publications. No Groq or tenant payload."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'api'))
from app.phishing_research import BIBLIOGRAPHY,PUBLISHERS,retrieve_publication
from app.ai_provider import get_ai_provider,provider_diagnostics
print(json.dumps(provider_diagnostics()))
for seed in BIBLIOGRAPHY:
    try:
        doc=retrieve_publication(seed['url'],PUBLISHERS)
        print(json.dumps({'url':seed['url'],'result':'available','characters':len(doc['text']),'published_on':str(doc['published_on']),
            'title':doc['title'],'sha256':doc['content_sha256']},ensure_ascii=False))
    except Exception as exc:print(json.dumps({'url':seed['url'],'result':type(exc).__name__,'reason':str(exc)[:160]}))
if '--analysis' in sys.argv:
    from unittest.mock import patch
    from uuid import uuid4
    from app.phishing_research import analyze_publications
    document=retrieve_publication(BIBLIOGRAPHY[0]['url'],PUBLISHERS)
    provider=get_ai_provider()
    class Observed:
        def generate_json(self,*args,**kwargs):
            data=provider.generate_json(*args,**kwargs)
            features=data.get('features',[])
            print(json.dumps({'documented':data.get('is_documented_case'),'observed_brand':data.get('documented_brand'),
                'features':len(features),'kinds':[f.get('kind') for f in features],
                'literal_matches':[f.get('evidence','') in document['text'] for f in features]},ensure_ascii=False))
            return data
    with patch('app.phishing_research.get_ai_provider',return_value=Observed()):
        try:
            ref=analyze_publications({'id':str(uuid4()),'canonical_name':'ARCA','names':['ARCA','AFIP']},[document])
            print(json.dumps({'accepted':bool(ref)}))
        except Exception as exc:print(json.dumps({'analysis_error':type(exc).__name__,'reason':str(exc)[:180]}))
