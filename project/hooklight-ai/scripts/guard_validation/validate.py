"""Frozen Guard evaluation. Real message payloads are confined to /privado.

Preparation imports only generation code; the risk engine is first imported by
evaluate(), after verifying the pre-existing manifest seal. No sending or
production DB access is supported. See README.md for the reproducible protocol.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import hashlib
from html import escape
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import statistics
from urllib.request import Request, urlopen

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

PRIVATE = Path('/privado')
OUTPUT = Path('/salida')
APP = Path('/app/app')
IMAGE = 'sha256:0079ff5bda46f680b256e5e71ffeaf688084589b6ee34ff2e3408229751bee09'
REVISION = 'b7999b79b64252841c547506409c9c9b2c24a244'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def save(path, value):
    path.write_bytes(encode(value))


def connection():
    url = os.environ['HOOKLIGHT_DATABASE_URL']
    if url != 'postgresql://guard_ciega@guard-ciega-base/guard_ciega_qa':
        raise RuntimeError('Only the dedicated guard-ciega QA database is allowed')
    return psycopg.connect(url, row_factory=dict_row)


class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.links, self.hidden = [], [], 0
    def handle_starttag(self, tag, attrs):
        if tag in {'style', 'script', 'head'}:
            self.hidden += 1
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if href.startswith(('https://', 'http://')):
                self.links.append(href)
    def handle_endtag(self, tag):
        if tag in {'style', 'script', 'head'}:
            self.hidden = max(0, self.hidden - 1)
    def handle_data(self, text):
        if not self.hidden:
            self.parts.append(text)


def render_payload(subject, name, sender, html, attachments=None):
    parser = Visible()
    # Render only reserved Hooklight placeholders; do not invent a third party URL.
    html = html.replace('{{TRACKING_LINK}}', 'https://simulacion.hooklight.test/consulta')
    parser.feed(html)
    return dict(sender=f'{name} <{sender}>', subject=subject,
                body=' '.join(parser.parts), links=list(dict.fromkeys(parser.links)),
                attachments=attachments or [])


def normalize_request(payload):
    # Source A stores DOM anchor objects. Preserve their visible-text evidence.
    result = dict(payload)
    result['links'] = [item['href'] if isinstance(item, dict) else item for item in payload.get('links', [])]
    details = [item for item in payload.get('links', []) if isinstance(item, dict)]
    if details:
        result['link_details'] = details
    return result


def engine_hashes():
    # Includes all app Python/JSON inputs, a superset of scoring modules and lists.
    return {p.relative_to(APP).as_posix(): digest(p.read_bytes())
            for p in sorted(APP.rglob('*')) if p.is_file() and p.suffix in {'.py', '.json'}
            and 'static' not in p.parts and '__pycache__' not in p.parts}


def catalog_snapshot(c):
    # Exact read-only snapshot of all catalog rows and columns, not exported publicly.
    return [r['doc'] for r in c.execute(
        'SELECT to_jsonb(b) doc FROM brand_catalog b ORDER BY id')]


def dependencies_snapshot(c):
    aliases = [r['doc'] for r in c.execute('SELECT to_jsonb(a) doc FROM brand_aliases a ORDER BY id')]
    settings = [r['doc'] for r in c.execute('SELECT to_jsonb(p) doc FROM platform_configuration p ORDER BY singleton')]
    return dict(aliases=aliases, settings=settings)


def freeze_dependencies():
    # Additive seal, before first engine call; never alters labels or original seal.
    assert not (OUTPUT/'ejecucion.json').exists()
    assert not (PRIVATE/'sello-dependencias.json').exists()
    with connection() as c:
        c.execute('SET TRANSACTION READ ONLY')
        snapshot = dependencies_snapshot(c)
    save(PRIVATE/'dependencias-congeladas.json', snapshot)
    seal = dict(frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        dependencies_sha256=digest(encode(snapshot)), aliases_count=len(snapshot['aliases']),
        analysis_ai=[r['document'].get('analysis_ai', False) for r in snapshot['settings']])
    save(PRIVATE/'sello-dependencias.json', seal)
    save(OUTPUT/'sello-dependencias.json', seal)
    print(json.dumps(seal))


def real_cases():
    rows = [json.loads(line) for line in (PRIVATE/'set-ciego-real.jsonl').read_text(
        encoding='utf-8-sig').splitlines() if line.strip()]
    assert len(rows) == 34 and Counter(r['label'] for r in rows) == {'sospechoso': 4, 'legitimo': 30}
    result = []
    for r in rows:
        # Conservative brand-family exclusion, established BEFORE scoring.
        seen = any(term in (str(r.get('from', ''))+' '+str(r.get('origen', ''))).casefold()
                   for term in ('axion', 'cloudflare', 'oracle'))
        result.append(dict(id=r['id'], conjunto='A', etiqueta=r['label'],
            origen='real_local', visto_en_ajuste=seen,
            exposicion='familia_conocida' if seen else 'no_documentada',
            payload=dict(sender=r['from'], subject=r['subject'], body=r['body'],
                         links=r['links'], attachments=r['attachments'], reply_to=r['reply_to'] or '')))
    return result


def synthetic_cases(c):
    # Dataset construction is private; no corpus is committed with the evaluator.
    import importlib.util
    path = PRIVATE / 'preparar_casos_c.py'
    spec = importlib.util.spec_from_file_location('guard_private_cases', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.synthetic_cases(c, render_payload)


def prepare():
    if (PRIVATE/'manifiesto.json').exists():
        raise RuntimeError('Manifest already frozen; preparation must never overwrite it')
    cases = real_cases()
    with connection() as c:
        catalog = catalog_snapshot(c)
        # Latest revision and a deterministic representative rendered artifact per campaign.
        campaigns = c.execute("SELECT id FROM campaigns WHERE id LIKE 'defensa-%' ORDER BY id").fetchall()
        assert len(campaigns) == 25
        binfo = []
        for index, row in enumerate(campaigns, 1):
            records = c.execute('''SELECT a.document->'content'->>'subject' subject,
                a.document->'content'->>'sender_name' sender_name,
                a.document->'content'->>'sender_email' sender_email,
                a.document->'content'->>'html_body' html_body
                FROM campaign_email_artifacts a JOIN campaign_email_revisions r ON r.id=a.revision_id
                WHERE r.campaign_id=%s ORDER BY r.captured_at DESC,a.id LIMIT 1''', (row['id'],)).fetchall()
            origin = 'defensa_artefacto_renderizado'
            if not records:
                records = c.execute('''SELECT subject,sender_name,sender_email,html_body FROM ai_campaign_drafts
                    WHERE campaign_id=%s ORDER BY created_at DESC,id LIMIT 1''', (row['id'],)).fetchall()
                origin = 'defensa_borrador_renderizado'
            if not records:
                cases.append(dict(id=f'B-{index:02}', conjunto='B', etiqueta='sospechoso',
                    visto_en_ajuste=True, exposicion='conservadora_seed_preexistente',
                    origen='defensa_sin_correo_renderizado', payload=None))
                binfo.append(dict(id=f'B-{index:02}', campaign_id=row['id'], origen='sin_contenido'))
                continue
            r = records[0]
            cases.append(dict(id=f'B-{index:02}', conjunto='B', etiqueta='sospechoso', visto_en_ajuste=True,
                exposicion='conservadora_seed_preexistente', origen=origin,
                payload=render_payload(r['subject'], r['sender_name'], r['sender_email'], r['html_body'])))
            binfo.append(dict(id=f'B-{index:02}', campaign_id=row['id'], origen=origin))
        cases += synthetic_cases(c)
        c.execute('CREATE TABLE guard_validation_cases (id text PRIMARY KEY, document jsonb NOT NULL)')
        for r in cases:
            if r['conjunto'] == 'C':
                c.execute('INSERT INTO guard_validation_cases VALUES (%s,%s)', (r['id'], Jsonb(r)))
    assert len(cases) == 119 and len({r['id'] for r in cases}) == 119
    save(PRIVATE/'catalogo-congelado.json', catalog)
    save(PRIVATE/'defensa-origen.json', binfo)
    save(PRIVATE/'manifiesto.json', cases)
    seal = dict(frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        manifest_sha256=digest((PRIVATE/'manifiesto.json').read_bytes()),
        original_A_sha256=digest((PRIVATE/'set-ciego-real.jsonl').read_bytes()),
        catalog_sha256=digest(encode(catalog)), catalog_count=len(catalog),
        image=IMAGE, revision=REVISION, app_hashes=engine_hashes(),
        counts=dict(Counter(r['conjunto'] for r in cases)),
        seen_ids=[r['id'] for r in cases if r['visto_en_ajuste']],
        api_ids=['C-S-17', 'C-S-19', 'C-L-13', 'C-L-14', 'C-L-15'],
        exposure_policy={'A':'Exclude AXION/Cloudflare/Oracle sender or origin families; other exposure is undocumented.',
            'B':'All 25 conservatively marked exposed: seed and templates predate engine tuning; no certified case log.',
            'C':'New content; existing offline generator templates and editorial derivations, not independent attacks.'},
        protocol={'thresholds':['Medio', 'Alto'],
            'distribution_bins':[0,10,20,25,30,40,50,60,70,75,80,90,101],
            'f1_interval':'q=TP/(TP+FP+FN); Wilson(q) then monotone transform 2q/(1+q)',
            'crossing':'Descriptive equal-error-rate threshold(s): minimize abs(FPR-FNR) among integer thresholds 0..101; never deploy or retune',
            'missing':'Keep planned cases in manifest/CSV; exclude missing payloads from metric denominators',
            'duplicates':'Report payload equivalence classes and content concentration; no iid generalization'})
    save(PRIVATE/'sello-pre-ejecucion.json', seal)
    save(OUTPUT/'sello-pre-ejecucion.json', seal)
    print(json.dumps({k:seal[k] for k in ('frozen_at_utc','manifest_sha256','counts','catalog_count','seen_ids')}))


def evaluate():
    seal = json.loads((PRIVATE/'sello-pre-ejecucion.json').read_bytes())
    assert digest((PRIVATE/'manifiesto.json').read_bytes()) == seal['manifest_sha256']
    assert engine_hashes() == seal['app_hashes']
    with connection() as c:
        c.execute('SET TRANSACTION READ ONLY')
        assert digest(encode(catalog_snapshot(c))) == seal['catalog_sha256']
        dependency_seal = json.loads((PRIVATE/'sello-dependencias.json').read_bytes())
        assert digest(encode(dependencies_snapshot(c))) == dependency_seal['dependencies_sha256']
    # Deliberately first import of detection code after the above sealed checks.
    from app.models import EmailAnalysisRequest
    from app.risk_engine import analyze_email_risk
    cases = json.loads((PRIVATE/'manifiesto.json').read_bytes())
    results, parity, statuses = [], [], []
    for r in cases:
        if r['payload'] is None:
            results.append(dict(id=r['id'], conjunto=r['conjunto'], etiqueta=r['etiqueta'],
                visto_en_ajuste=r['visto_en_ajuste'], puntaje=None, nivel='no_evaluable', señales=[]))
            continue
        payload = normalize_request(r['payload'])
        result = analyze_email_risk(EmailAnalysisRequest.model_validate(payload)).model_dump(mode='json')
        statuses.append((result['catalog_status'], result['ai_status']))
        assert result['catalog_status'] == 'available' and result['ai_status'] == 'disabled'
        # Evidence/description can contain real senders/URLs: export codes+weights ONLY.
        signals = [{'codigo':s['code'], 'peso':s['weight']} for s in result['reasons']]
        for s in signals:
            assert re.fullmatch(r'[a-zA-Z0-9_]+', s['codigo']) and isinstance(s['peso'], int)
        results.append(dict(id=r['id'], conjunto=r['conjunto'], etiqueta=r['etiqueta'],
            visto_en_ajuste=r['visto_en_ajuste'], puntaje=result['risk_score'], nivel=result['risk_level'], señales=signals))
        if r['id'] in seal['api_ids']:
            assert r['conjunto'] == 'C'  # No real payload is ever sent over HTTP.
            request = Request('http://p4-guard-pantalla:8010/v1/emails/analyze',
                data=json.dumps(payload).encode(), headers={'Content-Type':'application/json',
                    'Authorization':'Bearer p4-synthetic-qa-session'})
            with urlopen(request, timeout=30) as response:
                api = json.load(response)
            # Compare under identical QA context as well as the 114-brand evaluation context.
            main_database = os.environ['HOOKLIGHT_DATABASE_URL']
            try:
                os.environ['HOOKLIGHT_DATABASE_URL'] = 'postgresql://p4_guard@p4-guard-base/p4_guard_qa'
                direct_qa = analyze_email_risk(EmailAnalysisRequest.model_validate(payload)).model_dump(mode='json')
            finally:
                os.environ['HOOKLIGHT_DATABASE_URL'] = main_database
            parity.append(dict(id=r['id'], iguales_todos_los_campos=direct_qa == api,
                igualdad_con_catalogo_evaluacion=result == api,
                puntaje=direct_qa['risk_score'], nivel=direct_qa['risk_level'],
                puntaje_catalogo_evaluacion=result['risk_score']))
    assert len(parity) == 5
    assert engine_hashes() == seal['app_hashes']
    save(OUTPUT/'paridad-api.json', parity)
    save(PRIVATE/'resultados-privados.json', results)
    with (OUTPUT/'resultados.csv').open('w', encoding='utf-8', newline='') as f:
        fields = ['id','conjunto','etiqueta','visto_en_ajuste','puntaje','nivel','señales']
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for r in results:
            writer.writerow({**r, 'señales':json.dumps(r['señales'], ensure_ascii=False)})
    save(OUTPUT/'ejecucion.json', dict(evaluated_at_utc=datetime.now(timezone.utc).isoformat(),
        manifest_sha256=seal['manifest_sha256'], hashes_unchanged=True,
        engine_versions=sorted({analyze_email_risk(EmailAnalysisRequest()).engine_version}),
        record_count=len(results), evaluated_count=sum(r['puntaje'] is not None for r in results),
        non_evaluable_count=sum(r['puntaje'] is None for r in results),
        api_all_equal=all(p['iguales_todos_los_campos'] for p in parity)))
    print(json.dumps(dict(evaluated=sum(r['puntaje'] is not None for r in results),
                         api_equal=sum(p['iguales_todos_los_campos'] for p in parity))))


def verify_contexts():
    """Supplementary five-case check; never rereads A or overwrites first run."""
    from app.models import EmailAnalysisRequest
    from app.risk_engine import analyze_email_risk
    seal = json.loads((PRIVATE/'sello-pre-ejecucion.json').read_bytes())
    assert digest((PRIVATE/'manifiesto.json').read_bytes()) == seal['manifest_sha256']
    assert engine_hashes() == seal['app_hashes']
    cases = json.loads((PRIVATE/'manifiesto.json').read_bytes())
    checks = []
    for r in cases:
        if r['id'] not in seal['api_ids']:
            continue
        assert r['conjunto'] == 'C'
        payload = normalize_request(r['payload'])
        direct = analyze_email_risk(EmailAnalysisRequest.model_validate(payload)).model_dump(mode='json')
        req = Request('http://p4-guard-pantalla:8010/v1/emails/analyze',data=json.dumps(payload).encode(),
            headers={'Content-Type':'application/json','Authorization':'Bearer p4-synthetic-qa-session'})
        with urlopen(req,timeout=30) as response:
            api=json.load(response)
        checks.append(dict(id=r['id'], campos_diferentes=sorted(k for k in direct if direct[k]!=api[k]),
            puntaje_y_nivel_iguales=all(direct[k]==api[k] for k in ('risk_score','risk_level')),
            ai_status_principal=direct['ai_status'],ai_status_qa=api['ai_status']))
    save(OUTPUT/'paridad-contextos.json',checks)
    print(json.dumps(checks))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['prepare', 'freeze-dependencies', 'evaluate', 'verify-contexts', 'summary'])
    args = parser.parse_args()
    if args.phase == 'prepare':
        prepare()
    elif args.phase == 'freeze-dependencies':
        freeze_dependencies()
    elif args.phase == 'evaluate':
        evaluate()
    elif args.phase == 'verify-contexts':
        verify_contexts()
    else:
        from summarize import summarize
        summarize(PRIVATE, OUTPUT)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        import traceback
        (PRIVATE/'ultimo-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        print('Validation stopped:', type(error).__name__, '; diagnostic confined to /privado/ultimo-error.log')
        raise SystemExit(1)
