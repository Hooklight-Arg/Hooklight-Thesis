"""Read-only LOCAL HTTP checks; the only POST parses a synthetic workbook."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import load_workbook


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    base='http://127.0.0.1:8010';static=Path(__file__).resolve().parents[1]/'api/app/static'
    files=['intake.html','intake.js','intake.css','intake-terms.html','intake-renewal.js','renewal-diff.js','plantilla_participantes_hooklight.xlsx','documento_informativo_previo_hooklight.pdf']
    checks={}
    for name in files:
        with urlopen(base+'/intake/'+name,timeout=10) as response:content=response.read()
        checks[name]=hashlib.sha256(content).hexdigest()
        assert checks[name]==hashlib.sha256((static/name).read_bytes()).hexdigest(),name
    with urlopen(base+'/openapi.json',timeout=10) as response:schema=json.load(response)
    participant=schema['components']['schemas']['IntakeParticipantInput']
    assert participant['properties']['age']['enum']==['18-25','26-35','36-45','46-55','56+']
    assert 'age' in participant['required']
    workbook=load_workbook(static/'plantilla_participantes_hooklight.xlsx');sheet=workbook['Participantes']
    for row in [6,7]:
        for column,value in enumerate(['Eva','Ejemplo','eva@example.org','Soporte','Analista','26-35',None],1):sheet.cell(row,column,value)
    stream=BytesIO();workbook.save(stream)
    request=Request(base+'/intake/participants/parse',data=stream.getvalue(),headers={'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'},method='POST')
    try:
        urlopen(request,timeout=10)
    except HTTPError as error:
        assert error.code==400
        message=json.load(error)['detail']
        assert 'eva@example.org' in message and 'filas 6 y 7' in message
    else:raise AssertionError('Repeated addresses must block the import')
    result={'status':'PASS','served_sha256':checks,'required_age_band_schema':True,'synthetic_parser_duplicate_block':True,'authorization_submitted':False}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'status':'PASS','served_assets_matched':len(checks),'required_age_band_schema':True,'synthetic_parser_duplicate_block':True,'authorization_submitted':False}))


if __name__=='__main__':main()
