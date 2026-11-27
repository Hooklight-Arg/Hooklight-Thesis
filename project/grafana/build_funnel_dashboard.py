"""A nested person journey. Anonymous visits remain explicitly unlinked."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'dashboards/hooklight-acquisition-funnel.json'
RANGE = '$__timeFrom()::timestamptz, $__timeTo()::timestamptz'
DS = {'type': 'postgres', 'uid': 'hooklight-funnel-postgres'}


def caption(identity, title, text, y, height=3):
    return {'id': identity, 'type': 'text', 'title': title,
            'gridPos': {'x': 0, 'y': y, 'w': 24, 'h': height},
            'options': {'mode': 'markdown', 'content': text}}


def chart(identity, sql, y, height, kind, explanation):
    return {'id': identity, 'type': kind, 'title': '', 'description': explanation,
            'gridPos': {'x': 0, 'y': y, 'w': 24, 'h': height}, 'datasource': DS,
            'targets': [{'refId': 'A', 'format': 'table', 'rawQuery': True, 'editorMode': 'code', 'rawSql': sql}],
            'fieldConfig': {'defaults': {'noValue': 'Sin datos', 'unit': 'none', 'decimals': 0,
                'color': {'mode': 'fixed', 'fixedColor': '#32B89A'},
                'custom': {'align': 'auto', 'cellOptions': {'type': 'auto'}}}, 'overrides': []},
            'options': {'showHeader': True, 'cellHeight': 'sm', 'enablePagination': True}}


def build():
    journey_line = 'De quienes se registraron, cuántos consultaron por primera vez y después pidieron contacto. El % compara cada paso con el anterior.'
    daily_line = 'Cuentas creadas día por día, dentro de las fechas elegidas y con horario de Argentina.'
    usage_line = 'Promedio y máximo de consultas por persona; se muestran sólo grupos de cinco o más.'
    limits_line = 'Intentos frenados por el plan o por protección; una persona puede intentar varias veces.'
    journey = chart(6, f'''WITH steps AS (
        SELECT *,max(persons) OVER () AS initial FROM public.hooklight_funnel_journey({RANGE})
        WHERE step>1
    )
    SELECT CASE stage WHEN 'registered' THEN 'Se registraron' WHEN 'consulted' THEN 'Consultaron'
            ELSE 'Contacto' END || ' · ' || persons::text ||
            CASE WHEN pass_percent IS NULL THEN '' ELSE ' · ' ||
                CASE WHEN pass_percent=trunc(pass_percent) THEN trunc(pass_percent)::text
                     ELSE replace(pass_percent::text,'.',',') END || '%' END AS "Paso",
        (initial-persons)/2.0 AS "Margen inicial", persons AS "Personas",
        (initial-persons)/2.0 AS "Margen final"
    FROM steps ORDER BY step''', 11, 8, 'barchart', journey_line)
    journey['options'] = {'xField': 'Paso', 'orientation': 'horizontal', 'stacking': 'normal',
        'groupWidth': 1, 'barWidth': 0.98, 'showValue': 'never',
        'legend': {'showLegend': False}, 'tooltip': {'mode': 'none'}}
    journey['fieldConfig']['defaults']['custom'] = {'fillOpacity': 100, 'lineWidth': 0, 'axisPlacement': 'auto'}
    journey['fieldConfig']['defaults']['min'] = 0
    for name in ('Margen inicial', 'Margen final'):
        journey['fieldConfig']['overrides'].append({'matcher': {'id': 'byName', 'options': name},
            'properties': [{'id': 'color', 'value': {'mode': 'fixed', 'fixedColor': 'transparent'}},
                           {'id': 'custom.fillOpacity', 'value': 0},
                           {'id': 'custom.hideFrom', 'value': {'legend': True, 'tooltip': True, 'viz': False}}]})

    daily = chart(7, f'''SELECT day AS time,registrations AS "Personas"
        FROM public.hooklight_funnel_registrations({RANGE}) ORDER BY day''', 22, 7, 'timeseries', daily_line)
    daily['targets'][0]['format'] = 'time_series'
    daily['fieldConfig']['defaults']['decimals'] = 1
    daily['fieldConfig']['defaults']['custom'] = {'drawStyle': 'bars', 'lineWidth': 0, 'fillOpacity': 85,
        'showPoints': 'never', 'axisLabel': 'Personas que se registraron', 'spanNulls': False}
    daily['options'] = {'legend': {'showLegend': False}, 'tooltip': {'mode': 'single'}}

    usage = chart(8, f'''SELECT initcap(product) AS "Producto",
        average_per_person AS "Promedio por persona", maximum_per_person AS "Máximo"
        FROM public.hooklight_funnel_usage_simple({RANGE}) ORDER BY product''', 32, 4, 'table', usage_line)
    usage['fieldConfig']['defaults']['decimals'] = 2
    for name, width, decimals in [('Producto',80,0), ('Promedio por persona',180,2), ('Máximo',70,0)]:
        usage['fieldConfig']['overrides'].append({'matcher': {'id': 'byName', 'options': name},
            'properties': [{'id': 'custom.width', 'value': width}, {'id': 'decimals', 'value': decimals}]})

    limits = chart(9, f'''SELECT initcap(product) AS "Producto",
        CASE stage WHEN 'limit' THEN 'Se agotó el plan' ELSE 'Pausa de seguridad' END AS "Motivo",
        total AS "Intentos" FROM public.hooklight_funnel_totals({RANGE})
        WHERE stage IN ('limit','security_limit') ORDER BY product,stage''', 39, 5, 'table', limits_line)
    for name, width in [('Producto',80), ('Motivo',180), ('Intentos',70)]:
        limits['fieldConfig']['overrides'].append({'matcher': {'id': 'byName', 'options': name},
            'properties': [{'id': 'custom.width', 'value': width}]})

    panels = [caption(1, 'Visitas → registro: sin vínculo',
        'Se guardó sólo el total de páginas; no se sabe quién terminó registrándose. '
        '**Ese paso todavía no se puede medir.**\n\n'
        'Abajo se sigue a las personas registradas en las fechas elegidas.', 0, 7),
        caption(10, 'Cuántas personas siguen adelante', journey_line, 7, 4), journey,
        caption(20, 'Cuántas personas se registran cada día', daily_line, 19), daily,
        caption(30, 'Cuánto usan Verify y Guard', usage_line, 29), usage,
        caption(40, 'Cuándo se quedan sin consultas', limits_line, 36), limits]
    return {'uid': 'hooklight-acquisition-funnel', 'title': 'Hooklight · Cómo avanza la gente',
            'tags': ['hooklight', 'interesados'], 'schemaVersion': 39, 'version': 2, 'editable': False,
            'timezone': 'America/Argentina/Buenos_Aires', 'refresh': '5m',
            'time': {'from': 'now-30d/d', 'to': 'now'}, 'templating': {'list': []},
            'panels': panels, 'annotations': {'list': []}}


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
