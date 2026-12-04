"""F1: control después del arreglo, no ciego. Does not change Stage C artifacts.

Database mode accepts only the dedicated QA sockets. Snapshot mode reads sealed
inputs without a database and explicitly reports that limitation. Real payloads
are processed in memory; only IDs, scores and signal codes leave it.
"""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from validate import (PRIVATE, OUTPUT, digest, encode, save, catalog_snapshot,
                      dependencies_snapshot, normalize_request, engine_hashes)
from summarize import matrix
import validate

DSNS = {
    'postgresql://f1_dominios@/hooklight_f1_dominios?host=/var/run/postgresql',
    'postgresql://f1_dominios@/hooklight_f1_dominios?host=/qa-pg/tmp',
}


def measure(phase):
    dsn = os.environ['HOOKLIGHT_DATABASE_URL']
    assert dsn in DSNS
    seal = json.loads((PRIVATE/'sello-pre-ejecucion.json').read_bytes())
    assert digest((PRIVATE/'manifiesto.json').read_bytes()) == seal['manifest_sha256']
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        c.read_only = True
        assert digest(encode(catalog_snapshot(c))) == seal['catalog_sha256']
        dep = json.loads((PRIVATE/'sello-dependencias.json').read_bytes())
        assert digest(encode(dependencies_snapshot(c))) == dep['dependencies_sha256']
        domains = [] if phase == 'before' else c.execute(
            'SELECT * FROM brand_family_domains ORDER BY family_id,domain').fetchall()
    evaluate(phase,seal,domains,'PostgreSQL QA F1')


def evaluate(phase,seal,domains,environment):
    from app.models import EmailAnalysisRequest
    from app.risk_engine import analyze_email_risk
    cases = [r for r in json.loads((PRIVATE/'manifiesto.json').read_bytes()) if r['conjunto'] in {'A','C'}]
    assert len(cases) == 94
    rows = []
    for row in cases:
        result = analyze_email_risk(EmailAnalysisRequest.model_validate(normalize_request(row['payload'])))
        assert result.catalog_status == 'available' and result.ai_status == 'disabled'
        rows.append(dict(id=row['id'], conjunto=row['conjunto'], etiqueta=row['etiqueta'],
                         visto_en_ajuste=row['visto_en_ajuste'], puntaje=result.risk_score,
                         nivel=result.risk_level,
                         señales=[dict(codigo=r.code,peso=r.weight) for r in result.reasons]))
    baseline = {r['id']:r for r in json.loads((PRIVATE/'resultados-privados.json').read_bytes())}
    metrics = {}
    for group in ('A','C','A+C'):
        metrics[group] = {}
        for mode in ('todos','sin_vistos'):
            selected = [r for r in rows if (group == 'A+C' or r['conjunto'] == group)
                        and (mode == 'todos' or not r['visto_en_ajuste'])]
            metrics[group][mode] = dict(n=len(selected),medio=matrix(selected,25),alto=matrix(selected,50))
    differences = [dict(id=r['id'],antes=baseline[r['id']],despues=r) for r in rows if r != baseline[r['id']]]
    output = dict(titulo='control después del arreglo, no ciego',fase=phase,n=len(rows),
                  entorno=environment,
                  timestamp_utc=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=seal['manifest_sha256'],catalog_sha256=seal['catalog_sha256'],
                  domains_sha256=digest(json.dumps(domains,default=str,sort_keys=True).encode()),
                  metricas=metrics,cambios_desde_etapa_c=differences,app_hashes=engine_hashes())
    save(OUTPUT/f'control-{phase}.json',output)
    with (OUTPUT/f'resultados-{phase}.csv').open('w',encoding='utf-8',newline='') as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({**r,'señales':json.dumps(r['señales'],ensure_ascii=False)} for r in rows)
    print(json.dumps(dict(fase=phase,n=len(rows),cambios_desde_etapa_c=len(differences))))


def measure_snapshot(phase,private,output,schema):
    """Explicit offline fallback: same sealed inputs, no database or API claim."""
    global PRIVATE, OUTPUT
    PRIVATE=private.resolve(); OUTPUT=output.resolve(); OUTPUT.mkdir(parents=True,exist_ok=True)
    seal=json.loads((PRIVATE/'sello-pre-ejecucion.json').read_bytes())
    assert digest((PRIVATE/'manifiesto.json').read_bytes())==seal['manifest_sha256']
    brands=json.loads((PRIVATE/'catalogo-congelado.json').read_bytes())
    assert digest(encode(brands))==seal['catalog_sha256']
    dependencies=json.loads((PRIVATE/'dependencias-congeladas.json').read_bytes())
    dep_seal=json.loads((PRIVATE/'sello-dependencias.json').read_bytes())
    assert digest(encode(dependencies))==dep_seal['dependencies_sha256']
    for b in brands:
        b['aliases']=[a['alias'] for a in dependencies['aliases'] if a['brand_id']==b['id']]
    domains=[]
    if phase=='after':
        sql=schema.read_text(encoding='utf-8-sig')
        member_sql=sql.split(') AS members',1)[0].rsplit('JOIN (VALUES',1)[1]
        members=dict(re.findall(r"\('([^']+)','([^']+)'\)",member_sql))
        domain_sql=sql.split('INSERT INTO brand_family_domains VALUES',1)[1]
        matches=re.findall(r"\('([^']+)','([^']+)','(identity|tracking)','([^']+)',DATE '([0-9-]+)'\)",domain_sql)
        assert len(matches)==17 and len({r[0] for r in matches})==6
        domains=[dict(family_id=f,domain=d,purpose=p,source_url=s,verified_on=v) for f,d,p,s,v in matches]
        for b in brands:
            family=members.get(b['canonical_name'])
            b['family_id']=family
            b['family_domains']=sorted(r['domain'] for r in domains if r['family_id']==family and r['purpose']=='identity')
            b['tracking_domains']=sorted(r['domain'] for r in domains if r['family_id']==family and r['purpose']=='tracking')
    import app
    from app.platform_settings import defaults
    assert len(dependencies['settings'])==1
    config=dict(defaults(),**dependencies['settings'][0]['document'])
    assert config['analysis_ai'] is False
    validate.APP=Path(app.__file__).parent
    with patch('app.risk_signals.catalog',return_value=(brands,'available')), \
         patch('app.platform_settings.settings',return_value=(config,dependencies['settings'][0]['version'])):
        evaluate(phase,seal,domains,'snapshots sellados; sin PostgreSQL ni API; relaciones leídas del SQL 099, ejecución SQL pendiente')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase',choices=['before','after'])
    parser.add_argument('--snapshot-private',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--schema',type=Path)
    args = parser.parse_args()
    try:
        if args.snapshot_private:
            assert args.output and args.schema
            measure_snapshot(args.phase,args.snapshot_private,args.output,args.schema)
        else:
            measure(args.phase)
    except Exception as error:
        # Do not print validation exceptions that could contain a real payload.
        print('Control F1 detenido:',type(error).__name__)
        raise SystemExit(1)
