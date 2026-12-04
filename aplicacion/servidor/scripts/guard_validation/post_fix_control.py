"""Control después del arreglo, no ciego. Never overwrites Stage C artifacts."""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

from validate import (PRIVATE, OUTPUT, digest, encode, save, connection, catalog_snapshot,
                      dependencies_snapshot, normalize_request, engine_hashes)
from summarize import matrix, fmt

STAGE_C=Path('/etapa-c')


def measure(phase):
    seal=json.loads((PRIVATE/'sello-pre-ejecucion.json').read_bytes())
    assert digest((PRIVATE/'manifiesto.json').read_bytes())==seal['manifest_sha256']
    with connection() as c:
        c.execute('SET TRANSACTION READ ONLY')
        assert digest(encode(catalog_snapshot(c)))==seal['catalog_sha256']
        dep=json.loads((PRIVATE/'sello-dependencias.json').read_bytes())
        assert digest(encode(dependencies_snapshot(c)))==dep['dependencies_sha256']
    from app.models import EmailAnalysisRequest
    from app.risk_engine import analyze_email_risk
    cases=[r for r in json.loads((PRIVATE/'manifiesto.json').read_bytes()) if r['conjunto'] in {'A','C'}]
    assert len(cases)==94
    results=[]
    for row in cases:
        result=analyze_email_risk(EmailAnalysisRequest.model_validate(normalize_request(row['payload'])))
        assert result.catalog_status=='available' and result.ai_status=='disabled'
        signals=[dict(codigo=r.code,peso=r.weight) for r in result.reasons]
        assert all(re.fullmatch('[a-zA-Z0-9_]+',s['codigo']) and type(s['peso']) is int for s in signals)
        results.append(dict(id=row['id'],conjunto=row['conjunto'],etiqueta=row['etiqueta'],
            visto_en_ajuste=row['visto_en_ajuste'],puntaje=result.risk_score,nivel=result.risk_level,señales=signals))
    baseline={r['id']:r for r in json.loads((PRIVATE/'resultados-privados.json').read_bytes())}
    changed=[dict(id=r['id'],conjunto=r['conjunto'],antes=baseline[r['id']],despues=r)
             for r in results if r!=baseline[r['id']]]
    if phase=='before':
        assert not changed, 'Original A/C scores must be reproduced before testing the fix'
    else:
        targets={'real-legitimo-28','real-legitimo-29','real-legitimo-30'}
        bad={'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch'}
        assert all(not bad & {s['codigo'] for s in r['señales']} for r in results if r['id'] in targets)
    metrics={}
    for group in ('A','C','A+C'):
        metrics[group]={}
        for mode in ('todos','sin_vistos'):
            rows=[r for r in results if (group=='A+C' or r['conjunto']==group)
                  and (mode=='todos' or not r['visto_en_ajuste'])]
            metrics[group][mode]=dict(n=len(rows),medio=matrix(rows,25),alto=matrix(rows,50))
    output=dict(titulo='control después del arreglo, no ciego',fase=phase,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),manifest_sha256=seal['manifest_sha256'],
        catalog_sha256=seal['catalog_sha256'],n=len(results),metricas=metrics,cambios=changed,
        app_hashes=engine_hashes())
    save(OUTPUT/f'control-{phase}.json',output)
    with (OUTPUT/f'resultados-{phase}.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(results[0]))
        writer.writeheader()
        for r in results:
            writer.writerow({**r,'señales':json.dumps(r['señales'],ensure_ascii=False)})
    print(json.dumps(dict(fase=phase,n=len(results),ids_cambiados=[r['id'] for r in changed])))


def parity():
    # All payloads below are synthetic, authored regression checks, not A data.
    from app.models import EmailAnalysisRequest
    from app.risk_engine import analyze_email_risk
    os.environ['HOOKLIGHT_DATABASE_URL']='postgresql://p4_guard@p4-guard-base/p4_guard_qa'
    checks=[]
    for index,domain in enumerate(('google.com','google-security.com','goog1e.com'),1):
        payload=dict(sender=f'Google <avisos@{domain}>',subject='Información del servicio',
            body='Resumen informativo disponible.',links=['https://cloud.google.com/','https://policies.google.com/terms',
                                                         'https://c.gle/synthetic'])
        direct=analyze_email_risk(EmailAnalysisRequest.model_validate(payload)).model_dump(mode='json')
        request=Request('http://p4-guard-pantalla:8010/v1/emails/analyze',data=json.dumps(payload).encode(),
            headers={'Content-Type':'application/json','Authorization':'Bearer p4-synthetic-qa-session'})
        with urlopen(request,timeout=20) as response:
            api=json.load(response)
        assert direct==api
        codes={r['code'] for r in api['reasons']}
        if domain=='google.com':
            assert not {'brand_sender_mismatch','display_brand_mismatch','brand_link_mismatch','lookalike_domain'} & codes
        else:
            assert {'brand_sender_mismatch','display_brand_mismatch'} <= codes
        checks.append(dict(id=f'QA-G-{index}',identico=True,puntaje=api['risk_score'],nivel=api['risk_level'],
                           señales=[dict(codigo=r['code'],peso=r['weight']) for r in api['reasons']]))
    save(OUTPUT/'paridad-qa-19487.json',checks)
    print(json.dumps(checks))


def report():
    before=json.loads((OUTPUT/'control-before.json').read_bytes())
    after=json.loads((OUTPUT/'control-after.json').read_bytes())
    assert [name for name in before['app_hashes'] if before['app_hashes'][name]!=after['app_hashes'][name]]==['risk_signals.py']
    lines=['# Control después del arreglo, no ciego', '',
        'Fecha: 17/11/2026. Arreglo acotado de dominios oficiales de Google; sin cambios de pesos, topes ni umbrales. Candidato aplicado únicamente a QA 19487. Esta tarea no instaló ni reinició LOCAL. Sin push.', '',
        '## Causa y corrección', '',
        'El catálogo congelado contiene Google con sitio y dominio de correo regional `google.com.ar`, y Google Gemini con `gemini.google.com`. La función comparaba cada ficha por separado y no conocía su relación con `google.com`. Por eso podía sumar señales de marca para avisos emitidos desde ese dominio, y tratar enlaces a servicios hermanos como ajenos. La comparación por sufijo ya era correcta; faltaba representar explícitamente la familia de dominios.', '',
        'Se agregó un resolvedor de dominios de marca que relaciona las identidades exactas Google, Google Cloud, Google Gemini y Google Workspace con `google.com` y `google.com.ar`, solo si la ficha ya tiene un host situado dentro de esas raíces. La comprobación usa igualdad o sufijo con punto. No se infieren padres o equivalencias regionales para otras marcas. Un sitio alojado por otra empresa en un proveedor compartido tampoco hereda esta relación.', '',
        'La segunda parte del mismo problema era un host de seguimiento de esta familia. Se reconoce `c.gle` únicamente como seguimiento para una identidad Google y un remitente alineado, mediante la señal informativa existente de peso cero; no se acepta como dominio de correo. No es una excepción global para otras marcas. Su uso consta en el [boletín oficial de Android](https://developer.android.com/newsletter/play-monthly/2026/content/october).', '',
        'Esto expresa correspondencia de marca, no autenticación del remitente: SPF/DKIM siguen sin evaluarse. Un enlace externo, adjunto riesgoso o solicitud sensible conserva sus señales. La documentación oficial de [Google Cloud sobre notificaciones](https://docs.cloud.google.com/resource-manager/docs/managing-notification-contacts) confirma el dominio de remitentes de estas comunicaciones.', '',
        '## Protocolo', '',
        f"Se reutilizó el manifiesto original sin cambiar casos ni etiquetas: SHA-256 `{after['manifest_sha256']}`. Catálogo de 114 marcas y configuración congelados: SHA-256 `{after['catalog_sha256']}`. Se repitieron A=34 y C=60, sin B. La corrida anterior al arreglo reprodujo exactamente los 94 resultados originales. Los correos A se procesaron en memoria desde `datos-locales/`; a la API solo viajaron casos sintéticos.", '',
        'El evaluador original y todos los archivos de la Etapa C permanecen intactos. Este control usa una entrada separada `post_fix_control.py` y una carpeta distinta. Al haber usado hallazgos de A para corregir el motor, estos resultados no son una nueva validación ciega y no reemplazan las cifras originales.', '',
        '## Cambios por caso', '',
        '| ID | Conjunto | Puntaje antes | Nivel antes | Puntaje después | Nivel después | Señales después |',
        '|---|---|---:|---|---:|---|---|']
    for change in after['cambios']:
        b,a=change['antes'],change['despues']
        signals=', '.join(f"{s['codigo']}:{s['peso']}" for s in a['señales']) or 'sin señales'
        lines.append(f"| {a['id']} | {a['conjunto']} | {b['puntaje']} | {b['nivel']} | {a['puntaje']} | {a['nivel']} | {signals} |")
    lines+=['',f"Cambios detectados: {len(after['cambios'])} de 94 casos. Los demás resultados, incluidos códigos y pesos, son iguales.", '',
        '## Métricas comparables', '',
        'Positivo=sospechoso. ≥Medio=25, ≥Alto=50, sin modificaciones. Porcentajes [IC95 Wilson]; F1 mediante la transformación del intervalo de q documentada en la Etapa C. Los intervalos conservan las limitaciones de muestra pequeña y dependencia. “Sin vistos” conserva exactamente la exclusión original y no acredita ceguera después del arreglo.', '']
    for mode,title in (('todos','Todos'),('sin_vistos','Exclusión original de vistos')):
        lines+=['### '+title,'', '| Conjunto | Momento | Umbral | n | TP | FN | FP | TN | Recall | FPR | Precisión | Exactitud | F1 |',
                '|---|---|---|---:|---:|---:|---:|---:|---|---|---|---|---|']
        for group in ('A','C','A+C'):
            for key,title_t in (('medio','≥Medio'),('alto','≥Alto')):
                for data,moment in ((before,'Antes'),(after,'Después')):
                    gm=data['metricas'][group][mode]; m=gm[key]
                    values=[group,moment,title_t,str(gm['n']),*(str(m['matriz'][k]) for k in ('TP','FN','FP','TN')),
                            *(fmt(m[k]) for k in ('recall','falsos_positivos','precision','exactitud','F1'))]
                    lines.append('| '+' | '.join(values)+' |')
        lines.append('')
    lines+=['## Regresiones y QA', '',
        f"SHA-256 de `risk_signals.py`: antes `{before['app_hashes']['risk_signals.py']}`; después `{after['app_hashes']['risk_signals.py']}`. La comparación de hashes verifica que es el único módulo de aplicación cambiado entre las dos imágenes QA. `risk_engine.py`, sus pesos/topes y los cortes 25/50/75 se mantienen idénticos.", '',
        '- Las regresiones sintéticas fallaron con el motor previo: 13 fallos y 22 aprobadas. Con el arreglo: 227 pruebas aprobadas (35 nuevas y 192 existentes de motor/evidencias); un aviso de deprecación de una dependencia.',
        '- Se cubren catálogo regional, fichas de servicio por separado y combinadas, enlaces a subdominios hermanos, dominios parecidos, sufijos engañosos, ausencia de inferencia para otras marcas y conservación de riesgos de contenido/adjuntos/enlaces externos.',
        '- Tres casos sintéticos contrastan la función directa con la API publicada en 19487, bajo su mismo catálogo QA de ocho marcas. Se exige igualdad completa de respuestas y señales de marca ausentes/presentes según corresponda. La medición A/C usa el catálogo congelado de 114 marcas, sin modificar el catálogo QA.',
        '- `control-before.json` y `control-after.json` registran métricas, errores completos y hashes; `resultados-before.csv` y `resultados-after.csv` contienen solo metadatos permitidos. `paridad-qa-19487.json` documenta el contraste por API.',
        '- Los tres correos que motivaron el arreglo ya son casos conocidos. Para estimar efectividad posterior hará falta otra muestra independiente. No se actualizan las métricas ni el reporte de la Etapa C.', '',
        '## Estado', '',
        'Commit local indicado en `commit-local.txt`. Se conserva QA 19487 con la imagen candidata del arreglo; la base auxiliar de control se devuelve a detenida. La instalación en LOCAL queda para la tanda con los arreglos del QA #1. No se tocó auxilio ni se borraron recursos preexistentes.', '',
        'La inspección final de metadatos muestra LOCAL con la misma imagen `0079ff5b…` registrada en la Etapa C, pero otra identidad y hora de inicio (17/11, 23:46:30 UTC). Esa recreación queda fuera de las acciones de esta tarea, cuyos comandos solo administraron los servicios QA indicados. No se afirma continuidad del contenedor LOCAL respecto del registro anterior. Detalle en `estado-final.json`.', '']
    (OUTPUT/'REPORTE.md').write_text('\n'.join(lines),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('phase',choices=['before','after','parity','report'])
    args=parser.parse_args()
    try:
        if args.phase in {'before','after'}:
            measure(args.phase)
        elif args.phase=='parity':
            parity()
        else:
            report()
    except Exception as error:
        import traceback
        (PRIVATE/'ultimo-error-control-google.log').write_text(traceback.format_exc(),encoding='utf-8')
        print('Control stopped:',type(error).__name__,'; diagnostic remains private')
        raise SystemExit(1)
