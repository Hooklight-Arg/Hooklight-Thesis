"""Build the provisioned dashboard from shared, reviewable SQL (no DB writes)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
DASHBOARD = HERE / 'dashboards/Hooklight-Dashboard.json'
DEMO_IDENTITIES = json.loads((ROOT / 'project/hooklight-ai/api/app/demo_campaigns.json').read_text(encoding='utf-8'))
CAMPAIGN_ALIAS = 'CASE c.id ' + ' '.join(
    f"WHEN 'defensa-{row['key']}' THEN '{row['alias']}'" for row in DEMO_IDENTITIES
) + ' ELSE c.id END'
COHORT = (HERE / 'queries/cohort.sql').read_text(encoding='utf-8').strip().replace(
    'OR c.id=${campaign:sqlstring})', f'OR c.id=${{campaign:sqlstring}} OR ({CAMPAIGN_ALIAS})=${{campaign:sqlstring}})'
)
CAMPAIGN_TITLE = "concat_ws(' · ', c.organization_name, c.name)"
RISK = (ROOT / 'project/hooklight-ai/api/app/report_queries/campaign_risk.sql').read_text(encoding='utf-8').strip()
DS = {'type': 'postgres', 'uid': 'hooklight-postgres'}
TYPE = "CASE recipient_type WHEN 'individual' THEN 'Individuales' WHEN 'shared_mailbox' THEN 'Casillas compartidas' ELSE 'Tipo sin informar' END"
STATE = "CASE c.status WHEN 'draft' THEN 'Borrador' WHEN 'approved' THEN 'Aprobada' WHEN 'scheduled' THEN 'Programada' WHEN 'running' THEN 'En curso' WHEN 'completed' THEN 'Terminada' WHEN 'cancelled' THEN 'Cancelada' ELSE c.status END"
SCOPE = ('Resultados del rango, limitados al período de resultados de cada campaña. '
         'Población acreditada por entrega: sent_at o evento sent. Apertura = open O click; '
         'clic se cuenta por separado y es un subconjunto de apertura. '
         'Individuales y casillas compartidas se muestran separados. '
         'En Todas, una dirección cuenta una vez por campaña; no representa personas distintas. '
         'Departamento filtra la población antes del cálculo. País y navegador solo afectan Diagnóstico.')


def query(sql):
    return {'refId': 'A', 'format': 'table', 'rawQuery': True, 'editorMode': 'code', 'rawSql': sql}


def panel(identity, title, sql, x, y, w=12, h=8, kind='table', description='', unit='short'):
    defaults = {'noValue': 'N/D', 'unit': unit, 'decimals': 0 if unit=='short' else 2,
                'custom': {'align': 'auto', 'cellOptions': {'type': 'auto'}},
                'mappings': [], 'thresholds': {'mode': 'absolute', 'steps': [{'color': 'blue', 'value': None}]}}
    overrides = []
    for name in ['Tasa de clic (%)', 'Tasa de apertura (%)', 'Clic en la primera hora (%)']:
        overrides.append({'matcher': {'id': 'byName', 'options': name}, 'properties': [
            {'id': 'unit', 'value': 'percent'}, {'id': 'decimals', 'value': 2}, {'id': 'min', 'value': 0}, {'id': 'max', 'value': 100}]})
    overrides.append({'matcher': {'id': 'byName', 'options': 'Mediana apertura a clic (s)'},
                      'properties': [{'id': 'unit', 'value': 's'}]})
    for name in ['Fecha', 'Inicio autorizado', 'Fin de resultados', 'Fecha de envío']:
        overrides.append({'matcher': {'id': 'byName', 'options': name}, 'properties': [{'id': 'unit', 'value': 'dateTimeAsLocal'}]})
    options = {'showHeader': True, 'cellHeight': 'sm', 'enablePagination': True}
    if kind == 'stat':
        defaults['decimals'] = 0 if unit == 'short' else 2
        options = {'reduceOptions': {'values': False, 'calcs': ['lastNotNull'], 'fields': ''},
                   'orientation': 'auto', 'textMode': 'value_and_name', 'colorMode': 'none', 'graphMode': 'none'}
    if kind == 'barchart':
        options = {'xField':'Etapa','orientation':'horizontal','stacking':'none','showValue':'always',
                   'legend':{'showLegend':True,'placement':'bottom'},'tooltip':{'mode':'multi'}}
        defaults['custom'] = {'fillOpacity':75,'lineWidth':1}
        defaults['decimals'] = 0
    if kind == 'timeseries':
        options = {'legend':{'showLegend':True,'placement':'bottom'},'tooltip':{'mode':'multi'}}
        defaults['custom'] = {'drawStyle':'line','lineWidth':2,'showPoints':'always',
                              'spanNulls':False,'axisLabel':'Destinatarios por campaña y día de envío'}
    return {'id': identity, 'type': kind, 'title': title, 'description': description or SCOPE,
            'datasource': DS, 'gridPos': {'x': x, 'y': y, 'w': w, 'h': h},
            'targets': [query(sql)], 'fieldConfig': {'defaults': defaults, 'overrides': overrides}, 'options': options}


def row(identity, title, y):
    return {'id': identity, 'type': 'row', 'title': title, 'collapsed': False, 'panels': [],
            'gridPos': {'x': 0, 'y': y, 'w': 24, 'h': 1}}


def totals(field, rate=False):
    expr = f'SUM({field})'
    if rate:
        expr = f'CASE WHEN SUM(n)>0 THEN LEAST(100.0,GREATEST(0.0,ROUND(SUM({field})*100.0/SUM(n),2))) END'
    else:
        expr = f'COALESCE({expr},0)'
    parts = []
    for t, label in [('individual', 'Individuales'), ('shared_mailbox', 'Casillas compartidas')]:
        parts.append(f'(SELECT {expr} FROM counts WHERE recipient_type=\'{t}\') AS "{label}"')
    return COHORT + '\nSELECT ' + ',\n'.join(parts)


def variable(name, label, sql):
    return {'name': name, 'label': label, 'type': 'query', 'datasource': DS, 'query': sql,
            # Grafana custom All values bypass :sqlstring escaping. Supply the
            # SQL literal here; selected real values are escaped by :sqlstring.
            'definition': sql, 'refresh': 1, 'includeAll': True, 'allValue': "'__all'", 'multi': False,
            'current': {'selected': True, 'text': 'Todos', 'value': '$__all'}, 'options': [],
            'hide': 0, 'skipUrlSync': False, 'sort': 0}


def grouped(dimension, label, source='flags', extra='', privacy=False):
    # Identity includes campaign: totals never collapse repeated participation across campaigns.
    key = "CASE WHEN nullif(recipient_key,'') IS NOT NULL THEN ROW(campaign_id,recipient_key) END"
    if privacy:
        protected = "people<5 OR (hidden_groups=1 AND visible_rank=1)"
        return COHORT + f''', demographic_groups AS (
 SELECT {dimension} AS label,recipient_type,
 count(DISTINCT {key}) AS n,
 count(DISTINCT {key}) FILTER(WHERE opened) AS opened,
 count(DISTINCT {key}) FILTER(WHERE clicked) AS clicked,
 count(DISTINCT nullif(recipient_key,'')) AS people
 FROM {source} GROUP BY {dimension},recipient_type
), demographic_ranked AS (
 SELECT *,count(*) FILTER(WHERE people<5) OVER() AS hidden_groups,
 row_number() OVER(ORDER BY CASE WHEN people>=5 THEN 0 ELSE 1 END,people,label) AS visible_rank
 FROM demographic_groups
)
SELECT label AS "{label}",{TYPE} AS "Población",
 CASE WHEN {protected} THEN NULL ELSE n END AS "Con envío",
 CASE WHEN {protected} THEN NULL ELSE opened END AS "Con apertura",
 CASE WHEN {protected} THEN NULL ELSE clicked END AS "Con clic",
 CASE WHEN {protected} THEN NULL ELSE round(clicked*100.0/nullif(n,0),2) END AS "Tasa de clic (%)",
 CASE WHEN people<5 THEN 'Sin datos · menos de 5 personas'
 WHEN hidden_groups=1 AND visible_rank=1 THEN 'Sin datos · para proteger otro grupo'
 ELSE 'Disponible' END AS "Muestra"
FROM demographic_ranked ORDER BY 1,2'''
    return COHORT + f'''
SELECT {dimension} AS "{label}", {TYPE} AS "Población",
 count(DISTINCT {key}) AS "Con envío",
 count(DISTINCT {key}) FILTER(WHERE opened) AS "Con apertura",
 count(DISTINCT {key}) FILTER(WHERE clicked) AS "Con clic",
 CASE WHEN count(DISTINCT {key})>0 THEN LEAST(100.0,round(
   count(DISTINCT {key}) FILTER(WHERE clicked)*100.0/nullif(count(DISTINCT {key}),0),2)) END AS "Tasa de clic (%)"
 {extra}
FROM {source} GROUP BY {dimension},recipient_type ORDER BY 1,2'''


def build():
    old = json.loads(DASHBOARD.read_text(encoding='utf-8'))
    panels = [row(100, 'Resultados del período seleccionado', 0)]
    for i, title, field, x in [(1, 'Envíos registrados', 'envios', 0),
                              (6, 'Destinatarios con envío · por campaña', 'n', 6),
                              (2, 'Destinatarios con apertura', 'aperturas', 12),
                              (3, 'Destinatarios con clic', 'clics', 18)]:
        panels.append(panel(i, title, totals(field), x, 1, 6, 5, 'stat'))
    panels += [panel(12, 'Tasa de apertura (%)', totals('aperturas', True), 0, 6, 12, 5, 'stat', unit='percent'),
               panel(13, 'Tasa de clic (%)', totals('clics', True), 12, 6, 12, 5, 'stat', unit='percent')]

    history = COHORT + f'''
SELECT c.organization_name AS "Organización",{CAMPAIGN_TITLE} AS "Campaña",{STATE} AS "Estado",
 CASE WHEN c.status='completed' THEN 'Final' WHEN c.status='running' THEN 'Provisional' ELSE 'Sin cierre final' END AS "Resultado",
 {TYPE} AS "Población",COALESCE(r.envios,0) AS "Envíos",COALESCE(r.n,0) AS "Con envío",
 COALESCE(r.aperturas,0) AS "Con apertura",COALESCE(r.clics,0) AS "Con clic",
 r.tasa_apertura AS "Tasa de apertura (%)",r.tasa_clic AS "Tasa de clic (%)",
 COALESCE(c.results_closed_at,c.completed_at,c.start_date,c.created_at AT TIME ZONE 'UTC') AS "Fecha",
 CASE WHEN c.start_date IS NULL THEN 'Período sin definir'
 WHEN COALESCE(r.n,0)=0 THEN 'Sin envíos en rango'
 WHEN r.inconsistencia THEN 'Revisar inconsistencia'
 ELSE 'Disponible' END AS "Calidad"
FROM cs c CROSS JOIN (VALUES ('individual'),('shared_mailbox')) populations(recipient_type)
LEFT JOIN rates r ON (c.organization_id,c.id,populations.recipient_type)=(r.organization_id,r.campaign_id,r.recipient_type)
ORDER BY "Fecha" DESC NULLS LAST,c.name,"Población"'''
    # Qualify TYPE to avoid ambiguity with the joined rates table.
    history = history.replace(TYPE, TYPE.replace('recipient_type', 'populations.recipient_type'))
    panels.append(panel(21, 'Historial de campañas · resultados del rango', history, 0, 11, 24, 12,
                        description=SCOPE + ' Inventario completo según campaña, organización, estado y modo; campañas sin envío permanecen visibles. Dos poblaciones por campaña.'))
    ranking = COHORT + f'''
SELECT {CAMPAIGN_TITLE} AS "Campaña",{STATE} AS "Estado",{TYPE} AS "Población",r.n AS "Con envío",
 r.aperturas AS "Con apertura",r.clics AS "Con clic",r.tasa_clic AS "Tasa de clic (%)",
 CASE WHEN r.inconsistencia THEN 'Revisar inconsistencia' ELSE 'Disponible' END AS "Calidad"
FROM rates r JOIN cs c ON (c.organization_id,c.id)=(r.organization_id,r.campaign_id)
WHERE r.n>0 ORDER BY r.tasa_clic DESC,r.clics DESC,c.name LIMIT 10'''
    panels.append(panel(19, 'Campañas con mayor tasa de clic · período', ranking, 0, 23, 12, 10))
    funnel = COHORT + f'''
SELECT {TYPE} AS "Población", SUM(n) AS "Con envío",SUM(aperturas) AS "Con apertura",SUM(clics) AS "Con clic",
 CASE WHEN SUM(n)>0 THEN round(SUM(aperturas)*100.0/SUM(n),2) END AS "Tasa de apertura (%)",
 CASE WHEN SUM(n)>0 THEN round(SUM(clics)*100.0/SUM(n),2) END AS "Tasa de clic (%)",
 CASE WHEN bool_or(inconsistencia) THEN 'Revisar inconsistencia' ELSE 'Disponible' END AS "Calidad"
FROM rates GROUP BY recipient_type ORDER BY 1'''
    funnel = COHORT + '''
SELECT stages.name AS "Etapa",
 COALESCE(SUM(CASE stages.position WHEN 1 THEN n WHEN 2 THEN aperturas ELSE clics END)
 FILTER(WHERE recipient_type='individual'),0) AS "Individuales",
 COALESCE(SUM(CASE stages.position WHEN 1 THEN n WHEN 2 THEN aperturas ELSE clics END)
 FILTER(WHERE recipient_type='shared_mailbox'),0) AS "Casillas compartidas"
FROM counts CROSS JOIN (VALUES (1,'Con envío'),(2,'Con apertura'),(3,'Con clic')) stages(position,name)
GROUP BY stages.position,stages.name ORDER BY stages.position'''
    panels.append(panel(32, 'Embudo · envío → apertura → clic', funnel, 12, 23, 12, 10,kind='barchart'))

    # Prior period uses the identical population/window calculation, not independent event totals.
    prev = COHORT.replace('WITH bounds AS (', 'WITH selected_bounds AS (', 1)
    prev = prev.replace('), cs AS (', '''), bounds AS (
 SELECT from_ts-(to_ts-from_ts) AS from_ts,from_ts-interval '1 microsecond' AS to_ts FROM selected_bounds
), cs AS (''', 1)
    previous = prev + '\nSELECT * FROM counts'
    delta = COHORT + f''', prior AS ({previous}),
 current_totals AS (SELECT recipient_type,SUM(n) AS n,SUM(clics) AS clics FROM counts GROUP BY 1),
 prior_totals AS (SELECT recipient_type,SUM(n) AS n,SUM(clics) AS clics FROM prior GROUP BY 1)
SELECT {TYPE.replace('recipient_type','populations.recipient_type')} AS "Población",
 c.n AS "Con envío actual",p.n AS "Con envío anterior",
 CASE WHEN c.n>0 AND p.n>0 THEN round(c.clics*100.0/c.n-p.clics*100.0/p.n,2) END AS "Cambio (pp)"
FROM (VALUES ('individual'),('shared_mailbox')) populations(recipient_type)
LEFT JOIN current_totals c USING(recipient_type) LEFT JOIN prior_totals p USING(recipient_type)'''
    panels.append(panel(16, 'Cambio de la tasa de clic · puntos porcentuales', delta, 0, 33, 12, 8,
                        description=SCOPE + ' Ventana anterior de igual duración; N/D si falta una de las poblaciones. Cambio negativo = menor tasa, no prueba causal de mejora.'))
    evolution = COHORT + ''' , daily AS (
 SELECT date_trunc('day',cohort_sent_at AT TIME ZONE 'America/Argentina/Buenos_Aires') AT TIME ZONE 'America/Argentina/Buenos_Aires' AS day,
 recipient_type,
 count(DISTINCT ROW(campaign_id,recipient_key)) AS n,
 count(DISTINCT ROW(campaign_id,recipient_key)) FILTER(WHERE opened) AS aperturas,
 count(DISTINCT ROW(campaign_id,recipient_key)) FILTER(WHERE clicked) AS clics
 FROM flags WHERE nullif(recipient_key,'') IS NOT NULL GROUP BY 1,recipient_type
 ) SELECT day AS time,
 CASE recipient_type WHEN 'individual' THEN 'Individuales' ELSE 'Casillas compartidas' END||' · '||stages.name AS metric,
 stages.value::double precision AS value
 FROM daily CROSS JOIN LATERAL (VALUES ('Con envío',n),('Con apertura',aperturas),('Con clic',clics)) stages(name,value)
 ORDER BY 1,2'''
    panels.append(panel(33, 'Evolución por fecha de envío · cohortes', evolution, 12, 33, 12, 8,kind='timeseries',
                        description=SCOPE + ' Cada fila agrupa por día local de envío. Un destinatario puede aparecer en más de un día; no sumar destinatarios entre días.'))
    comparison = ranking.rsplit('ORDER BY', 1)[0] + 'ORDER BY c.name,recipient_type'
    panels.append(panel(34, 'Comparación entre campañas · final / provisional', comparison, 0, 41, 24, 10))
    panels.append(panel(11, 'Resultados por departamento · con denominador', grouped('department', 'Departamento', privacy=True), 0, 51, 12, 10))
    age = grouped('age_band', 'Rango de edad', source="(SELECT * FROM flags WHERE recipient_type='individual') individuals",
                  privacy=True)
    panels.append(panel(22, 'Resultados por rango de edad · individuales', age, 12, 51, 12, 10,
                        description=SCOPE + ' Excluye casillas compartidas. Se ocultan conteos y tasas de grupos con menos de cinco personas y otro grupo cuando evita reconstruirlos por resta.'))

    panels.append(row(101, 'Toda la campaña · índice del informe y tiempo de reacción', 61))
    risk = COHORT + f''', risk_by_campaign AS ({RISK})
SELECT {CAMPAIGN_TITLE} AS "Campaña",{STATE} AS "Estado",r.hooklight_risk_score AS "Índice (0–100)",
 CASE WHEN r.hooklight_risk_score IS NULL THEN 'N/D' WHEN r.hooklight_risk_score<=25 THEN 'Bajo'
 WHEN r.hooklight_risk_score<=50 THEN 'Medio' WHEN r.hooklight_risk_score<=75 THEN 'Alto' ELSE 'Crítico' END AS "Nivel"
FROM cs c LEFT JOIN risk_by_campaign r ON (r.organization_id,r.campaign_id)=(c.organization_id,c.id)
ORDER BY c.name'''
    lifetime = ('Toda la campaña, solo destinatarios individuales. Filtran campaña, organización, estado y modo. '
                'Tiempo, departamento, transporte, país y navegador NO recortan estos agregados. '
                'No se promedian índices ni medianas entre campañas.')
    panels.append(panel(20, 'Índice de riesgo del informe · por campaña', risk, 0, 62, 12, 10,
                        description=lifetime + ' Fórmula única: 25×aperturas/envíos + 55×clics/envíos + dificultad (5/10/15), máximo 100.'))
    reaction = COHORT + f'''
SELECT {CAMPAIGN_TITLE} AS "Campaña",r.individual_clickers AS "Clickers individuales",
 r.median_open_to_click_seconds AS "Mediana apertura a clic (s)",r.first_hour_click_percent AS "Clic en la primera hora (%)",
 CASE r.median_status WHEN 'available' THEN 'Disponible' WHEN 'insufficient_sample' THEN 'Muestra insuficiente (<5)' ELSE 'Timestamps insuficientes' END AS "Calidad mediana",
 CASE r.first_hour_status WHEN 'available' THEN 'Disponible' WHEN 'insufficient_sample' THEN 'Muestra insuficiente (<5)' ELSE 'Timestamps insuficientes' END AS "Calidad primera hora"
FROM cs c JOIN campaign_reaction_metrics r ON (c.organization_id,c.id)=(r.organization_id,r.campaign_id) ORDER BY c.name'''
    panels.append(panel(31, 'Tiempo de reacción · toda la campaña', reaction, 12, 62, 12, 10,
                        description=lifetime + ' Mínimo cinco clickers. Clic sin open previo: apertura inferida en el instante del clic, intervalo 0 s. Primera hora incluye el minuto 60.'))

    panels.append(row(102, 'Diagnóstico técnico · país y navegador solo afectan esta sección', 72))
    diag = COHORT + ''', diagnostic AS (
 SELECT e.*,ef.country_norm,ef.browser_family,ef.out_of_campaign_window,
   COALESCE(p.recipient_type,'unknown') AS recipient_type
 FROM campaign_event_attribution e JOIN cs c ON c.id=e.campaign_id AND c.organization_id IS NOT DISTINCT FROM e.organization_id
 CROSS JOIN bounds b JOIN event_facts ef ON ef.id=e.event_id
 LEFT JOIN participants p ON (p.organization_id,p.id)=(e.organization_id,e.user_id)
 LEFT JOIN campaign_deliveries d ON (d.organization_id,d.campaign_id,d.id)=(e.organization_id,e.campaign_id,e.delivery_id)
 WHERE e.event_at BETWEEN b.from_ts AND b.to_ts
 AND (${country:sqlstring}='__all' OR ef.country_norm=${country:sqlstring})
 AND (${browser:sqlstring}='__all' OR ef.browser_family=${browser:sqlstring})
 AND (${department:sqlstring}='__all' OR COALESCE(NULLIF(trim(d.site_snapshot->>'department'),''),'Sin informar')=${department:sqlstring})
 AND (${site:sqlstring}='__all' OR d.site_snapshot->>'id'=${site:sqlstring})
 AND (${site_country:sqlstring}='__all' OR COALESCE(NULLIF(trim(d.site_snapshot->>'country'),''),'Sin informar')=${site_country:sqlstring})
 AND (${site_province:sqlstring}='__all' OR COALESCE(NULLIF(trim(d.site_snapshot->>'province'),''),'Sin informar')=${site_province:sqlstring})
 AND (${locality:sqlstring}='__all' OR COALESCE(NULLIF(trim(d.site_snapshot->>'locality'),''),'Sin informar')=${locality:sqlstring})
 AND (${transport:sqlstring}='__all' OR d.transport=${transport:sqlstring})
)'''
    for i, title, dimension, x in [(8, 'País registrado · interacciones', 'country_norm', 0),
                                    (9, 'Navegadores registrados · interacciones', 'browser_family', 12)]:
        sql = diag + f''' SELECT {dimension} AS "Registro",{TYPE} AS "Población",
 count(*) FILTER(WHERE event_type='open') AS "Eventos open",
 count(*) FILTER(WHERE event_type='click') AS "Eventos clic"
 FROM diagnostic WHERE event_type IN ('open','click') GROUP BY 1,recipient_type ORDER BY 1,2'''
        panels.append(panel(i, title, sql, x, 73, 12, 8,
                            description='Eventos técnicos, pueden repetirse. No representan vulnerabilidad del país o navegador; Sin informar no equivale a exposición cero. ' + SCOPE))
    activity = diag + f''' SELECT date_trunc('day',event_at AT TIME ZONE 'America/Argentina/Buenos_Aires') AS "Día local",
 {TYPE} AS "Población",event_type AS "Evento",count(*) AS "Eventos registrados"
 FROM diagnostic WHERE event_type IN ('sent','open','click') GROUP BY 1,recipient_type,event_type ORDER BY 1,2,3'''
    panels.append(panel(7, 'Actividad diaria registrada · eventos técnicos', activity, 0, 81, 12, 9,
                        description='Eventos repetidos, no personas ni evolución del riesgo. Sent puede tener navegador técnico y país sin informar.'))
    quality = diag + ''' SELECT 'Eventos sin entrega vinculada' AS "Indicador",count(*) AS "Cantidad"
 FROM diagnostic WHERE delivery_id IS NULL
 UNION ALL SELECT 'Interacciones fuera de cohorte enviada',count(*) FROM diagnostic e
 WHERE e.event_type IN ('open','click') AND NOT EXISTS (SELECT 1 FROM cohort d WHERE
 (d.organization_id,d.campaign_id,d.delivery_id)=(e.organization_id,e.campaign_id,e.delivery_id))
 UNION ALL SELECT 'Interacciones sin país informado',count(*) FROM diagnostic WHERE event_type IN ('open','click') AND country_norm='N/A'
 UNION ALL SELECT 'Entregas enviadas sin identidad deduplicable',COALESCE(sum(sin_identidad),0) FROM counts
 UNION ALL SELECT 'Grupos con inconsistencia de población',count(*) FROM rates WHERE inconsistencia
 UNION ALL SELECT 'Eventos fuera de ventana amplia de campaña',count(*) FROM diagnostic WHERE out_of_campaign_window'''
    panels.append(panel(18, 'Calidad y cobertura de los datos', quality, 12, 81, 12, 9,
                        description='Interacciones fuera de cohorte pueden deberse al recorte temporal; no se incluyen en tasas. Sin vínculo o sin identidad requiere revisión. Indicadores de población ignoran país/navegador; indicadores de eventos los respetan.'))
    panels.append(row(103, 'Contexto administrativo · inventario seleccionado', 90))
    active = COHORT + ' SELECT count(*) AS "Campañas en curso" FROM cs WHERE status=\'running\''
    panels.append(panel(5, 'Campañas en curso · estado actual', active, 0, 91, 8, 5, 'stat',
                        description='Estado running actual del inventario filtrado por campaña, organización, estado y modo. No representa actividad dentro del rango temporal.'))
    context = COHORT + f''' SELECT c.organization_name AS "Organización",{CAMPAIGN_TITLE} AS "Campaña",
 CASE c.execution_mode WHEN 'local_safe' THEN 'LOCAL seguro' WHEN 'local_live_test' THEN 'Prueba autorizada' ELSE c.execution_mode END AS "Modo",
 COALESCE(string_agg(DISTINCT d.transport,', '),'Sin envíos planificados') AS "Transporte"
 FROM cs c LEFT JOIN ds d ON (c.organization_id,c.id)=(d.organization_id,d.campaign_id) GROUP BY c.organization_name,c.name,c.execution_mode ORDER BY 1,2'''
    panels.append(panel(35, 'Contexto de ejecución · modo y transporte', context, 8, 91, 16, 6,
                        description='Mailpit es captura LOCAL. Un envío registrado o aceptado por proveedor no acredita entrega en la bandeja del destinatario.'))
    consent = '''SELECT
 count(DISTINCT p.id) FILTER(WHERE p.recipient_type='individual') AS "Individuales",
 count(DISTINCT p.id) FILTER(WHERE p.recipient_type='shared_mailbox') AS "Casillas compartidas"
 FROM participants p WHERE p.consent=true
 AND (${organization:sqlstring}='__all' OR p.organization_id::text=${organization:sqlstring})'''
    panels.append(panel(36, 'Destinatarios con consentimiento · inventario', consent, 0, 97, 12, 5,'stat',
                        description='Inventario actual con consentimiento, filtrado únicamente por organización. No es población enviada ni denominador de tasas; no lo recortan campaña, tiempo, estado, modo, transporte o departamento.'))
    old['panels'] = panels
    next(p for p in panels if p['id']==33)['targets'][0]['format']='time_series'
    old['time'] = {'from': 'now-90d', 'to': 'now'}
    old['timezone'] = 'America/Argentina/Buenos_Aires'
    old['version'] = max(6,int(old.get('version',1)))
    old['links'] = [{'title': 'Ver período completo', 'type': 'link', 'url': '/d/dashboard/hooklight-dashboard?from=${full_from:raw}&to=now',
                     'includeVars': True, 'keepTime': False, 'targetBlank': False}]
    old['templating'] = {'list': [
        variable('organization', 'Organización', 'SELECT name AS __text,id::text AS __value FROM organizations ORDER BY name,id'),
        variable('state', 'Estado', "SELECT * FROM (VALUES ('Borrador','draft'),('Aprobada','approved'),('Programada','scheduled'),('En curso','running'),('Terminada','completed'),('Cancelada','cancelled')) s(__text,__value)"),
        variable('mode', 'Modo', "SELECT DISTINCT CASE execution_mode WHEN 'local_safe' THEN 'LOCAL seguro' WHEN 'local_live_test' THEN 'Prueba autorizada' ELSE execution_mode END AS __text,execution_mode AS __value FROM campaigns ORDER BY 1"),
        variable('transport', 'Transporte de la población', "SELECT DISTINCT CASE transport WHEN 'mailpit' THEN 'Mailpit · captura LOCAL' WHEN 'mailgun' THEN 'Mailgun' ELSE transport END AS __text,transport AS __value FROM campaign_deliveries ORDER BY 1"),
        variable('campaign', 'Campaña', f"""SELECT concat_ws(' · ', o.name, c.name) AS __text, {CAMPAIGN_ALIAS} AS __value
            FROM campaigns c LEFT JOIN organizations o ON o.id=c.organization_id
            WHERE (${{organization:sqlstring}}='__all' OR c.organization_id::text=${{organization:sqlstring}})
              AND (${{state:sqlstring}}='__all' OR c.status=${{state:sqlstring}})
              AND (${{mode:sqlstring}}='__all' OR c.execution_mode=${{mode:sqlstring}}) ORDER BY __text,__value"""),
        variable('department', 'Departamento de la población', "SELECT DISTINCT COALESCE(NULLIF(trim(p.department),''),'Sin informar') AS __text,COALESCE(NULLIF(trim(p.department),''),'Sin informar') AS __value FROM participants p WHERE (${organization:sqlstring}='__all' OR p.organization_id::text=${organization:sqlstring}) ORDER BY 1"),
        variable('country', 'País · diagnóstico', 'SELECT DISTINCT country_norm FROM event_facts ORDER BY 1'),
        variable('browser', 'Navegador · diagnóstico', 'SELECT DISTINCT browser_family FROM event_facts ORDER BY 1')]}
    full_sql = COHORT + ''' SELECT COALESCE((EXTRACT(EPOCH FROM LEAST(
 MIN(c.start_date),MIN(c.created_at AT TIME ZONE 'UTC'),
 (SELECT MIN(e.event_time AT TIME ZONE 'UTC') FROM events e WHERE e.campaign_id IN (SELECT id FROM cs))))*1000)::bigint,
 (EXTRACT(EPOCH FROM now()-interval '90 days')*1000)::bigint)::text AS __value,
 'Todo el historial seleccionado' AS __text FROM cs c'''
    old['templating']['list'].append({'name':'full_from','label':'Inicio completo','type':'query','datasource':DS,
       'query':full_sql,'definition':full_sql,'refresh':1,'includeAll':False,'multi':False,'hide':2,
       'skipUrlSync':True,'current':{},'options':[]})
    # Keep decision-critical history columns visible together at desktop width.
    history_panel=next(p for p in panels if p['id']==21)
    widths={'Campaña':210,'Estado':80,'Población':150,'Envíos':60,'Con envío':50,
            'Con apertura':80,'Con clic':55,'Tasa de clic (%)':80,'Fecha':100,'Calidad':160}
    labels={'Con envío':'Dest.','Con apertura':'Aperturas','Con clic':'Clics','Tasa de clic (%)':'Clic (%)'}
    for field,width in widths.items():
        properties=[{'id':'custom.width','value':width}]
        if field in labels:properties.append({'id':'displayName','value':labels[field]})
        if field=='Con envío':properties.append({'id':'description','value':'Destinatarios con envío acreditado de esta población; denominador de las tasas.'})
        if field in {'Campaña','Calidad'}:properties.append({'id':'custom.wrapText','value':True})
        if field=='Fecha':properties.append({'id':'unit','value':'time:DD/MM/YYYY'})
        history_panel['fieldConfig']['overrides'].append({'matcher':{'id':'byName','options':field},'properties':properties})
    for field in ['Organización','Resultado','Tasa de apertura (%)']:
        history_panel['fieldConfig']['overrides'].append({'matcher':{'id':'byName','options':field},
          'properties':[{'id':'custom.hidden','value':True}]})
    delta_panel=next(p for p in panels if p['id']==16)
    delta_panel['fieldConfig']['overrides'].append({'matcher':{'id':'byName','options':'Cambio (pp)'},
       'properties':[{'id':'decimals','value':2}]})
    annotations = COHORT + f''' SELECT c.start_date AS time,'Inicio autorizado: '||{CAMPAIGN_TITLE} AS text,'campaña,inicio' AS tags
 FROM cs c CROSS JOIN bounds b WHERE c.start_date BETWEEN b.from_ts AND b.to_ts
 UNION ALL SELECT COALESCE(c.results_closed_at,c.results_close_at) AS time,'Fin de resultados: '||{CAMPAIGN_TITLE} AS text,'campaña,fin' AS tags
 FROM cs c CROSS JOIN bounds b WHERE COALESCE(c.results_closed_at,c.results_close_at) BETWEEN b.from_ts AND b.to_ts'''
    old['annotations'] = {'list': [{'name': 'Inicio autorizado y fin de resultados', 'enable': True, 'hide': False,
                                    'datasource': DS, 'rawQuery': True, 'rawSql': annotations, 'iconColor': '#5794F2'}]}
    # Workplace hierarchy is independent of the event country diagnostic.
    geography=workplace_variables()
    department=next(v for v in old['templating']['list'] if v['name']=='department')
    department.update(query=geography[2]['query'],definition=geography[2]['query'],label=geography[2]['label'])
    variables=old['templating']['list']
    old['templating']['list']=[v for v in variables if v['name'] not in {'department'}]+[geography[0],geography[1],department,geography[3],geography[4]]
    return old


def workplace_variables():
    result=[]
    hierarchy=[('site_country','country','País de la sede'),('site_province','province','Provincia de la sede'),
               ('department','department','Departamento de la sede'),('locality','locality','Localidad de la sede')]
    conditions=["(${organization:sqlstring}='__all' OR s.organization_id::text=${organization:sqlstring})"]
    for name,column,label in hierarchy:
        value=f"COALESCE(NULLIF(trim(s.{column}),''),'Sin informar')"
        result.append(variable(name,label,f'SELECT DISTINCT {value} AS __text,{value} AS __value FROM organization_sites s WHERE '+ ' AND '.join(conditions)+' ORDER BY 1'))
        conditions.append(f"(${{{name}:sqlstring}}='__all' OR {value}=${{{name}:sqlstring}})")
    site=variable('site','Sede','SELECT s.name AS __text,s.id::text AS __value FROM organization_sites s WHERE '+' AND '.join(conditions)+' ORDER BY 1,2')
    site['hide']=2
    result.append(site)
    return result


def organization_site_results():
    # The catalog supplies every declared site, including sites without sends.
    # Historical geography comes from the delivery snapshot, never the person's residence.
    return COHORT + ''', site_counts AS (
 SELECT site_id,site_name,site_country,site_province,department,locality,
 count(DISTINCT ROW(campaign_id,recipient_key)) FILTER(WHERE nullif(recipient_key,'') IS NOT NULL) AS n,
 count(DISTINCT ROW(campaign_id,recipient_key)) FILTER(WHERE clicked AND nullif(recipient_key,'') IS NOT NULL) AS clicks
 FROM flags GROUP BY 1,2,3,4,5,6
), site_rows AS (
 SELECT s.id,s.organization_id,COALESCE(c.site_name,s.name) AS name,
 COALESCE(c.site_country,s.country) AS country,COALESCE(c.site_province,s.province) AS province,
 COALESCE(c.department,s.department) AS department,COALESCE(c.locality,s.locality) AS locality,
 COALESCE(c.n,0) AS n,COALESCE(c.clicks,0) AS clicks,
 (SELECT count(*) FROM participants p WHERE (p.organization_id,p.site_id)=(s.organization_id,s.id) AND p.is_active AND p.consent) AS assigned
 FROM organization_sites s LEFT JOIN site_counts c ON c.site_id=s.id::text
 WHERE s.organization_id::text=${organization:sqlstring}
 AND (${site:sqlstring}='__all' OR s.id::text=${site:sqlstring})
), located AS (
 SELECT s.*,g.lat,g.lon,g.precision,g.source
 FROM site_rows s LEFT JOIN LATERAL (
 SELECT g.* FROM organization_site_geo g
 WHERE lower(g.country)=lower(s.country) AND lower(g.province)=lower(s.province)
 AND translate(lower(g.department),'áéíóúü','aeiouu')=translate(lower(s.department),'áéíóúü','aeiouu')
 AND (lower(g.locality)=lower(s.locality) OR g.locality='')
 ORDER BY (g.locality<>'') DESC LIMIT 1
 ) g ON true
 WHERE (${site_country:sqlstring}='__all' OR COALESCE(NULLIF(trim(s.country),''),'Sin informar')=${site_country:sqlstring})
 AND (${site_province:sqlstring}='__all' OR COALESCE(NULLIF(trim(s.province),''),'Sin informar')=${site_province:sqlstring})
 AND (${department:sqlstring}='__all' OR COALESCE(NULLIF(trim(s.department),''),'Sin informar')=${department:sqlstring})
 AND (${locality:sqlstring}='__all' OR COALESCE(NULLIF(trim(s.locality),''),'Sin informar')=${locality:sqlstring})
)
SELECT name AS "Sede",COALESCE(NULLIF(trim(country),''),'Sin informar') AS "País",
 COALESCE(NULLIF(trim(province),''),'Sin informar') AS "Provincia",COALESCE(NULLIF(trim(department),''),'Sin informar') AS "Departamento",
 COALESCE(NULLIF(trim(locality),''),'Sin informar') AS "Localidad",
 assigned AS "Destinatarios asignados",n AS "Con envío",clicks AS "Con clic",
 CASE WHEN n>0 THEN round(100.0*clicks/n,2) END AS "Tasa de clic (%)",
 lat,lon,CASE precision WHEN 'locality' THEN 'Localidad' WHEN 'department' THEN 'Departamento · centroide aproximado' ELSE 'Sin coordenadas' END AS "Ubicación del punto",
 source AS "Fuente de coordenadas" FROM located'''


def build_organization_detail(multiple):
    d=build()
    d['uid']='hooklight-organization-multi' if multiple else 'hooklight-organization-single'
    d['title']='Hooklight · organización · '+('múltiples sedes' if multiple else 'sede única')
    for v in d['templating']['list']:
        if v['name']=='organization':v['hide']=2
        if v['name']=='site':v['hide']=0 if multiple else 2
    d['links']=[{'title':'Volver al detalle de la organización','type':'link','url':'http://127.0.0.1:8010/operator/#/organizations/${organization:raw}','targetBlank':False}]
    panels=d['panels']
    top=0
    for p in panels:p['gridPos']['y']+=23 if multiple else 14
    sql=organization_site_results()
    comparison_sql='SELECT "Sede","Destinatarios asignados","Con envío","Con clic","Tasa de clic (%)" FROM ('+sql+') results'
    unlocated_sql='SELECT "Sede","País","Provincia","Departamento","Localidad" FROM ('+sql+') results'
    if multiple:
        panels.append(panel(200,'Resultados por sede',comparison_sql+' ORDER BY "Sede"',0,12,24,9))
    description=('Sedes declaradas: país, provincia, departamento y localidad. Tamaño: destinatarios activos con consentimiento asignados actualmente. '
                 'Color: tasa de clic de la población con envío en el rango; sin envío = N/D. Coordenadas del catálogo, sin IP ni país de eventos. '
                 'Los centroides de departamento son aproximados; el historial conserva la ubicación de cada entrega.')
    geomap=panel(201,'Mapa de sedes asignadas',sql+' WHERE lat IS NOT NULL AND lon IS NOT NULL',0,top,16,12,kind='geomap',description=description)
    # Grafana 11.1's fit helper ignores its VectorImage marker layer. Start at
    # the coverage of our existing coordinate catalog; this is only the camera,
    # never a fallback coordinate for a site. Pan/zoom remain available.
    geomap['options']={
      'view':{'id':'coords','lat':-33.6,'lon':-68.6,'zoom':6},
      'basemap':{'name':'OpenStreetMap','type':'osm-standard','config':{}},
      'controls':{'showZoom':True,'showScale':True,'showAttribution':True,'mouseWheelZoom':False},
      'layers':[{'name':'Sedes','type':'markers','location':{'mode':'coords','latitude':'lat','longitude':'lon'},
        'config':{'showLegend':True,'style':{'color':{'field':'Tasa de clic (%)','fixed':'grey'},
          'size':{'field':'Destinatarios asignados','fixed':6,'min':6,'max':28},'opacity':0.85,
          'text':{'field':'Sede','fixed':''}}}}]}
    geomap['fieldConfig']['defaults'].update(color={'mode':'continuous-GrYlRd'})
    geomap['fieldConfig']['overrides'].append({'matcher':{'id':'byName','options':'Tasa de clic (%)'},'properties':[
      {'id':'mappings','value':[{'type':'special','options':{'match':'null','result':{'text':'N/D','color':'#8e8e8e','index':0}}}]}]})
    panels.extend([geomap,panel(202,'Sedes sin ubicar',unlocated_sql+' WHERE lat IS NULL OR lon IS NULL ORDER BY "Sede"',16,top,8,12,
      description='No hay coordenadas verificadas para estas sedes. Se conservan sus datos declarados y sus resultados; no se inventan puntos.')])
    return d


if __name__ == '__main__':
    DASHBOARD.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for multiple in (False,True):
        detail=build_organization_detail(multiple)
        (DASHBOARD.parent/(detail['uid']+'.json')).write_text(json.dumps(detail,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Dashboard generado desde cohort.sql y campaign_risk.sql')
