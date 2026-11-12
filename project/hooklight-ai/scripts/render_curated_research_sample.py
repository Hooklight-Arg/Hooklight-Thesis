"""Portable local review gallery; it contains no approval action or send control."""
import json,sys
from pathlib import Path
from html import escape as E
out=Path(sys.argv[1]);refs=json.loads((out/'references.json').read_text(encoding='utf-8'));coverage=json.loads((out/'coverage.json').read_text(encoding='utf-8'));samples=json.loads((out/'samples.json').read_text(encoding='utf-8'))
def slug(name):
    import re,unicodedata
    return '-'.join(re.findall('[a-z0-9]+',unicodedata.normalize('NFKD',name.lower()).encode('ascii','ignore').decode()))
cards=[]
for item in coverage:
    name=item['brand'];key=slug(name);sample=next((s for s in samples if s['brand']==name),{})
    ref=next((r for r in refs if r['brand_id']==item['brand_id']),None)
    html=f'<article id="{key}"><header><p class="eyebrow">IDENTIDAD REAL · TEXTO ORIGINAL</p><h2>{E(name)}</h2><p>Argentina · es-AR · Administración / Responsable administrativa · Comercio y servicios</p><span class="badge">Revisión editorial pendiente</span></header>'
    if sample.get('slug'):
        html+=f'<p><strong>{E(sample["subject"])}</strong></p><p>Generación online · <code>generic_educational</code>. La referencia pendiente no se usó para componer este correo.</p><iframe title="Correo de muestra {E(name)}" src="{key}.html" sandbox="" loading="lazy"></iframe><p><a href="{key}.html" target="_blank">Abrir correo completo</a> · <a href="{key}.json" target="_blank">Ficha de generación</a></p>'
    else:html+='<p>No hay muestra válida: '+E(sample.get('error','Pendiente'))+'</p>'
    if ref:
        concrete=ref['case_type']=='documented_case' and ref['channel']=='email'
        html+='<details open><summary>Referencia candidata · pendiente de revisión humana</summary><p class="note">'+('Caso concreto de correo: requiere tu aprobación antes de que el selector pueda usarlo.' if concrete else 'Esta fuente acredita una alerta general u otro canal. No habilita atribuir un caso de phishing por correo.')+'</p>'
        html+=f'<h3>{E(ref["title"])}</h3><p>{E(ref["summary"])}</p><p>Marca histórica: <strong>{E(ref["documented_brand"])}</strong> · país del caso: {E(ref["country"])} · canal: {E(ref["channel"])}</p>'
        html+='<p>Destino de cualquier adaptación: <strong>Argentina, es-AR y pesos $</strong>. Sin moneda ni organismos extranjeros en el correo.</p>'
        for source in ref['sources']:
            html+=f'<p><a href="{E(source["final_url"])}" target="_blank" rel="noopener noreferrer">{E(source["publisher"])} · Abrir fuente</a><br>Publicación: {E(str(source["published_on"] or "Fecha no verificada"))} · Consulta: {E(source["retrieved_at"])}</p><p>{E(source["paraphrase"])}</p><p>Localizador: {E(source["locator"])}</p><p>Alcance de huella: {E(source.get("hash_basis","http_body_sha256"))}</p><code>{E(source["content_sha256"])}</code>'
        if ref['features']:html+='<h3>Patrón documentado para revisar</h3><ul>'+''.join(f'<li><strong>{E(f["kind"])}</strong>: {E(f["description"])}<br><small>{E(f["locator"])}</small><br><code>{E(f["witness_sha256"])}</code></li>' for f in ref['features'])+'</ul>'
        html+=f'<p>Revisor: sin asignar · Aprobación: ninguna</p><p>ID de referencia: <code>{E(ref["reference_id"])}</code></p></details>'
    else:html+='<p>Referencia pendiente de descubrimiento: '+E(item.get('reason','Sin evidencia suficiente'))+'</p>'
    cards.append(html+'</article>')
nav=''.join(f'<a href="#{slug(c["brand"])}">{E(c["brand"])}</a>' for c in coverage)
html='''<!doctype html><html lang="es-AR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hooklight · Correos y referencias para revisión LOCAL</title><style>:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f3f5f7;color:#203247;font:16px/1.55 Arial,sans-serif}main,.intro,nav{max-width:1120px;margin:auto;padding:24px}.intro{border-top:6px solid #f47721}h1{font-size:32px;line-height:1.2}h2{font-size:27px;margin:0 0 8px}h3{font-size:19px}nav{display:flex;gap:8px;flex-wrap:wrap;padding-top:0}a{color:#075eab}nav a{padding:8px 12px;background:#fff;border:1px solid #dce3e9;border-radius:8px;text-decoration:none}article{background:#fff;border:1px solid #dce3e9;border-radius:14px;padding:26px;margin:0 0 28px;scroll-margin-top:15px}.eyebrow{font-size:12px;font-weight:bold;color:#9c4400;letter-spacing:.08em}.badge{display:inline-block;font-size:13px;background:#fff1e3;color:#8a3b00;padding:5px 10px;border-radius:20px}iframe{width:100%;height:700px;border:1px solid #dce3e9;background:#fff;border-radius:6px}details{border-top:1px solid #dce3e9;margin-top:20px;padding-top:18px}summary{cursor:pointer;font-weight:bold}.note{padding:12px 15px;background:#f0f5fa;border-left:4px solid #f47721}code{font-size:12px;overflow-wrap:anywhere}li{margin:13px 0}small{color:#64748b}@media(max-width:500px){main,.intro,nav{padding:14px}h1{font-size:26px}article{padding:14px}iframe{height:760px}nav a{font-size:13px}}</style></head><body><section class="intro"><p class="eyebrow">HOOKLIGHT · MUESTRA LOCAL</p><h1>Ocho marcas. Texto original argentino.</h1><p>Correos generados online con datos ficticios, logos cacheados e identidad visual aplicada. <strong>Ninguna referencia fue aprobada. Ningún correo fue enviado.</strong></p><p>La aprobación de la fuente y la revisión editorial del correo son decisiones separadas. Hasta aprobar un caso compatible, la marca conserva su identidad visual y usa un patrón genérico.</p><p>El modo literal es una alternativa explícita que requiere un caso aprobado y texto aportado con coincidencia de huella; el modo predeterminado es original.</p><p><a href="references.json">Fichas completas</a> · <a href="coverage.json">Cobertura</a> · <a href="online-pattern-proof.json">Prueba online con fixtures ficticias</a></p></section><nav>'''+nav+'</nav><main>'+''.join(cards)+'</main></body></html>'
(out/'index.html').write_text(html,encoding='utf-8')
print(json.dumps({'samples':sum('slug' in s for s in samples),'pending_references':len(refs),'concrete_email_cases':sum(r['case_type']=='documented_case' and r['channel']=='email' for r in refs),'approvals':0}))
