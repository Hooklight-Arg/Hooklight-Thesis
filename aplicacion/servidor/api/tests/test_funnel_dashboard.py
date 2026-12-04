import importlib.util
import json
from pathlib import Path
import sys
import pytest
from test_funnel_postgres import db, START, END


ROOT = Path(__file__).resolve().parents[4]
GRAFANA = ROOT / 'aplicacion/grafana'
sys.path.insert(0, str(GRAFANA))
spec = importlib.util.spec_from_file_location('build_funnel_dashboard', GRAFANA/'build_funnel_dashboard.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def test_provisioned_dashboard_is_reproducible_and_aggregate_only():
    dashboard = builder.build()
    assert json.loads(builder.OUTPUT.read_text(encoding='utf-8')) == dashboard
    assert dashboard['uid']=='hooklight-acquisition-funnel'
    assert dashboard['timezone']=='America/Argentina/Buenos_Aires'
    sql = '\n'.join(t['rawSql'] for p in dashboard['panels'] for t in p.get('targets', []))
    assert all(source not in sql for source in ('app_users', 'public_contact_leads', 'personal_guard_analyses', 'visitor_hash', 'user_id'))
    assert 'hooklight_funnel_journey' in sql and 'hooklight_funnel_usage_simple' in sql
    assert 'sin vínculo' in dashboard['panels'][0]['options']['content']
    visible=' '.join(p.get('title','')+' '+p.get('description','')+' '+p.get('options',{}).get('content','')
                     for p in dashboard['panels']).lower()
    assert not any(word in visible for word in ('lead','cohorte','p95','mediana','activación','utc'))
    assert all('hooklight_funnel_trends' in p['targets'][0]['rawSql'] for p in dashboard['panels'] if p['type']=='stat')
    funnel=next(p for p in dashboard['panels'] if p['id']==6)
    assert funnel['options']['stacking']=='normal' and 'lost_persons' in funnel['targets'][0]['rawSql']
    assert dashboard['timepicker']['hidden'] is False
    assert dashboard['templating']['list'][0]['name']=='product'
    assert max(p['gridPos']['y']+p['gridPos']['h'] for p in dashboard['panels'])<=25


@pytest.mark.parametrize('product',['all','verify','guard'])
def test_all_dashboard_queries_run_with_restricted_reader(db,product):
    db.execute('SET LOCAL ROLE hooklight_funnel_reader')
    for panel in builder.build()['panels']:
        for target in panel.get('targets', []):
            sql = target['rawSql'].replace('$__timeFrom()', f"'{START}'").replace('$__timeTo()', f"'{END}'")
            sql = sql.replace('${product:sqlstring}', f"'{product}'")
            db.execute(sql).fetchall()
