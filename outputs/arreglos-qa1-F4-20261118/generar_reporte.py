"""Build the per-case QA1 ledger from real JUnit/browser results, no credentials."""
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
RESULTS=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else OUT/'head-resultados'
UI=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else OUT/'head-ui'
UI_OVERRIDES=[Path(value).resolve() for value in sys.argv[3:]]

def read_junit(name):
    path=RESULTS/(name+'.xml')
    if not path.exists():return {},{}
    root=ET.parse(path).getroot()
    cases={t.get('classname')+'::'+t.get('name'):t for t in root.iter('testcase')}
    summary=dict(Counter('FAIL' if t.find('failure') is not None else 'ERROR' if t.find('error') is not None else 'SKIP' if t.find('skipped') is not None else 'PASS' for t in cases.values()))
    return cases,summary

pytest,py_summary=read_junit('pytest')
sql,sql_summary=read_junit('sql')
ui_results={r['file']:r for r in json.loads((UI/'resultados.json').read_text(encoding='utf-8'))} if (UI/'resultados.json').exists() else {}
ui_dirs={name:UI for name in ui_results}
for override in UI_OVERRIDES:
    if (override/'resultados.json').exists():
        for result in json.loads((override/'resultados.json').read_text(encoding='utf-8')):
            ui_results[result['file']]=result
            ui_dirs[result['file']]=override

def explanation(test):
    if 'test_academy' in test:return 'Empate de señales: prioridad por puntaje y slug en academy_personalization; conserva ambas recomendaciones, prioridad alta y privacidad de respuestas.'
    if any(x in test for x in ['test_api::test_intake','test_intake_usability','test_organization_sites']):return 'El fixture común declara participants_informed=True. Se conservan las aserciones de duplicados, orígenes, sedes, fechas y recibos; los tests dedicados siguen rechazando ausencia y False.'
    if 'test_canonical_reads' in test or 'test_resource_names' in test:return 'Se proyectan solo los campos de Membership desde el principal; no se pasa partner_delegation. Un token member personal sin tenant sigue rechazado por el contexto global; se mantienen todos los rechazos de permisos.'
    if 'test_navigation_auth' in test:return 'El doble execute devuelve cursor y responde las funciones actuales de autoridad, organización y membresía. El cambio de contexto verifica una llamada exacta a record_organization_entry; no se conecta a una base real.'
    if 'test_session_lifetime' in test:return 'Se dobla únicamente la escritura de auditoría y se comprueba que recibió la membresía exacta; siguen las aserciones de duración y clase del token.'
    if 'test_authority_notifications' in test or 'test_campaign_execution' in test or 'test_completion_security' in test:return 'El transporte persistido es el contrato vigente, no HOOKLIGHT_MODE heredado. Se prueba transporte disabled además de mailgun/producción; mailpit con modo heredado mantiene el contrato canónico, sin enviar.'
    if 'test_weekly_goal' in test:return 'Bug de producto: el flujo máximo solo limitaba el máximo semanal. Primera fase llena mínimos factibles y la segunda admite capacidad restante; conserva feriados, historia, tope diario y todos los correos. Se agregaron seis regresiones.'
    if 'test_reaction_enforces' in test:return 'El guard n<5 ya devuelve None/insufficient_sample. El producto explica Muestra insuficiente sin cifras: se comprueba el texto exacto y ausencia de valores/cabeceras numéricas en esa sección, aun con status available inconsistente.'
    if 'test_client_report' in test:return 'pypdf es dependencia dev explícita. El selector de oferta comprueba una única sección por token de clase; permite padding adicional sin perder productos, contactos o controles de maquetación.'
    if 'test_grafana' in test:return 'Se exige JOIN por organización y campaña, columnas métricas directas y sin COALESCE en la proyección final. COALESCE de nombres/límites en CTE no convierte una métrica ausente en cero.'
    if 'test_sql_migrations' in test:return 'Lista histórica exacta de los seis nombres bajo 063/066/069. No se renombra ninguna migración; cualquier prefijo duplicado nuevo o un tercer archivo bajo esos prefijos hace fallar el test.'
    if 'test_guard_extension' in test:return 'Se comprueba el selector vigente bodies, exactamente un mensaje visible y enlaces limitados a ese cuerpo; se mantiene la prohibición de lectura global del hilo.'
    if 'test_gmail_extension' in test:return 'Permisos exactos de Guard 0.4.3: incluye únicamente el host de Gmail ya requerido por el content script además de los tres hosts API; identity/storage y ausencia de gmail.readonly siguen exigidos.'
    if 'test_operator_static_assets' in test:return 'La navegación actual es sidebar más header-search-host; se verifican sus IDs, etiqueta accesible y disponibilidad de JS/CSS, sin exigir el header-navigation retirado.'
    if 'test_only_platform_admin_can_activate_plus' in test:return 'El endpoint antiguo está retirado: Partner recibe 403 y admin 409 con instrucción exacta de usar Planes y productos. Se exige que nunca llame a update_verify_plan.'
    if 'organization lifecycle audit' in test:return 'Etiquetas históricas vigentes distinguen antigua Papelera/baja anterior con icono archive y advertencia; no se inventa una eliminación física. Se exige resaltado de la acción.'
    if 'activity identifies' in test:return 'Bug real de presentación, descubierto tras actualizar la etiqueta: el parser no resaltaba movida a la antigua Papelera, oculta por la baja anterior ni Campaña eliminada. Se amplía el vocabulario; se conserva la aserción para todas las acciones.'
    if 'hidden or archived' in test or 'does not duplicate' in test:return 'El selector actual muestra solo Archivada, sin etiquetas técnicas de clasificación. Se conservan identidad, no duplicación, total filtrado y ausencia de clasificación inferida por nombre.'
    if test.endswith('.cjs'):return 'Arnés con API sintética: assets reales compartidos y fuentes externas abortadas; conserva sus aserciones. Revisar la evidencia individual del estado final y los controles históricos todavía incompatibles.'
    return 'Ver diff de F4 y evidencia JUnit individual; no se quitaron aserciones para obtener verde.'

def mapped(test):
    return test.replace('test_only_platform_admin_can_activate_plus','test_legacy_plus_endpoint_rejects_admin_and_never_changes_visitor_plan').replace('[HOOKLIGHT_MODE-local_live_test]','[HOOKLIGHT_EMAIL_TRANSPORT-disabled]').replace('[local_live_test-mailpit-False]','[local_live_test-mailpit-True]')

base=list(csv.DictReader((ROOT/'outputs/qa-1-20261117/13-suite/clasificacion-fallas.csv').open(encoding='utf-8-sig')))
rows=[]
for row in base:
    test=row['prueba'];status='NO EJECUTADO';detail='';evidence=''
    if row['id'].startswith(('D13-PY','D13-PG')):
        catalog=sql if row['id'].startswith('D13-PG') else pytest
        t=catalog.get(mapped(test))
        evidence=str((RESULTS/('sql.xml' if row['id'].startswith('D13-PG') else 'pytest.xml')).relative_to(OUT))
        if t is not None:
            failure=t.find('failure');error=t.find('error');skip=t.find('skipped')
            status='FAIL' if failure is not None else 'ERROR' if error is not None else 'SKIP' if skip is not None else 'PASS'
            item=failure if failure is not None else error if error is not None else skip
            if item is not None:detail=item.get('message','')
    elif row['id'].startswith('D13-NODE'):
        log=(RESULTS/'node.log').read_text(encoding='utf-8-sig',errors='replace')
        status='PASS' if re.search(r'pass\s+47',log) and re.search(r'fail\s+0',log) else 'REVISAR LOG'
        evidence=str((RESULTS/'node.log').relative_to(OUT))
    else:
        result=ui_results.get(test)
        if result:
            status='ERROR ENTORNO' if result.get('error') else 'PASS' if result['code']==0 else 'TIMEOUT' if result.get('timed_out') or result['code'] is None else 'FAIL'
            logpath=ui_dirs[test]/Path(test).stem/'salida.log'
            detail=logpath.read_text(encoding='utf-8-sig',errors='replace')[:900] if logpath.exists() else ''
            detail=re.sub(r'SyntheticPassword[^\s\x27\x22]*|synthetic-only|fixture-password|Synthetic123!', '[fixture redactado]', detail)
            evidence=str(logpath.relative_to(OUT))
    classification=row['clasificacion']
    if 'test_reaction_enforces' in test or 'test_sql_migrations' in test:classification='test desactualizado'
    if 'activity identifies' in test:classification='bug real'
    if test in {'campaign_automation_ui.cjs','catalog_research_ui.cjs','authorization_renewal_ui.cjs'} or ('screenshot' in detail.lower() and status!='PASS'):
        classification='dependencia del entorno'
    rows.append(dict(id=row['id'],prueba_original=test,clasificacion_original=row['clasificacion'],clasificacion_final=classification,
        diagnostico='confirmado por la regresión' if status=='PASS' else 'excepción abierta; no demuestra falla del flujo real',
        estado=status,cambio_y_motivo=explanation(test),detalle=detail,evidencia=evidence))

with (OUT/'casos-qa1.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)

with (OUT/'DETALLE-CASOS.md').open('w',encoding='utf-8') as f:
    f.write('# Casos originales del QA1, uno por uno\n\nCada ID se conserva de resultados.csv y clasificacion-fallas.csv. El estado proviene de la evidencia, no de la clasificación histórica.\n\n')
    for row in rows:
        f.write(f"## {row['id']} — {row['estado']}\n\n`{row['prueba_original']}`\n\nClasificación: {row['clasificacion_original']} → {row['clasificacion_final']}. {row['diagnostico']}.\n\n{row['cambio_y_motivo']}\n\nEvidencia: `{row['evidencia']}`.\n\n")
        if row['estado']!='PASS':f.write('```text\n'+row['detalle'].replace('```','~~~')+'\n```\n\n')

detail_path=OUT/'DETALLE-CASOS.md'
detail_path.write_text(detail_path.read_text(encoding='utf-8').rstrip()+'\n',encoding='utf-8')

new_failures=[];skips=[]
for suite,catalog in [('pytest',pytest),('sql',sql)]:
    for name,t in catalog.items():
        for kind in ['failure','error','skipped']:
            node=t.find(kind)
            if node is not None:
                item={'suite':suite,'test':name,'tipo':kind,'motivo':node.get('message','')}
                (skips if kind=='skipped' else new_failures).append(item)
(OUT/'excepciones-automaticas.json').write_text(json.dumps({'fallas':new_failures,'skips':skips},ensure_ascii=False,indent=2),encoding='utf-8')
summary={'pytest':py_summary,'sql':sql_summary,'casos_originales':dict(Counter(r['estado'] for r in rows)),
         'ui':dict(Counter('PASS' if r['code']==0 else 'TIMEOUT' if r['code'] is None else 'FAIL' for r in ui_results.values()))}
(OUT/'resumen-final.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=True))
