"""Parameterized adapter of Grafana's canonical accepted-delivery cohort.

metric_queries/cohort.sql is a byte-identical packaged copy of the source at
aplicacion/grafana/queries/cohort.sql, required by the API-only Docker context.
The equality test guards packaging drift. No Grafana dashboard is rewritten.
Only population predicates and non-numerical dimensions are added here.
"""
from pathlib import Path
import re

SOURCE = Path(__file__).with_name('metric_queries').joinpath('cohort.sql')


def _replace(sql, old, new):
    if sql.count(old) != 1:
        raise RuntimeError('El contrato del cohort cambió; revise el adaptador de métricas.')
    return sql.replace(old, new, 1)


def cohort_sql():
    sql = SOURCE.read_text(encoding='utf-8').strip()
    sql = sql.replace('$__timeFrom()', '%(from_ts)s').replace('$__timeTo()', '%(to_ts)s')
    sql = re.sub(r'\$\{(\w+):sqlstring\}', lambda m: '%('+m[1]+')s', sql)
    sql = _replace(sql, 'AS age_band\n', "AS age_band,\n    COALESCE(NULLIF(trim(p.area),''),'Sin informar') AS area\n")
    sql = _replace(sql, "AND (${transport:sqlstring}='__all' OR x.transport=${transport:sqlstring})".replace('${transport:sqlstring}', '%(transport)s'),
        "AND (%(transport)s='__all' OR x.transport=%(transport)s)\n"
        "    AND (%(recipient_type)s='__all' OR d.recipient_type=%(recipient_type)s)\n"
        "    AND (%(area)s='__all' OR COALESCE(NULLIF(trim(p.area),''),'Sin informar')=%(area)s)")
    sql = sql.replace('d.site_id,d.site_name,d.site_country,d.site_province,d.locality,d.department,d.age_band,d.transport,d.cohort_sent_at',
                      'd.site_id,d.site_name,d.site_country,d.site_province,d.locality,d.department,d.age_band,d.transport,d.cohort_sent_at,d.area,d.participant_id')
    # Skip campaigns outside the requested window, retaining unknown periods as N/D.
    sql = _replace(sql, "AND (%(mode)s='__all' OR c.execution_mode=%(mode)s)",
        "AND (%(mode)s='__all' OR c.execution_mode=%(mode)s)\n"
        "    AND (c.start_date IS NULL OR (c.start_date<=b.to_ts AND "
        "COALESCE(c.results_closed_at,c.results_close_at,now())>=b.from_ts))")
    return sql


def parameters(start, end, **filters):
    result = {name: '__all' for name in ('campaign', 'organization', 'state', 'mode', 'department',
        'site', 'site_country', 'site_province', 'locality', 'transport', 'recipient_type', 'area')}
    result.update(from_ts=start, to_ts=end)
    result.update({k: str(v) for k, v in filters.items() if v is not None and v != ''})
    return result
