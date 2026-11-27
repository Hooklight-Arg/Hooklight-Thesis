"""Acquisition dashboard; all targets return aggregates, never identity rows."""
import json
from pathlib import Path

from build_dashboard import panel

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'dashboards/hooklight-acquisition-funnel.json'
RANGE = '$__timeFrom()::timestamptz, $__timeTo()::timestamptz'
TOTALS = f'public.hooklight_funnel_totals({RANGE})'
CONVERSION = f'public.hooklight_funnel_conversion({RANGE})'
USAGE = f'public.hooklight_funnel_usage({RANGE})'


def build():
    panels = [
        {'id': 1, 'type': 'text', 'title': 'Embudo de adquisición · lectura de las métricas',
         'gridPos': {'x': 0, 'y': 0, 'w': 24, 'h': 8},
         'options': {'mode': 'markdown', 'content':
             'Etapas independientes: no representa una misma cohorte de visitantes. '
             '**Gratis → contacto** usa registros del rango y leads posteriores; no acredita pagos.\n\n'
             'Activación = 1ª consulta. Uso: grupos ≥5, sin identidades. UTC. '
             'Visitas/límites por hora. Definiciones: ⓘ.'}},
        panel(2, 'Registros nuevos', f'SELECT registrations AS "Cuentas confirmadas" FROM {CONVERSION}',
              0, 5, 6, 4, 'stat', 'Cuentas públicas confirmadas en el período; excluye altas administrativas.'),
        panel(3, 'Gratis → contacto', f'SELECT conversion_percent AS "Conversión (%)" FROM {CONVERSION}',
              6, 5, 6, 4, 'stat', 'Cohorte de registros del rango. Cada cuenta convierte una vez por email coincidente; lead posterior al alta y anterior al fin. Sin registros: N/D.', 'percent'),
        panel(4, 'Cuentas de la cohorte con contacto', f'SELECT contacted AS "Cuentas con lead" FROM {CONVERSION}',
              12, 5, 6, 4, 'stat', 'Numerador de la conversión; varios leads de una cuenta cuentan una vez. Excluye privacidad.'),
        panel(5, 'Leads comerciales guardados', f"SELECT coalesce(sum(total),0) AS \"Leads\" FROM {TOTALS} WHERE stage='lead'",
              18, 5, 6, 4, 'stat', 'Todos los leads comerciales del rango; incluye invitados y entregas fallidas. No equivale al numerador de conversión.'),
        panel(6, 'Actividad en cada etapa', f'''WITH stages(ord,stage,label) AS (VALUES
            (1,'visit','Visita · páginas'), (2,'anonymous_trial','Prueba anónima · Verify'),
            (3,'registration','Registro confirmado'), (4,'activation','Activación · 1ª consulta'),
            (5,'limit','Choca límite comercial'), (6,'lead','Contacto / lead'))
            SELECT s.label AS "Etapa", coalesce(sum(t.total),0) AS "Cantidad"
            FROM stages s LEFT JOIN {TOTALS} t USING(stage) GROUP BY s.ord,s.label ORDER BY s.ord''',
              0, 9, 12, 9, 'barchart', 'Conteos independientes por etapa, sin vincular navegación anónima a identidad. Activación única por cuenta pública. No sumar etapas.'),
        panel(7, 'Registros nuevos por día', '''WITH days AS (
            SELECT generate_series(($__timeFrom()::timestamptz AT TIME ZONE 'UTC')::date,
                (($__timeTo()::timestamptz-interval '1 microsecond') AT TIME ZONE 'UTC')::date, interval '1 day')::date AS day)
            SELECT d.day::timestamp AT TIME ZONE 'UTC' AS time, coalesce(sum(t.total),0) AS "Registros"
            FROM days d LEFT JOIN public.funnel_daily_totals t ON t.day=d.day AND t.stage='registration'
            GROUP BY d.day ORDER BY d.day''',
              12, 9, 12, 9, 'timeseries', 'Días calendario completos en UTC que intersectan el rango; incluye días sin registros.'),
        panel(8, 'Uso por usuario · estadísticas anónimas', f'''SELECT initcap(product) AS "Producto",
            active_users AS "Activos", consultations AS "Consultas", mean_per_user AS "Media",
            median_per_user AS "Mediana", round(p95_per_user,2) AS "P95" FROM {USAGE} ORDER BY product''',
              0, 18, 16, 8, 'table', 'Verify y Guard personales. Sin filas individuales; mínimo cinco usuarios activos por producto. Una persona puede usar ambos productos: no sumar usuarios. Verify histórico se incorpora cuando su cuenta queda vinculada por una consulta.'),
        panel(9, 'Límites encontrados', f'''SELECT initcap(product) AS "Producto",
            CASE stage WHEN 'limit' THEN 'Cupo comercial' ELSE 'Seguridad' END AS "Motivo", total AS "Intentos rechazados"
            FROM {TOTALS} WHERE stage IN ('limit','security_limit') ORDER BY product,stage''',
              16, 18, 8, 8, 'table', 'Sólo intentos reales rechazados: consultar el saldo no genera eventos. Los límites de seguridad de Verify quedan separados.')
    ]
    panels[6]['targets'][0]['format'] = 'time_series'
    panels[6]['fieldConfig']['defaults']['custom']['axisLabel'] = 'Cuentas confirmadas'
    panels[6]['fieldConfig']['defaults']['decimals'] = 1
    panels[6]['fieldConfig']['defaults']['unit'] = 'none'
    panels[7]['fieldConfig']['defaults']['decimals'] = 2
    for item in panels[1:]:
        item['gridPos']['y'] += 3
        item['datasource'] = {'type': 'postgres', 'uid': 'hooklight-funnel-postgres'}
        if item['type'] == 'stat':
            item['options']['textMode'] = 'value'
    return {'uid': 'hooklight-acquisition-funnel', 'title': 'Hooklight · Embudo de adquisición',
            'tags': ['hooklight', 'adquisición', 'agregado'], 'schemaVersion': 39, 'version': 1,
            'editable': False, 'timezone': 'utc', 'refresh': '5m', 'time': {'from': 'now-30d/d', 'to': 'now'},
            'templating': {'list': []}, 'panels': panels, 'annotations': {'list': []}}


if __name__ == '__main__':
    OUTPUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
