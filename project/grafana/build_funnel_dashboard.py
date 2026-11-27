"""Compact, flat Grafana dashboard with meaningful colors and comparable periods."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'dashboards/hooklight-acquisition-funnel.json'
RANGE = '$__timeFrom()::timestamptz, $__timeTo()::timestamptz'
PRODUCT = '${product:sqlstring}'
JOURNEY = f'public.hooklight_funnel_journey_product({RANGE},{PRODUCT})'
DS = {'type': 'postgres', 'uid': 'hooklight-funnel-postgres'}
GREEN, ORANGE, NEUTRAL, BLUE = '#18b98b', '#ff9560', '#17324d', '#244b70'


def caption(identity, text, x, y, width=24, height=2):
    return {'id': identity, 'type': 'text', 'title': '',
            'gridPos': {'x': x, 'y': y, 'w': width, 'h': height},
            'options': {'mode': 'markdown', 'content': text}}


def chart(identity, title, sql, x, y, width, height, kind, explanation):
    return {'id': identity, 'type': kind, 'title': title, 'description': explanation,
            'gridPos': {'x': x, 'y': y, 'w': width, 'h': height}, 'datasource': DS,
            'targets': [{'refId': 'A', 'format': 'table', 'rawQuery': True, 'editorMode': 'code', 'rawSql': sql}],
            'fieldConfig': {'defaults': {'noValue': '—', 'unit': 'none', 'decimals': 0,
                'color': {'mode': 'fixed', 'fixedColor': NEUTRAL},
                'custom': {'align': 'auto', 'cellOptions': {'type': 'auto'}}}, 'overrides': []},
            'options': {'showHeader': True, 'cellHeight': 'sm', 'enablePagination': True}}


def override(panel, name, *properties):
    panel['fieldConfig']['overrides'].append({'matcher': {'id': 'byName', 'options': name},
        'properties': [{'id': key, 'value': value} for key, value in properties]})


def product_colors(panel):
    override(panel,'Producto',('custom.cellOptions',{'type':'color-background','mode':'basic'}),
        ('mappings',[{'type':'value','options':{
            'Verify':{'text':'Verify','color':GREEN,'index':0},
            'Guard':{'text':'Guard','color':BLUE,'index':1}}}]))


def number(expression):
    return f"replace(trim(trailing '.' from trim(trailing '0' from to_char({expression},'FM999999999999999990.00'))),'.',',')"


def trend(identity, metric, title, x):
    label = f'''CASE WHEN current_value IS NULL OR previous_value IS NULL THEN '— no comparable'
        WHEN previous_value=0 AND current_value=0 THEN '→ sin actividad'
        WHEN previous_value=0 THEN '↑ desde cero · sin %'
        ELSE CASE direction WHEN 'up' THEN '↑ ' WHEN 'down' THEN '↓ ' ELSE '→ ' END || {number('abs(change_percent)')} || '%' END'''
    if metric == 'conversion':
        label += f''' || CASE WHEN current_value IS NOT NULL AND previous_value IS NOT NULL
            THEN ' · ' || {number('previous_value')} || '% → ' || {number('current_value')} || '%' ELSE '' END'''
    name = 'Todos los productos · igual duración' if metric == 'registrations' else 'Tasa anterior → actual · producto elegido'
    result = chart(identity,title,f'''SELECT {label} AS "{name}"
        FROM public.hooklight_funnel_trends({RANGE},{PRODUCT}) WHERE metric='{metric}' ''',
        x,2,8 if metric=='registrations' else 10,3,'stat','Cambio frente al período inmediatamente anterior, con la misma duración. Verde: mejora. Naranja: caída. Sin base anterior no se inventa un porcentaje.')
    result['options'] = {'reduceOptions': {'values': True, 'calcs': ['lastNotNull'], 'fields': '/.*/', 'limit': 1},
        'orientation': 'vertical', 'textMode': 'value_and_name', 'colorMode': 'value', 'graphMode': 'none',
        'text': {'valueSize': 25, 'titleSize': 12}}
    result['fieldConfig']['defaults']['mappings'] = [{'type':'regex','options':{
        'pattern':pattern,'result':{'color':color,'index':index}}}
        for index,(pattern,color) in enumerate([('^↑.*',GREEN),('^↓.*',ORANGE),('^[→—].*',NEUTRAL)])]
    return result


def build():
    journey = chart(6,'Personas que siguen',f'''WITH steps AS (
        SELECT *,max(persons) OVER () AS initial FROM {JOURNEY} WHERE step>1
    ) SELECT CASE stage WHEN 'registered' THEN 'Registro' WHEN 'consulted' THEN 'Consulta'
        ELSE 'Contacto' END || ' · ' || persons::text AS "Paso",
        (initial-coalesce(previous_persons,initial))/2.0 AS "Margen izquierdo",
        coalesce(lost_persons,0)/2.0 AS "Caída izquierda",persons AS "Siguen",
        coalesce(lost_persons,0)/2.0 AS "Caída derecha",
        (initial-coalesce(previous_persons,initial))/2.0 AS "Margen derecho"
        FROM steps ORDER BY step''',0,8,12,5,'barchart',
        'Las mismas personas: registro, primera consulta del producto elegido y contacto posterior. Verde: siguen. Naranja: se pierden desde el paso anterior.')
    journey['options'] = {'xField': 'Paso', 'orientation': 'horizontal', 'stacking': 'normal',
        'groupWidth': 1, 'barWidth': 0.97, 'showValue': 'never',
        'legend': {'showLegend': False}, 'tooltip': {'mode': 'none'}}
    journey['fieldConfig']['defaults']['custom'] = {'fillOpacity': 100, 'lineWidth': 0, 'axisPlacement': 'auto'}
    journey['fieldConfig']['defaults']['min'] = 0
    override(journey,'Siguen',('color',{'mode':'fixed','fixedColor':GREEN}))
    for name in ('Margen izquierdo','Margen derecho'):
        override(journey,name,('color',{'mode':'fixed','fixedColor':'transparent'}),('custom.fillOpacity',0),
                 ('custom.hideFrom',{'legend':True,'tooltip':True,'viz':False}))
    for name in ('Caída izquierda','Caída derecha'):
        override(journey,name,('color',{'mode':'fixed','fixedColor':ORANGE}))

    rates = chart(16,'Cuántos pasan y cuántos se pierden',f'''SELECT
        CASE stage WHEN 'registered' THEN 'Registro' WHEN 'consulted' THEN 'Consulta' ELSE 'Contacto' END AS "Paso",
        pass_percent AS "% anterior",initial_percent AS "% inicio",lost_persons AS "Se pierden"
        FROM {JOURNEY} WHERE step>1 ORDER BY step''',12,8,12,5,'table',
        '% del paso: respecto al anterior. % del inicio: respecto a todos los registrados. Se pierden: personas del paso anterior que no avanzaron.')
    for name,width,unit in [('Paso',75,'none'),('% anterior',88,'percent'),('% inicio',78,'percent'),('Se pierden',90,'none')]:
        override(rates,name,('custom.width',width),('unit',unit),('decimals',0 if unit=='none' else 2))
    override(rates,'Se pierden',('custom.cellOptions',{'type':'color-background','mode':'basic'}),
        ('thresholds',{'mode':'absolute','steps':[{'color':NEUTRAL,'value':None},{'color':ORANGE,'value':1}]}),
        ('color',{'mode':'thresholds'}))

    daily = chart(7,'Registros · todas las cuentas',f'''SELECT day AS time,registrations AS "Personas"
        FROM public.hooklight_funnel_registrations({RANGE}) ORDER BY day''',0,19,8,6,'timeseries',
        'Cuentas de todos los productos, por día de Argentina y dentro de las fechas elegidas.')
    daily['targets'][0]['format'] = 'time_series'
    daily['fieldConfig']['defaults']['decimals'] = 1
    daily['fieldConfig']['defaults']['custom'] = {'drawStyle':'bars','lineWidth':0,'fillOpacity':100,
        'showPoints':'never','axisLabel':'Personas','spanNulls':False}
    daily['options'] = {'legend':{'showLegend':False},'tooltip':{'mode':'single'}}
    daily['fieldConfig']['defaults']['color']['fixedColor'] = GREEN

    usage = chart(8,'Consultas por persona',f'''SELECT initcap(product) AS "Producto",
        average_per_person AS "Promedio",maximum_per_person AS "Máximo"
        FROM public.hooklight_funnel_usage_simple({RANGE}) WHERE ({PRODUCT}='all' OR product={PRODUCT}) ORDER BY product''',
        18,13,6,6,'table','Promedio y máximo por persona del producto elegido; sólo grupos de cinco o más. Verify verde y Guard azul.')
    for name,width,decimals in [('Producto',80,0),('Promedio',95,2),('Máximo',80,0)]:
        override(usage,name,('custom.width',width),('decimals',decimals))
    product_colors(usage)

    limits = chart(9,'Cuándo se quedan sin consultas',f'''SELECT initcap(product) AS "Producto",
        CASE stage WHEN 'limit' THEN 'Se agotó el plan' ELSE 'Pausa de seguridad' END AS "Motivo",total AS "Intentos"
        FROM public.hooklight_funnel_totals({RANGE}) WHERE stage IN ('limit','security_limit')
        AND ({PRODUCT}='all' OR product={PRODUCT}) ORDER BY product,stage''',16,19,8,6,'table',
        'Naranja: oportunidad al agotarse el plan. Azul: bloqueo por protección. Son intentos, no personas distintas.')
    for name,width in [('Producto',75),('Motivo',150),('Intentos',70)]:
        override(limits,name,('custom.width',width))
    product_colors(limits)
    override(limits,'Motivo',('custom.cellOptions',{'type':'color-background','mode':'basic'}),('mappings',[{'type':'value','options':{
        'Se agotó el plan':{'text':'Se agotó el plan','color':ORANGE,'index':0},
        'Pausa de seguridad':{'text':'Pausa de seguridad','color':BLUE,'index':1}}}]))

    donut = chart(17,'Uso por producto',f'''SELECT
        sum(consultations) FILTER (WHERE product='verify') AS "Verify",
        sum(consultations) FILTER (WHERE product='guard') AS "Guard"
        FROM public.hooklight_funnel_usage({RANGE}) WHERE ({PRODUCT}='all' OR product={PRODUCT})''',
        12,13,6,6,'hooklight-donut-panel','Consultas de cuentas personales. Porcentaje entre los productos visibles; sólo grupos de cinco o más personas. Respeta fechas y producto.')
    donut['options'] = {}
    for name,color in [('Verify',GREEN),('Guard',BLUE)]:
        override(donut,name,('color',{'mode':'fixed','fixedColor':color}))

    limit_bars = chart(18,'Por qué se frenan las consultas',f'''SELECT initcap(product) AS "Producto",
        coalesce(sum(total) FILTER (WHERE stage='limit'),0) AS "Plan agotado",
        coalesce(sum(total) FILTER (WHERE stage='security_limit'),0) AS "Protección"
        FROM public.hooklight_funnel_totals({RANGE}) WHERE stage IN ('limit','security_limit')
          AND ({PRODUCT}='all' OR product={PRODUCT}) GROUP BY product ORDER BY product''',
        8,19,8,6,'barchart','Intentos rechazados. Naranja: plan agotado, oportunidad. Azul: pausa por protección. Mismos datos que la tabla.')
    limit_bars['options'] = {'xField':'Producto','orientation':'horizontal','stacking':'normal',
        'showValue':'always','legend':{'showLegend':True,'placement':'bottom'},'tooltip':{'mode':'multi'}}
    limit_bars['fieldConfig']['defaults']['custom'] = {'fillOpacity':100,'lineWidth':0}
    limit_bars['fieldConfig']['defaults']['min'] = 0
    for name,color in [('Plan agotado',ORANGE),('Protección',BLUE)]:
        override(limit_bars,name,('color',{'mode':'fixed','fixedColor':color}))

    weekly = chart(19,'Registro → contacto por semana',f'''SELECT greatest(week,$__timeFrom()::timestamptz) AS time,conversion_percent AS value,
        CASE {PRODUCT} WHEN 'verify' THEN 'Verify' WHEN 'guard' THEN 'Guard' ELSE 'Registro → contacto' END AS metric
        FROM public.hooklight_funnel_weekly({RANGE},{PRODUCT}) ORDER BY week''',
        0,13,12,6,'timeseries','De quienes se registraron cada semana, cuántos consultaron y pidieron contacto antes del fin elegido. Las semanas de los bordes pueden ser parciales y las recientes tienen menos tiempo; sin registros la tasa es desconocida.')
    weekly['targets'][0]['format'] = 'time_series'
    weekly['fieldConfig']['defaults'].update({'unit':'percent','decimals':2,'min':0,'max':100,'color':{'mode':'fixed','fixedColor':GREEN}})
    weekly['fieldConfig']['defaults']['custom'] = {'drawStyle':'line','lineWidth':2,'fillOpacity':0,
        'showPoints':'always','pointSize':5,'spanNulls':False,'axisLabel':'Registro → contacto (%)'}
    weekly['options'] = {'legend':{'showLegend':False},'tooltip':{'mode':'single'}}
    for name,color in [('Verify',GREEN),('Guard',BLUE)]:
        override(weekly,name,('color',{'mode':'fixed','fixedColor':color}))

    gauge = chart(21,'Registro → contacto',f'''SELECT initial_percent AS "Personas que llegan al contacto"
        FROM {JOURNEY} WHERE step=4''',18,2,6,6,'gauge',
        'Porcentaje del registro inicial que consultó y después pidió contacto. Respeta producto y fechas. Sin registros: dato desconocido; no representa pagos.')
    gauge['fieldConfig']['defaults'].update({'unit':'percent','decimals':1,'min':0,'max':100,
        'color':{'mode':'fixed','fixedColor':GREEN},'thresholds':{'mode':'absolute','steps':[{'color':GREEN,'value':None}]}})
    gauge['options'] = {'reduceOptions':{'values':False,'calcs':['lastNotNull'],'fields':''},
        'orientation':'auto','showThresholdLabels':False,'showThresholdMarkers':False}

    panels = [caption(1,'**Visitas → registro: sin vínculo.** El recorrido empieza al registrarse.',0,0),
        trend(2,'registrations','Registros · cambio',0),
        trend(3,'conversion','Registro → contacto · cambio',8),gauge,
        caption(10,'**Verde: avanzan; naranja: se pierden.** % anterior y del inicio. Semanas de registro: las recientes tienen menos tiempo. Uso: grupos de 5 o más.',0,5,18,3),
        journey,rates,weekly,donut,usage,
        daily,limit_bars,limits]
    product = {'name':'product','label':'Producto','type':'custom','query':'Ambos : all,Verify : verify,Guard : guard',
        'hide':0,'multi':False,'includeAll':False,'skipUrlSync':False,
        'current':{'selected':True,'text':'Ambos','value':'all'},
        'options':[{'selected':value=='all','text':label,'value':value} for label,value in [('Ambos','all'),('Verify','verify'),('Guard','guard')]]}
    return {'uid':'hooklight-acquisition-funnel','title':'Hooklight · Cómo avanza la gente',
        'tags':['hooklight','interesados'],'schemaVersion':39,'version':4,'editable':False,
        'timezone':'America/Argentina/Buenos_Aires','refresh':'5m',
        'time':{'from':'now-30d/d','to':'now'},'timepicker':{'hidden':False,'refresh_intervals':['5m','15m','1h']},
        'templating':{'list':[product]},'panels':panels,'annotations':{'list':[]}}


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(build(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
