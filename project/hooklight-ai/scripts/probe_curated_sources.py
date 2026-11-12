import sys,json,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
from app.phishing_research import retrieve_publication,PUBLISHERS
from app.research_seeds import catalog
from app.research_v2 import normalized
for seed in catalog():
    if seed['brand']!='Banco Galicia':continue
    d=retrieve_publication(seed['url'],PUBLISHERS);text=d['text']
    print(json.dumps({'length':len(text),'title':d['title'],'brand':bool(re.search('banco (de )?galicia',normalized(text))),
        'argentina':'argentina' in normalized(text),'ufeci':'ufeci' in normalized(text),'features':[(f[0],bool(re.search(re.escape(f[3]),text,re.I))) for f in seed['features']]},ensure_ascii=False))
