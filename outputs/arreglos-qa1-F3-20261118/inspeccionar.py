import json,re,shutil,subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from html import escape
from pypdf import PdfReader
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).resolve().parent
metadata=json.loads((ROOT/'correos/metadatos.json').read_text(encoding='utf-8'))
files=[*sorted((ROOT/'correos').glob('*.pdf')),*sorted((ROOT/'informes').glob('*.pdf'))]
assert len(files)==28
checks=[]
for file in files:
    pdf=PdfReader(file)
    texts=[' '.join(p.extract_text().split()) for p in pdf.pages]
    assert texts and all(len(t)>80 for t in texts),(file.name,[len(t) for t in texts])
    text=' '.join(texts)
    assert '{{' not in text and '\u25a0' not in text
    assert metadata[file.stem]['subject'] in text,file.name
    if file.parent.name=='informes':
        assert 'El correo que recibieron y sus señales' in text,file.name
        assert '[dato personal omitido]' in text
        assert any('mg.hooklight.org' in t for t in texts)
    checks.append(dict(file=str(file.relative_to(ROOT)),pages=len(pdf.pages),text_characters=[len(t) for t in texts],
        email_pages=[i+1 for i,t in enumerate(texts) if 'El correo que recibieron y sus señales' in t],producer=str(pdf.metadata.producer)))

renderer=shutil.which('pdftoppm')
assert renderer,'Poppler is required for visual verification'
dest=ROOT/'revision-pdf';dest.mkdir(exist_ok=True)
def render(file):
    out=dest/file.parent.name;out.mkdir(exist_ok=True)
    subprocess.run([renderer,'-png','-scale-to','900',str(file),str(out/file.stem)],check=True,capture_output=True)
with ThreadPoolExecutor(max_workers=2) as pool:list(pool.map(render,files))

font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
for group in ('correos','informes'):
    pages=sorted((dest/group).glob('*.png'))
    columns=5;tw=250;th=380
    for offset in range(0,len(pages),25):
        chunk=pages[offset:offset+25]
        sheet=Image.new('RGB',(columns*tw,((len(chunk)+columns-1)//columns)*th),'#edf1f5')
        draw=ImageDraw.Draw(sheet)
        for i,page in enumerate(chunk):
            im=Image.open(page).convert('RGB');im.thumbnail((tw-16,th-42))
            x=(i%columns)*tw;y=(i//columns)*th
            sheet.paste(im,(x+(tw-im.width)//2,y+30))
            label=page.stem.removeprefix('defensa-')
            draw.text((x+6,y+4),label,fill='#172c40',font=font)
        sheet.save(dest/(group+'-contacto-'+str(offset//25+1)+'.png'))
(ROOT/'inspeccion-pdf.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')

cards=[]
for cid,item in metadata.items():
    cards.append('<article><h2>'+escape(item['name'])+'</h2><p>'+escape(item['organization_name'])+' · '+escape(item['difficulty'])+' · '+escape(item['status'])+'</p><p>'+escape(item['subject'])+'</p><a href="correos/'+cid+'.pdf">PDF del correo</a> · <a href="correos/'+cid+'.png">Captura</a><br><img loading="lazy" src="correos/'+cid+'.png" alt="Correo renderizado"></article>')
links=''.join('<li><a href="informes/'+file.stem+'.pdf">'+escape(metadata[file.stem]['name'])+'</a></li>' for file in files if file.parent.name=='informes')
html='''<!doctype html><html lang="es-AR"><meta charset="utf-8"><title>F3 · Contenido de defensa v2</title><style>body{font:16px/1.5 Arial;background:#edf1f5;color:#172c40;margin:24px}main{max-width:1200px;margin:auto}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:18px}article{padding:18px;background:white;border:1px solid #ccd5df;border-radius:10px}h2{font-size:20px}img{width:100%;margin-top:16px}a{color:#07549a}</style><main><h1>Defensa v2 · Evidencia de F3</h1><p>QA aislado. Historial sintético; no se enviaron correos. 25 contenidos distintos y métricas conservadas.</p><p>Impresión de evidencia mediante Chromium sobre el HTML real. El motor WeasyPrint de la API no fue ejecutado en el QA nativo.</p><a href="REPORTE.md">Reporte</a> · <a href="metricas-antes-despues.csv">Métricas antes/después</a><h2>Tres informes finales con el correo y sus señales</h2><ul>'''+links+'</ul><h2>25 correos renderizados</h2><div class="grid">'+''.join(cards)+'</div></main></html>'
(ROOT/'index.html').write_text(html,encoding='utf-8')
print(json.dumps({'pdfs':len(checks),'pages':sum(r['pages'] for r in checks),'reports_with_email':sum(bool(r['email_pages']) for r in checks)},ensure_ascii=False))
