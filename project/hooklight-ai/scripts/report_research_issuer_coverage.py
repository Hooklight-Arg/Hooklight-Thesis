"""Read-only coverage of configured admitted issuers, not approved cases."""
import argparse,json,os,sys
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from psycopg.rows import dict_row


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.root/'api'))
    from app.research_v2 import normalized
    from app.research_seeds import matching_seeds
    from app.phishing_research import PUBLISHERS
    from app.brand_reference import validate_url
    entries=json.loads((a.root/'api/app/research_discovery_catalog.json').read_text(encoding='utf-8'))
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        c.read_only=True
        brands=c.execute('SELECT id::text,canonical_name,origin,scope,sector FROM brand_catalog ORDER BY canonical_name').fetchall()
        aliases=c.execute('SELECT brand_id::text,alias FROM brand_aliases ORDER BY alias').fetchall()
    rows=[]
    for brand in brands:
        names=[brand['canonical_name']]+[r['alias'] for r in aliases if r['brand_id']==brand['id']]
        if normalized(brand['canonical_name'])=='arca':names+=['AFIP']
        brand['names']=names;normalized_names={normalized(n) for n in names}
        official=[r['url'] for r in entries if normalized_names & {normalized(n) for n in r['names']}]
        bibliography=[s['url'] for s in matching_seeds(brand)]
        sources=[]
        for url in dict.fromkeys(official+bibliography):
            _,host=validate_url(url,list(PUBLISHERS))
            publisher=next(v for root,v in PUBLISHERS.items() if host==root or host.endswith('.'+root))
            sources.append({'url':url,'publisher':publisher,'kind':'official_curated_page' if url in official else 'existing_bibliography',
                            'status':'candidate_only_not_human_reviewed'})
        rows.append({'brand_id':brand['id'],'brand':brand['canonical_name'],'sector':brand['sector'],
                     'official_curated_page':bool(official),'admitted_curated_issuer':bool(sources),'sources':sources})
    totals={'catalog':len(rows),'official_curated_pages_brands':sum(r['official_curated_page'] for r in rows),
            'admitted_curated_issuer_brands':sum(r['admitted_curated_issuer'] for r in rows),
            'official_catalog_urls':len(entries),'automatic_approvals':0}
    report={'captured_at':datetime.now(timezone.utc).isoformat(),'totals':totals,'brands':rows,
            'note':'Emisor admitido y página oficial no equivalen a un caso documentado ni a aprobación humana.'}
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/'issuer-coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    lines=['# Cobertura de emisores para investigación en servidor','',
           f'{totals["catalog"]} marcas del catálogo. **{totals["admitted_curated_issuer_brands"]}** con emisor curado admitido; **{totals["official_curated_pages_brands"]}** con página oficial agregada al catálogo keyless.',
           '',report['note'],'','| Marca | Fuentes curadas |','|---|---|']
    for r in rows:
        sources=' · '.join('['+s['publisher']+']('+s['url']+')' for s in r['sources']) or 'Sin URL curada: búsqueda asistida Brave en servidor'
        lines.append('| '+r['brand']+' | '+sources+' |')
    (a.output/'issuer-coverage.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(totals))


if __name__=='__main__':main()
