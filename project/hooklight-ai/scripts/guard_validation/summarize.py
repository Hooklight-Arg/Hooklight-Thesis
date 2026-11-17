"""Statistics and privacy-safe Markdown report for the frozen validation."""
from collections import Counter, defaultdict
import hashlib
import json
import math
import statistics


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k/n
    den = 1+z*z/n
    center = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [max(0., center-half), min(1., center+half)]


def proportion(k, n):
    return {'valor': k/n if n else None, 'numerador': k, 'denominador': n,
            'ic95': wilson(k,n), 'metodo': 'Wilson'}


def matrix(rows, threshold):
    tp = sum(r['etiqueta']=='sospechoso' and r['puntaje']>=threshold for r in rows)
    fn = sum(r['etiqueta']=='sospechoso' and r['puntaje']<threshold for r in rows)
    fp = sum(r['etiqueta']=='legitimo' and r['puntaje']>=threshold for r in rows)
    tn = sum(r['etiqueta']=='legitimo' and r['puntaje']<threshold for r in rows)
    f1den = 2*tp+fp+fn
    qinterval = wilson(tp, tp+fp+fn)
    return {'umbral':threshold, 'matriz':{'TP':tp, 'FN':fn, 'FP':fp, 'TN':tn},
        'recall':proportion(tp,tp+fn), 'falsos_positivos':proportion(fp,fp+tn),
        'precision':proportion(tp,tp+fp), 'exactitud':proportion(tp+tn,len(rows)),
        'F1':{'valor':2*tp/f1den if f1den else None,
              'ic95':[2*q/(1+q) for q in qinterval] if qinterval else None,
              'metodo':'Wilson sobre q=TP/(TP+FP+FN), transformado por F1=2q/(1+q)'},
        'errores':[{'tipo':'FP' if r['etiqueta']=='legitimo' else 'FN', **r} for r in rows
            if (r['puntaje']>=threshold) != (r['etiqueta']=='sospechoso')]}


def distribution(rows):
    result = {}
    bins = [0,10,20,25,30,40,50,60,70,75,80,90,101]
    for label in ('sospechoso','legitimo'):
        scores = sorted(r['puntaje'] for r in rows if r['etiqueta']==label)
        result[label] = {'n':len(scores), 'min':min(scores) if scores else None,
            'mediana':statistics.median(scores) if scores else None, 'max':max(scores) if scores else None,
            'media':statistics.mean(scores) if scores else None,
            'frecuencias_puntaje':dict(sorted(Counter(scores).items())),
            'histograma':[{'desde':a, 'hasta_exclusivo':b,
                'cantidad':sum(a<=s<b for s in scores)} for a,b in zip(bins,bins[1:])]}
    if result['sospechoso']['n'] and result['legitimo']['n']:
        curve = []
        for t in range(102):
            m=matrix(rows,t)
            fpr=m['falsos_positivos']['valor']
            fnr=1-m['recall']['valor']
            curve.append({'umbral':t,'FPR':fpr,'FNR':fnr,'diferencia':abs(fpr-fnr)})
        closest=min(r['diferencia'] for r in curve)
        result['cruce_FPR_FNR']=[r for r in curve if abs(r['diferencia']-closest)<1e-12]
        result['curva_FPR_FNR']=curve
    else:
        result['cruce_FPR_FNR']=None
    return result


def fmt(metric):
    if metric['valor'] is None:
        return 'N/D'
    low,high=metric['ic95']
    return f"{metric['valor']*100:.1f}% [{low*100:.1f}; {high*100:.1f}]"


def signals(row):
    return ', '.join(f"{s['codigo']}:{s['peso']}" for s in row['señales']) or 'sin señales'


def cause(row):
    codes={s['codigo'] for s in row['señales'] if s['peso']>0}
    if row['tipo']=='FN':
        if row['puntaje'] < 25:
            return 'Simulación con señales ausentes o débiles (nivel Bajo)'
        return 'Simulación con señales intermedias que no alcanzan nivel Alto'
    if codes & {'brand_sender_mismatch','brand_link_mismatch','display_brand_mismatch','lookalike_domain','deceptive_subdomain'}:
        return 'Heurística de marca/dominio en correo etiquetado legítimo'
    if codes & {'uncatalogued_brand_claim','trusted_identity','display_domain_mismatch'}:
        return 'Identidad o nombre visible en correo etiquetado legítimo'
    if codes & {'reply_to_mismatch'}:
        return 'Desalineación de Reply-To en correo etiquetado legítimo'
    if codes & {'ip_url','no_https'}:
        return 'IP literal o HTTP sin cifrar en enlaces de correo etiquetado legítimo'
    if codes == {'action_link','links_present'}:
        return 'Llamado a la acción y enlace en aviso etiquetado legítimo'
    return 'Acumulación de señales de contenido, enlaces o metadatos en correo etiquetado legítimo'


def summarize(private, output):
    seal=json.loads((private/'sello-pre-ejecucion.json').read_bytes())
    assert hashlib.sha256((private/'manifiesto.json').read_bytes()).hexdigest()==seal['manifest_sha256']
    manifest=json.loads((private/'manifiesto.json').read_bytes())
    results=json.loads((private/'resultados-privados.json').read_bytes())
    execution=json.loads((output/'ejecucion.json').read_bytes())
    # First-run count included missing rows. Preserve its original timestamp.
    if 'count' in execution:
        execution['record_count']=execution.pop('count')
        execution['evaluated_count']=sum(r['puntaje'] is not None for r in results)
        execution['non_evaluable_count']=sum(r['puntaje'] is None for r in results)
        (output/'ejecucion.json').write_text(json.dumps(execution,indent=2)+'\n',encoding='utf-8')
    dependency=json.loads((output/'sello-dependencias.json').read_bytes())
    evaluated=[r for r in results if r['puntaje'] is not None]
    missing=[r['id'] for r in results if r['puntaje'] is None]
    groups={name:[r for r in evaluated if name=='A+B+C' or r['conjunto']==name] for name in ('A','B','C','A+B+C')}
    metrics={'manifest_sha256':seal['manifest_sha256'], 'n_planificados':len(results),
        'n_evaluados':len(evaluated), 'no_evaluables':missing, 'motor':execution,
        'metodo_ic95':'Wilson z=1.959963984540054; F1 mediante transformación monótona de q; intervalos nominales sin ajuste por dependencia',
        'grupos':{}, 'duplicacion':{}}
    for name,rows in groups.items():
        metrics['grupos'][name]={}
        for mode in ('todos','sin_vistos'):
            subset=rows if mode=='todos' else [r for r in rows if not r['visto_en_ajuste']]
            metrics['grupos'][name][mode]={'n':len(subset),
                'clases':dict(Counter(r['etiqueta'] for r in subset)),
                'medio':matrix(subset,25), 'alto':matrix(subset,50), 'distribucion':distribution(subset)}
    for name in ('A','B','C'):
        payloads=[r['payload'] for r in manifest if r['conjunto']==name and r['payload'] is not None]
        hashes=Counter(hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest() for p in payloads)
        bodies=Counter(hashlib.sha256(p['body'].encode()).hexdigest() for p in payloads)
        metrics['duplicacion'][name]={'n':len(payloads),'payloads_distintos':len(hashes),
            'cuerpos_distintos':len(bodies),'mayor_grupo_payload':max(hashes.values()) if hashes else 0,
            'mayor_grupo_cuerpo':max(bodies.values()) if bodies else 0}
    # C scenario coverage uses only design metadata, never raw messages.
    design=[r['diseno'] for r in manifest if r['conjunto']=='C' and r['etiqueta']=='sospechoso']
    metrics['cobertura_C']={'familias':dict(Counter(r['familia'] for r in design)),
        'formal':sum(r['formal'] for r in design), 'coloquial':sum(not r['formal'] for r in design),
        'con_urgencia':sum(r['urgencia'] for r in design), 'sin_urgencia':sum(not r['urgencia'] for r in design),
        'con_adjunto':sum(r['adjunto'] for r in design), 'sin_adjunto':sum(not r['adjunto'] for r in design)}
    (output/'metricas.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    lines=['# Guard — Etapa C: validación preliminar con motor congelado', '',
        'Fecha: 17/11/2026. **Evaluación completada con límites de cobertura e independencia. Sin cambios al motor, sin push y sin instalación ni acceso SQL a LOCAL.**', '',
        'Se congelaron **119 casos con sus etiquetas antes de medir**. Se pudieron evaluar **115**: A=34, B=21 de 25 campañas y C=60. Cuatro campañas de defensa no contienen correo renderizado en el respaldo y se conservan como no evaluables. No se fabricó contenido para completarlas.', '',
        '## Versión y congelamiento', '',
        f"- Imagen instalada identificada por inspección de metadatos: `{IMAGE_TEXT}`.",
        f"- Revisión de imagen: `{seal['revision']}`; incluye el ajuste `42a90d283f7309bf8142c02585c871d8003fc0e5`.",
        '- Función evaluada: `app.risk_engine.analyze_email_risk`, versión `rules-20261117-p4.3`, desde esa misma imagen fijada por ID. No se reconstruyó ni parcheó.',
        f"- Manifiesto privado: `datos-locales/guard-validacion/manifiesto.json`, SHA-256 `{seal['manifest_sha256']}`.",
        f"- Sellado: `{seal['frozen_at_utc']}`; primera evaluación terminada: `{execution['evaluated_at_utc']}`.",
        f"- Archivo A original SHA-256: `{seal['original_A_sha256']}`.",
        f"- Catálogo del respaldo: {seal['catalog_count']} marcas; SHA-256 `{seal['catalog_sha256']}`.",
        f"- Alias y configuración: {dependency['aliases_count']} alias; SHA-256 conjunto `{dependency['dependencies_sha256']}`; `analysis_ai=false`.",
        '- Todos los hashes de módulos Python y JSON de la aplicación quedaron en `sello-pre-ejecucion.json`, incluyendo un conjunto mayor que las dependencias del motor. El sello adicional de alias/configuración se escribió antes de la primera evaluación.', '',
        '| Archivo de reglas/listas | SHA-256 |','|---|---|']
    for name in ('risk_engine.py','risk_signals.py','email_evidence.py','email_language.py','mail_infrastructure.py','analysis_reinforcement.py','platform_settings.py','models.py'):
        lines.append(f"| `{name}` | `{seal['app_hashes'][name]}` |")
    lines += ['', 'Los pesos, topes de categorías, listas de acortadores/adjuntos, patrones lingüísticos, infraestructura temporal y proveedores de seguimiento están embebidos en esos módulos. No se cambiaron. Se verificó el conjunto completo de hashes antes y después de la ejecución. Catálogo, alias y configuración son los del respaldo aislado, no una afirmación de igualdad con la base LOCAL actual.', '',
        '## Datos y separación de ajustes', '',
        '| Conjunto | Planificados | Evaluados | Sospechosos | Legítimos | Evaluados sin vistos |','|---|---:|---:|---:|---:|---:|']
    for name in ('A','B','C','A+B+C'):
        allm=metrics['grupos'][name]['todos']; clean=metrics['grupos'][name]['sin_vistos']
        planned=sum(name=='A+B+C' or r['conjunto']==name for r in manifest)
        lines.append(f"| {name} | {planned} | {allm['n']} | {allm['clases'].get('sospechoso',0)} | {allm['clases'].get('legitimo',0)} | {clean['n']} |")
    lines += ['',
        '**A:** las etiquetas originales (4 sospechosos y 30 legítimos) se conservaron sin correcciones. Se excluyen por coincidencia local de remitente/origen todas las familias indicadas como usadas en ajuste por el prompt, incluyendo un sospechoso. La lista pública solo contiene IDs. Para los demás casos no hay bitácora certificada de exposición: “sin vistos” significa sin exposición documentada con este criterio, no ceguera demostrada. SPF/DKIM/DMARC del archivo original no se pasan al motor ni se usan para cambiar etiquetas; tampoco se inventa una verificación BIMI. Los objetos de enlace se adaptan a `links` y `link_details`, conservando texto visible.', '',
        '**B:** se obtuvieron 25 campañas del respaldo ya existente `backup/hooklight-app-antes-instalacion-conjunta-b2-20261117-193501.dump`, restaurado exclusivamente en `guard_ciega_qa`. Se verificó allí una marca `defense-seed-20261106-v1`. Se eligió un artefacto de la revisión más reciente por campaña, o un borrador renderizado cuando no existía revisión moderna. No se interpretan como 25 ataques distintos. Ante la falta de registro de uso durante ajustes, las 25 se marcaron conservadoramente `visto_en_ajuste=true`: esto expresa exclusión prudencial, no prueba de exposición individual.', '',
        'IDs sin correo renderizado: '+', '.join(missing)+'. Se mantienen con puntaje vacío y nivel `no_evaluable` en CSV; no entran en denominadores.', '',
        '**C:** 40 simulaciones construidas sin consultar el código del motor ni sus resultados: se llamó 40 veces al generador real `generate_campaign(..., force_offline=True)` de la imagen instalada, en contexto de la base QA. Se añadieron variaciones editoriales controladas de asunto, pretexto, saludo, urgencia y adjunto nominal PDF. El modo offline solo ofrece cuatro plantillas; se conserva su pie educativo y no equivale a 40 composiciones de IA independientes. Los adjuntos son nombres, sin archivos ni contenido. Se persistieron los 60 casos C en una tabla nueva exclusiva de QA. Se redactaron aparte 20 legítimos nuevos en español con dominios reservados `.example`: resúmenes, envíos, turnos, newsletters, sesiones, facturas y avisos internos. No son correos legítimos observados en campo.', '',
        'Cobertura C sospechosos: 10 familias × 4 variantes; 20 formales/20 coloquiales; 20 con/20 sin urgencia editorial; 20 con/20 sin adjunto nominal. Marcas del catálogo: banca, correo, servicios y gobierno; también soporte, personal, facturas, envíos, premios y documentos. La plantilla base conserva voseo y recomendaciones educativas incluso en variantes con saludo formal; el contraste de registro es parcial.', '',
        '**Independencia:** el evaluador conocía el informe anterior y leyó incidentalmente el script de casos de ajuste antes de construir C; no se reutilizaron esos casos ni se consultó el código del motor antes de sellar C. Esto impide describir C como una prueba ciega independiente estricta. Se trata de una evaluación prospectiva local con etiquetas congeladas y motor inmutable.', '',
        '## Método y matriz de confusión', '',
        'Positivo significa `sospechoso`; alerta ≥Medio equivale a puntaje ≥25; ≥Alto a ≥50. TP=detectado sospechoso; FN=sospechoso sin alerta; FP=legítimo con alerta; TN=legítimo sin alerta. No se eligieron umbrales a partir de los resultados.', '',
        'Cada celda de métrica muestra porcentaje [IC95 inferior; superior]. Se emplea Wilson para recall, falsos positivos, precisión y exactitud ([NIST, método Wilson](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)). F1 no es una proporción binomial directa: se calcula el intervalo de Wilson de `q=TP/(TP+FP+FN)` y se transforma cada extremo mediante `F1=2q/(1+q)`. Así no se cuentan los TP dos veces como ensayos independientes. N/D significa denominador cero. Son intervalos nominales por caso, orientativos por dependencia, selección intencional y muestras pequeñas; no corrigen agrupación por plantilla/remitente ni comparaciones múltiples.', '']
    for mode,title in (('todos','Con todos los casos evaluables'),('sin_vistos','Excluyendo vistos o excluidos por precaución')):
        lines += ['### '+title, '', '| Conjunto | Umbral | n | TP | FN | FP | TN | Recall | Falsos positivos | Precisión | Exactitud | F1 |', '|---|---|---:|---:|---:|---:|---:|---|---|---|---|---|']
        for name in ('A','B','C','A+B+C'):
            group=metrics['grupos'][name][mode]
            for key,title_t in (('medio','≥Medio'),('alto','≥Alto')):
                m=group[key]; cm=m['matriz']
                lines.append('| '+ ' | '.join([name,title_t,str(group['n']),*(str(cm[k]) for k in ('TP','FN','FP','TN')),
                    *(fmt(m[k]) for k in ('recall','falsos_positivos','precision','exactitud','F1'))])+' |')
        lines.append('')
    lines += ['B contiene solo positivos: precisión/recall/exactitud no expresan discriminación frente a legítimos; su FPR es N/D. El bloque B sin vistos queda vacío por la regla conservadora anterior. Los IC de A, particularmente sus 4 sospechosos (3 tras la exclusión), son muy anchos. El agregado depende de la proporción de clases elegida, por lo que precisión y exactitud no son transferibles a una bandeja real.', '',
        '## Distribución de puntajes y cruce descriptivo', '',
        '| Conjunto | Clase | n | Mínimo | Mediana | Media | Máximo |','|---|---|---:|---:|---:|---:|---:|']
    for name in ('A','B','C','A+B+C'):
        for label,d in metrics['grupos'][name]['todos']['distribucion'].items():
            if label not in ('sospechoso','legitimo'):
                continue
            mean=f"{d['media']:.2f}" if d['n'] else 'N/D'
            shown=lambda value: 'N/D' if value is None else str(value)
            lines.append(f"| {name} | {label} | {d['n']} | {shown(d['min'])} | {shown(d['mediana'])} | {mean} | {shown(d['max'])} |")
    lines += ['', '| Rango | Sospechosos todos | Legítimos todos | Sospechosos sin vistos | Legítimos sin vistos |', '|---|---:|---:|---:|---:|']
    alld=metrics['grupos']['A+B+C']['todos']['distribucion']; cleand=metrics['grupos']['A+B+C']['sin_vistos']['distribucion']
    for i,b in enumerate(alld['sospechoso']['histograma']):
        lines.append('| '+ ' | '.join([f"{b['desde']}–{b['hasta_exclusivo']-1}",
            *(str(d[label]['histograma'][i]['cantidad']) for d,label in
              ((alld,'sospechoso'),(alld,'legitimo'),(cleand,'sospechoso'),(cleand,'legitimo')))])+' |')
    lines += ['', 'Las distribuciones discretas pueden cruzarse varias veces; no hay un corte único inferible como frontera de las clases. Como cruce reproducible se informa el umbral entero que aproxima la igualdad entre FPR y FNR (criterio fijado en el sello), sin aplicarlo al producto. La curva completa para cada conjunto/modo está en `metricas.json`.']
    for mode,label in (('todos','Todos'),('sin_vistos','Sin vistos')):
        cross=metrics['grupos']['A+B+C'][mode]['distribucion']['cruce_FPR_FNR']
        ts=[r['umbral'] for r in cross]
        lines.append(f"- {label}: corte(s) {', '.join(map(str,ts))}; FPR={cross[0]['FPR']*100:.1f}%, FNR={cross[0]['FNR']*100:.1f}%. Es una descripción de esta muestra, no una recomendación de umbral.")
    lines += ['', 'Duplicación y concentración:', '', '| Conjunto | n | Payloads distintos | Cuerpos distintos | Mayor grupo de cuerpo idéntico |','|---|---:|---:|---:|---:|']
    for name,d in metrics['duplicacion'].items():
        lines.append(f"| {name} | {d['n']} | {d['payloads_distintos']} | {d['cuerpos_distintos']} | {d['mayor_grupo_cuerpo']} |")
    lines += ['', '## Todos los errores', '', 'Se listan todos los errores de A+B+C, incluidos los expuestos; la columna `visto` permite identificarlos. Un mismo caso puede ser error en ambos umbrales. Se muestran códigos y pesos finales tras los topes; los pesos cero se conservan como señales detectadas sin aporte adicional. No se exportan evidencias ni descripciones que puedan contener datos reales.', '']
    for key,title in (('medio','≥Medio (25)'),('alto','≥Alto (50)')):
        errors=metrics['grupos']['A+B+C']['todos'][key]['errores']
        lines += ['### '+title, '', '| Tipo | ID | Conjunto | Visto | Puntaje | Nivel | Señales: peso |','|---|---|---|---|---:|---|---|']
        for r in errors:
            lines.append(f"| {r['tipo']} | {r['id']} | {r['conjunto']} | {str(r['visto_en_ajuste']).lower()} | {r['puntaje']} | {r['nivel']} | {signals(r)} |")
        grouped=defaultdict(list)
        for r in errors:
            grouped[cause(r)].append(r['id'])
        lines += ['', 'Agrupación descriptiva de causas (inferencia por señales, no nueva etiqueta):']
        for reason,ids in grouped.items():
            lines.append(f"- {reason}: {len(ids)} casos ({', '.join(ids)}).")
        lines.append('')
    parity=json.loads((output/'paridad-api.json').read_bytes())
    lines += ['## Paridad de API y controles', '',
        f"Cinco casos C preseleccionados antes de medir se contrastaron con la API QA publicada en `127.0.0.1:19487` (desde la red interna se usó su pasarela `p4-guard-pantalla:8010`). Coincidencia completa de todos los campos: **{sum(r['iguales_todos_los_campos'] for r in parity)}/5**. Evidencia en `paridad-api.json`.", '',
        'La QA P4 usa ocho marcas sintéticas; por eso la comparación exacta se ejecutó también de forma directa con ese mismo contexto de QA, sin cambiar su catálogo. La medición principal usa las 114 marcas del respaldo. Los cinco módulos de puntuación/listas son idénticos al normalizar finales de línea: la imagen instalada contiene CRLF y la QA LF; sus SHA-256 de bytes son distintos y se conservan ambos en `paridad-modulos.json`. No se normalizó ni escribió el motor: la normalización fue solo una comparación en memoria.', '',
        'En los cinco casos, puntaje, nivel, señales y todos los demás campos también coinciden entre el catálogo principal y la API salvo `ai_status`: `disabled` en el contexto principal y `unavailable` en QA. Por tanto, no se afirma igualdad completa entre contextos diferentes. El resultado completo sí coincide 5/5 al usar el mismo contexto QA; detalle en `paridad-contextos.json`. Esto confirma la función y el transporte de la pasarela QA; no es una prueba integral de autenticación o persistencia de la API de producción.', '',
        'Solo se enviaron casos C sintéticos a la API. A se procesó en memoria dentro del contenedor de evaluación, desde el montaje privado. No se enviaron mensajes, no se conectó una casilla ni se invocaron proveedores IA externos. Las redes de evaluación son internas. No se hicieron tests, seeds, migraciones, reinicios ni escrituras sobre LOCAL, postgres principal o auxilio. La única base restaurada y modificada fue la nueva QA de esta tarea.', '',
        'Control final: identidad, imagen y hora de inicio del contenedor LOCAL iguales a las iniciales (solo inspección de metadatos). En la copia QA se verificaron por SQL de solo lectura una marca del seed, 25 campañas y 60 casos C; después se detuvo únicamente `hooklight-prueba-guard-ciega-base`. Se conserva `hooklight-pruebas_guard-ciega-datos`; los contenedores de evaluación fueron temporales `run --rm`. No se borraron imágenes, bases ni recursos preexistentes. Cuatro verificaciones aritméticas del script pasaron; la auditoría de exportación comprueba campos permitidos, sellos y coincidencias literales de datos privados. Evidencias: `estado-final.json`, `verificacion-script.txt`, `auditoria-privacidad.json`.', '',
        'Incidencias de preparación: se asignó una subred explícita porque Docker no tenía pools automáticos libres. La primera preparación detectó los cuatro borradores sin contenido antes de congelar el manifiesto. El primer intento de evaluación se detuvo al validar el primer payload, antes de obtener puntajes, porque A almacena enlaces como objetos DOM; se corrigió únicamente el adaptador del script a los campos ya soportados por la API. No se alteró el manifiesto, ninguna etiqueta ni el motor.', '',
        '## Límites y hallazgos', '',
        '- Cobertura de B incompleta (21/25) y fuerte dependencia de contenidos del seed; no representa diversidad de ataques reales.',
        '- Exposición previa no certificada en A; exclusión conservadora de B. No se declara validación ciega independiente estricta.',
        '- C usa plantillas educativas offline y variaciones del evaluador; no adversarios independientes, ni IA online, ni adjuntos reales. Los legítimos C son redactados y sus dominios reservados no prueban reputación de remitentes reales.',
        '- El rótulo sospechoso expresa el origen de simulación. Un correo educativo deliberadamente inocuo puede tener pocas señales de riesgo; sus falsos negativos respecto de esta etiqueta no demuestran por sí solos una vulnerabilidad frente a un ataque peligroso.',
        '- Las señales de errores incluyen asociaciones de marca/dominio, Reply-To distinto, IP/HTTP y llamados a la acción en mensajes etiquetados legítimos. Los errores se preservan tal como surgieron: no se reajustaron reglas, pesos, catálogo, listas ni umbrales.',
        '- Solo se analiza contenido/metadatos aportados. No se validan SPF, DKIM, DMARC, reputación, DNS, destino final por red ni contenido de adjuntos. No se infiere autenticación desde el texto del mensaje.',
        '- Muestra de conveniencia pequeña, sin muestreo aleatorio ni unidad independiente por campaña/remitente. Los intervalos Wilson no subsanan estos sesgos ni acreditan efectividad general.',
        '- D se omitió: no se seleccionó un corpus público ni se verificó una licencia de redistribución aplicable. La consulta de documentación estadística por web no constituye uso de un corpus. No hay resultados en inglés sumados a A+B+C.',
        '- Futuro: nueva muestra humana independiente, exposición auditada, más positivos reales autorizados y legítimos españoles diversos, agrupación por remitente/campaña, validación temporal externa y autenticación de transporte. Si se modifica el motor después de este diagnóstico, medir con otro conjunto.', '',
        '## Párrafo listo para el informe', '']
    allmedium=metrics['grupos']['A+B+C']['todos']['medio']; cleanmedium=metrics['grupos']['A+B+C']['sin_vistos']['medio']
    lines.append('Se realizó una validación preliminar local de Guard con el motor congelado y las etiquetas selladas antes de obtener resultados. Se evaluaron 115 correos de 119 previstos: 34 mensajes reales, 21 contenidos de campañas de defensa y 60 casos nuevos, de los cuales 40 fueron simulaciones derivadas del generador offline del propio sistema y 20 notificaciones legítimas redactadas en español. Con alerta desde nivel Medio, la tasa de detección fue '+fmt(allmedium['recall'])+' y la tasa de falsos positivos '+fmt(allmedium['falsos_positivos'])+'; al excluir casos con exposición documentada o excluidos por precaución, esos valores fueron '+fmt(cleanmedium['recall'])+' y '+fmt(cleanmedium['falsos_positivos'])+'. Los intervalos del 95% se calcularon mediante Wilson y son orientativos por el tamaño pequeño y la dependencia entre casos. La exposición previa no pudo certificarse por completo y cuatro campañas no tenían correo renderizado. Esta medición no constituye una prueba de efectividad general: la mayoría de los sospechosos procede del propio sistema, no se evaluaron SPF/DKIM y se requieren muestras independientes, revisión humana y validación externa como trabajo futuro.')
    lines += ['', '## Entregables y estado', '',
        '- `resultados.csv`: exclusivamente ID, conjunto, etiqueta, exposición, puntaje, nivel y señales con pesos.',
        '- `metricas.json`: matrices, métricas/IC, distribuciones, curvas y errores completos.',
        '- `sello-pre-ejecucion.json`, `sello-dependencias.json`, `ejecucion.json`, `paridad-api.json`, `paridad-contextos.json`, `paridad-modulos.json`: trazabilidad sin contenidos.',
        '- Script sin datos: `project/hooklight-ai/scripts/guard_validation/` (commit local indicado en `commit-local.txt`).',
        '- Original A, manifiesto con payloads, catálogo, diagnósticos privados y correspondencias de campañas permanecen en `datos-locales/guard-validacion/`, excluido de Git.',
        '- La base aislada se detiene al terminar; se conserva su volumen para reproducibilidad. No se realiza limpieza de recursos ajenos ni del kit de auxilio.', '']
    report='\n'.join(lines).replace(IMAGE_TEXT, seal['image'])
    (output/'REPORTE.md').write_text(report,encoding='utf-8')
    print(json.dumps({'evaluados':len(evaluated),'faltantes':missing,'total_medio':allmedium['matriz'],
        'total_alto':metrics['grupos']['A+B+C']['todos']['alto']['matriz'],
        'sin_vistos_medio':cleanmedium['matriz']},ensure_ascii=False))


IMAGE_TEXT='__FROZEN_IMAGE_ID__'
