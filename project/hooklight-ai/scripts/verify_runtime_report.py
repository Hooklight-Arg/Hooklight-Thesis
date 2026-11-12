"""Check installed report assets and render one synthetic PDF, without DB reads."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]
SOURCE=ROOT/'project/hooklight-ai/api/app'
OUT=ROOT/'outputs/grafana-alignment'


def main():
    names=['final_report.py','client_report.py','report_email_projection.py','report_charts.py','pdf_documents.py']
    names += [str(p.relative_to(SOURCE)).replace('\\','/') for folder in ['report_templates','report_queries']
              for p in (SOURCE/folder).rglob('*') if p.is_file()]
    code='''import base64,hashlib,json,pathlib,runpy
from app.client_report import build_client_report_html,render_client_report_pdf
names=NAMES
root=pathlib.Path('/app/app')
hashes={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in names}
fixture=runpy.run_path('/app/scripts/validate_final_report_weasyprint.py')['fixture']
from app.final_report import build_campaign_final_report_html,build_campaign_final_report_pdf
data=fixture(opened=8,clicked=6)
print(json.dumps({'hashes':hashes,'pdf':base64.b64encode(build_campaign_final_report_pdf(data)).decode(),
                  'html':build_campaign_final_report_html(data)}))
'''.replace('NAMES',repr(names))
    raw=subprocess.run(['docker','compose','exec','-T','hooklight-ai','python','-'],cwd=ROOT,
                       input=code,text=True,encoding='utf-8',capture_output=True,check=True).stdout
    result=json.loads(raw)
    local={name:hashlib.sha256((SOURCE/name).read_bytes()).hexdigest() for name in names}
    assert local==result['hashes'],'Installed report differs from checkout'
    OUT.mkdir(parents=True,exist_ok=True)
    pdf_dir=ROOT/'output/pdf/grafana-alignment'
    pdf_dir.mkdir(parents=True,exist_ok=True)
    pdf=pdf_dir/'informe-validacion.pdf'
    pdf.write_bytes(base64.b64decode(result['pdf']))
    (OUT/'informe-validacion.html').write_text(result['html'],encoding='utf-8')
    evidence={'status':'PASS','matched_files':len(names),'hashes':local,'pdf':str(pdf)}
    (OUT/'runtime-report.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
    print(json.dumps({'status':'PASS','matched_files':len(names),'pdf':str(pdf)}))


if __name__=='__main__':main()
