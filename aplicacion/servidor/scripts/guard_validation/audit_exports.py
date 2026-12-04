"""Fail closed if public artifacts contain literal identifiers from private A.

This is a supplementary leakage check, not proof of semantic anonymization.
Diagnostics print only counts and artifact paths, never matched private text.
"""
import argparse
import csv
from email.utils import getaddresses
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


def audit(private, output, code):
    source=private/'set-ciego-real.jsonl'
    seal=json.loads((private/'sello-pre-ejecucion.json').read_bytes())
    assert hashlib.sha256(source.read_bytes()).hexdigest()==seal['original_A_sha256']
    assert hashlib.sha256((private/'manifiesto.json').read_bytes()).hexdigest()==seal['manifest_sha256']
    cases=[json.loads(line) for line in source.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    tokens=set()
    for row in cases:
        for field in ('from','reply_to'):
            value=row.get(field) or ''
            if len(value)>8:
                tokens.add(value)
            for _,address in getaddresses([value]):
                if '@' in address:
                    tokens.add(address)
        for field in ('subject','body'):
            value=row.get(field) or ''
            if len(value)>12:
                tokens.add(value)
        for link in row['links']:
            value=link.get('href','') if isinstance(link,dict) else link
            if len(value)>12:
                tokens.add(value)
            hostname=urlsplit(value).hostname or ''
            if hostname and hostname not in {'localhost','127.0.0.1'}:
                tokens.add(hostname)
    files=[p for root in (output,code) for p in root.rglob('*') if p.is_file()
           and p.suffix in {'.py','.json','.md','.csv','.yml','.txt'}]
    leaks=[]
    for path in files:
        text=path.read_text(encoding='utf-8-sig').casefold()
        count=sum(token.casefold() in text for token in tokens)
        if count:
            leaks.append({'archivo':str(path),'coincidencias':count})
    rows=list(csv.DictReader((output/'resultados.csv').open(encoding='utf-8')))
    assert len(rows)==119
    assert list(rows[0])==['id','conjunto','etiqueta','visto_en_ajuste','puntaje','nivel','señales']
    assert sum(bool(r['puntaje']) for r in rows)==115
    for row in rows:
        for signal in json.loads(row['señales']):
            assert set(signal)=={'codigo','peso'}
            assert re.fullmatch(r'[a-zA-Z0-9_]+',signal['codigo'])
            assert type(signal['peso']) is int
    if leaks:
        print(json.dumps({'estado':'FAIL','archivos':leaks},ensure_ascii=False))
        raise SystemExit(1)
    result={'estado':'PASS','archivos_revisados':len(files),'coincidencias_sensibles':0,
            'filas_csv':len(rows),'filas_evaluadas':115,'manifiesto_sin_cambios':True,
            'A_original_sin_cambios':True,'nota':'Control literal suplementario; exportación además usa lista de campos permitidos.'}
    (output/'auditoria-privacidad.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--private',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--code',type=Path,required=True)
    args=parser.parse_args()
    audit(args.private,args.output,args.code)
