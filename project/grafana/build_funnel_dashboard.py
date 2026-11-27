"""Compact, flat Grafana dashboard with meaningful colors and comparable periods."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'dashboards/hooklight-acquisition-funnel.json'
RANGE = '$__timeFrom()::timestamptz, $__timeTo()::timestamptz'
PRODUCT = '${product:sqlstring}'
JOURNEY = f'public.hooklight_funnel_journey_product({RANGE},{PRODUCT})'
DS = {'type': 'postgres', 'uid': 'hooklight-funnel-postgres'}
NEUTRAL, AMBER, BLUE = '#7A838B', '#B7791F', '#426B91'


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
        x,2,12,3,'stat','Cambio frente al período inmediatamente anterior, con la misma duración. Sin base anterior no se inventa un porcentaje.')
    result['options'] = {'reduceOptions': {'values': True, 'calcs': ['lastNotNull'], 'fields': '/.*/', 'limit': 1},
        'orientation': 'vertical', 'textMode': 'value_and_name', 'colorMode': 'none', 'graphMode': 'none',
        'text': {'valueSize': 27, 'titleSize': 12}}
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
        FROM steps ORDER BY step''',0,7,13,5,'barchart',
        'Las mismas personas: registro, primera consulta del producto elegido y contacto posterior. Ámbar: se pierden desde el paso anterior.')
    journey['options'] = {'xField': 'Paso', 'orientation': 'horizontal', 'stacking': 'normal',
        'groupWidth': 1, 'barWidth': 0.97, 'showValue': 'never',
        'legend': {'showLegend': False}, 'tooltip': {'mode': 'none'}}
    journey['fieldConfig']['defaults']['custom'] = {'fillOpacity': 100, 'lineWidth': 0, 'axisPlacement': 'auto'}
    journey['fieldConfig']['defaults']['min'] = 0
    for name in ('Margen izquierdo','Margen derecho'):
        override(journey,name,('color',{'mode':'fixed','fixedColor':'transparent'}),('custom.fillOpacity',0),
                 ('custom.hideFrom',{'legend':True,'tooltip':True,'viz':False}))
    for name in ('Caída izquierda','Caída derecha'):
        override(journey,name,('color',{'mode':'fixed','fixedColor':AMBER}))

    rates = chart(16,'Cuántos pasan y cuántos se pierden',f'''SELECT
        CASE stage WHEN 'registered' THEN 'Registro' WHEN 'consulted' THEN 'Consulta' ELSE 'Contacto' END AS "Paso",
        pass_percent AS "% anterior",initial_percent AS "% inicio",lost_persons AS "Se pierden"
        FROM {JOURNEY} WHERE step>1 ORDER BY step''',13,7,11,5,'table',
        '% del paso: respecto al anterior. % del inicio: respecto a todos los registrados. Se pierden: personas del paso anterior que no avanzaron.')
    for name,width,unit in [('Paso',65,'none'),('% anterior',90,'percent'),('% inicio',80,'percent'),('Se pierden',95,'none')]:
        override(rates,name,('custom.width',width),('unit',unit),('decimals',0 if unit=='none' else 2))
    override(rates,'Se pierden',('custom.cellOptions',{'type':'color-text'}),
        ('thresholds',{'mode':'absolute','steps':[{'color':NEUTRAL,'value':None},{'color':AMBER,'value':1}]}),
        ('color',{'mode':'thresholds'}))

    daily = chart(7,'Registros por día',f'''SELECT day AS time,registrations AS "Personas"
        FROM public.hooklight_funnel_registrations({RANGE}) ORDER BY day''',0,14,10,5,'timeseries',
        'Cuentas de todos los productos, por día de Argentina y dentro de las fechas elegidas.')
    daily['targets'][0]['format'] = 'time_series'
    daily['fieldConfig']['defaults']['decimals'] = 1
    daily['fieldConfig']['defaults']['custom'] = {'drawStyle':'bars','lineWidth':0,'fillOpacity':100,
        'showPoints':'never','axisLabel':'Personas','spanNulls':False}
    daily['options'] = {'legend':{'showLegend':False},'tooltip':{'mode':'single'}}

    usage = chart(8,'Consultas por persona',f'''SELECT initcap(product) AS "Producto",
        average_per_person AS "Promedio",maximum_per_person AS "Máximo"
        FROM public.hooklight_funnel_usage_simple({RANGE}) WHERE ({PRODUCT}='all' OR product={PRODUCT}) ORDER BY product''',
        10,14,7,5,'table','Promedio y máximo por persona del producto elegido; sólo grupos de cinco o más.')
    for name,width,decimals in [('Producto',80,0),('Promedio',95,2),('Máximo',80,0)]:
        override(usage,name,('custom.width',width),('decimals',decimals))

    limits = chart(9,'Cuándo se quedan sin consultas',f'''SELECT initcap(product) AS "Producto",
        CASE stage WHEN 'limit' THEN 'Se agotó el plan' ELSE 'Pausa de seguridad' END AS "Motivo",total AS "Intentos"
        FROM public.hooklight_funnel_totals({RANGE}) WHERE stage IN ('limit','security_limit')
        AND ({PRODUCT}='all' OR product={PRODUCT}) ORDER BY product,stage''',17,14,7,5,'table',
        'Ámbar: oportunidad al agotarse el plan. Azul: bloqueo por protección. Son intentos, no personas distintas.')
    for name,width in [('Producto',75),('Motivo',150),('Intentos',70)]:
        override(limits,name,('custom.width',width))
    override(limits,'Motivo',('custom.cellOptions',{'type':'color-text'}),('mappings',[{'type':'value','options':{
        'Se agotó el plan':{'text':'Se agotó el plan','color':AMBER,'index':0},
        'Pausa de seguridad':{'text':'Pausa de seguridad','color':BLUE,'index':1}}}]))

    panels = [caption(1,'**Visitas → registro: sin vínculo.** El recorrido empieza al registrarse.',0,0),
        trend(2,'registrations','Registros · cambio',0),
        trend(3,'conversion','Registro → contacto · cambio',12),
        caption(10,'Gris: avanzan. Ámbar: se pierden. Se comparan con el paso anterior y con el inicio.',0,5),
        journey,rates,
        caption(20,'**Registros por día:** todas las cuentas.',0,12,10),
        caption(30,'**Uso:** promedio y máximo por persona; grupos de cinco o más.',10,12,7),
        caption(40,'**Límites:** ámbar = oportunidad; azul = protección.',17,12,7),daily,usage,limits]
    product = {'name':'product','label':'Producto','type':'custom','query':'Ambos : all,Verify : verify,Guard : guard',
        'hide':0,'multi':False,'includeAll':False,'skipUrlSync':False,
        'current':{'selected':True,'text':'Ambos','value':'all'},
        'options':[{'selected':value=='all','text':label,'value':value} for label,value in [('Ambos','all'),('Verify','verify'),('Guard','guard')]]}
    return {'uid':'hooklight-acquisition-funnel','title':'Hooklight · Cómo avanza la gente',
        'tags':['hooklight','interesados'],'schemaVersion':39,'version':3,'editable':False,
        'timezone':'America/Argentina/Buenos_Aires','refresh':'5m',
        'time':{'from':'now-30d/d','to':'now'},'timepicker':{'hidden':False,'refresh_intervals':['5m','15m','1h']},
        'templating':{'list':[product]},'panels':panels,'annotations':{'list':[]}}


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(build(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
