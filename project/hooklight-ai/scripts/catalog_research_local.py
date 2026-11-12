"""LOCAL catalog-wide discovery + reviewable coverage; never approves references."""
import argparse,hashlib,json,os,sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from html import escape
from pathlib import Path
from uuid import NAMESPACE_URL,uuid5
import psycopg
from psycopg.rows import dict_row

PROTECTED=('brand_phishing_references','brand_reference_reviews','campaign_email_revisions',
           'campaign_revision_reviews','campaign_deliveries','events','campaign_revision_reference_bindings')


def snapshot(c):
    return {t:dict(c.execute('SELECT count(*) AS count,md5(coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,\'[]\')) AS hash FROM '+t+' t').fetchone()) for t in PROTECTED}


def render(report,path):
    totals=report['totals'];rows=[]
    for b in report['brands']:
        sources=[]
        for r in b['references']:
            for s in r['sources']:
                sources.append(f'<li><a href="{escape(s["url"],quote=True)}">{escape(s["publisher"])}</a> · {escape(r["decision"])} · {escape(r["channel"])} / {escape(r["country"])} · fecha {escape(r["case_date"] or "no acreditada")}<br>Marca histórica: {escape(r["historical_brand"])} · {escape(r["title"])}<br><code>{escape(r["hash"])}</code><br>{escape(s["locator"])}</li>')
        for c in b['candidates']:
            sources.append(f'<li><a href="{escape(c["url"],quote=True)}">{escape(c["publisher"])}</a> · candidata {escape(c["status"])} · {escape(str(c["published_on"] or "sin fecha acreditada"))}<br>{escape(c["reason"] or "Pendiente de verificación de contenido y fecha.")}</li>')
        details='<details><summary>Ver fuentes y trazabilidad</summary><ul>'+''.join(sources)+'</ul></details>' if sources else 'Sin publicación admitida recuperada en este relevamiento.'
        policy='AR o internacional como molde' if b['policy']['international_pattern_allowed'] else 'Caso argentino obligatorio'
        rows.append(f'<tr><td>{escape(b["canonical_name"])}<br><small>{escape(b["sector"] or "Sin rubro")}</small></td><td>{escape(policy)}</td><td>{escape(b["state"])}<br>{escape(b["basis"])}</td><td>{details}</td></tr>')
    html='''<!doctype html><html lang="es-AR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cobertura de investigación · Hooklight LOCAL</title><style>body{font:15px system-ui;margin:32px auto;padding:0 20px;max-width:1400px;color:#183147;background:#f7fafc}h1{font-size:28px}input{padding:12px;width:min(90%,450px);font:inherit}table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:16px;vertical-align:top;border-bottom:1px solid #d9e2ea}small{color:#52677a}code{overflow-wrap:anywhere}summary{cursor:pointer}li{margin-bottom:16px}a{color:#075db1}.scroll{overflow-x:auto}th{background:#e5eef7}#count{font-weight:bold}</style>
    <h1>Cobertura de referencias documentadas · LOCAL</h1>'''
    html+=f'<p>{totals["catalog"]} marcas del catálogo · {totals["enrolled"]} inscriptas · {totals["with_references"]} con referencias · {totals["pending_references"]} referencias pendientes · {totals["approved_eligible"]} aprobadas utilizables.</p>'
    html+='<p>Inscripción ≠ caso documentado. Sin caso aprobado se genera <strong>generic_educational</strong>. Ninguna referencia fue aprobada por este relevamiento. Todo correo conserva contexto argentino, texto original y revisión editorial.</p><p>Prioridad automática: fecha del ataque; si falta, publicación verificada. Sin fecha, al final. Afinidad por rubro/área/cargo desempata. Una selección explícita queda registrada.</p>'
    html+='<p>La búsqueda está limitada a emisores admitidos y a la ventana de publicaciones de sus feeds o del proveedor configurado; no acredita una búsqueda exhaustiva de Internet. Una guía general recuperada no acredita un caso concreto.</p><p><a href="coverage.json">Descargar cobertura y huellas JSON</a></p><label>Buscar marca o estado <input id="filter" type="search" autocomplete="off" placeholder="Marca, fuente o estado"></label><p id="count"></p><div class="scroll"><table><thead><tr><th>Marca</th><th>Regla de fuente</th><th>Estado</th><th>Evidencia</th></tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>'
    html+='''<script>const input=document.querySelector('#filter'),rows=[...document.querySelectorAll('tbody tr')];function filter(){const q=input.value.toLocaleLowerCase('es-AR');let n=0;for(const r of rows){r.hidden=!r.textContent.toLocaleLowerCase('es-AR').includes(q);if(!r.hidden)n++}document.querySelector('#count').textContent=n+' marcas visibles'}input.addEventListener('input',filter);filter()</script></html>'''
    path.write_text(html,encoding='utf-8')


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--discover',action='store_true');p.add_argument('--migrate',action='store_true');a=p.parse_args()
    sys.path.insert(0,str(a.root/'api'))
    from app.research_catalog import coverage
    from app.phishing_research import discover_candidates,retrieve_publication,PUBLISHERS
    from app.research_v2 import normalized
    assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
    assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
    a.output.mkdir(parents=True,exist_ok=True)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        before=snapshot(c)
        if a.migrate:
            f=a.root/'sql/schema/065_enroll_catalog_research.sql';digest=hashlib.sha256(f.read_bytes()).hexdigest()
            old=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(f.name,)).fetchone()
            if old:assert old['sha256']==digest,'La migración instalada tiene otra huella.'
            else:
                c.execute(f.read_text(encoding='utf-8'))
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(f.name,digest))
        brands=c.execute('SELECT id::text,canonical_name,origin,scope,official_source FROM brand_catalog ORDER BY canonical_name').fetchall()
        aliases=c.execute('SELECT brand_id::text,alias FROM brand_aliases ORDER BY alias').fetchall()
    discovery=[]
    if a.discover:
        for brand in brands:
            brand['names']=list(dict.fromkeys([brand['canonical_name']]+[r['alias'] for r in aliases if r['brand_id']==brand['id']]))[:3]
            if normalized(brand['canonical_name'])=='arca':brand['names']=['ARCA','AFIP']
            result=discover_candidates(brand);discovery.append({'brand_id':brand['id'],**result})
        urls=list(dict.fromkeys(s['url'] for r in discovery for s in r['candidates']))
        def retrieve(url):
            try:
                doc=retrieve_publication(url,PUBLISHERS)
                return url,{'status':'retrieved','final_url':doc['final_url'],'content_sha256':doc['content_sha256'],
                    'published_on':doc['published_on'],'retrieved_at':doc['retrieved_at'],
                    'date_status':'published' if doc['published_on'] else 'not_stated',
                    'reason':'Contenido recuperado. Pendiente de extraer y revisar un caso de correo; la recuperación no equivale a aprobación.'}
            except Exception as exc:return url,{'status':'unavailable','reason':type(exc).__name__+': '+str(exc)[:200]}
        with ThreadPoolExecutor(max_workers=3) as pool:retrieved=dict(pool.map(retrieve,urls))
        with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
            for r in discovery:
                for item in r['candidates']:
                    doc=retrieved[item['url']]
                    c.execute('''INSERT INTO brand_research_candidates(id,brand_id,url,publisher,status,reason,final_url,content_sha256,published_on,retrieved_at,date_status)
                     VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(brand_id,url) DO UPDATE SET
                     status=EXCLUDED.status,reason=EXCLUDED.reason,final_url=EXCLUDED.final_url,content_sha256=EXCLUDED.content_sha256,
                     published_on=EXCLUDED.published_on,retrieved_at=EXCLUDED.retrieved_at,date_status=EXCLUDED.date_status''',
                     (uuid5(NAMESPACE_URL,r['brand_id']+item['url']),r['brand_id'],item['url'],item['publisher'],doc['status'],doc['reason'],
                      doc.get('final_url'),doc.get('content_sha256'),doc.get('published_on'),doc.get('retrieved_at'),doc.get('date_status','not_verified')))
                c.execute('UPDATE brand_research_enrollment SET attempts=attempts+1,last_discovered_at=now(),last_error=%s WHERE brand_id=%s',
                    ('; '.join(r['warnings']) or None,r['brand_id']))
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        report=coverage(c.cursor());after=snapshot(c)
    assert before==after,'Cambió una tabla protegida durante el relevamiento: revisar concurrencia.'
    report.update(captured_at=datetime.now(timezone.utc).isoformat(),
                  discovery_attempted=sum(bool(b['enrollment'] and b['enrollment']['last_discovered_at']) for b in report['brands']),
                  discovery_attempted_this_run=len(discovery),
                  discovery_provider=os.getenv('HOOKLIGHT_SEARCH_PROVIDER','none'),
                  preserved=before,automatic_approvals=0)
    (a.output/'coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
    render(report,a.output/'index.html')
    print(json.dumps({'totals':report['totals'],'discovery_attempted':report['discovery_attempted'],'automatic_approvals':0,'protected_tables_preserved':True}))


if __name__=='__main__':main()
