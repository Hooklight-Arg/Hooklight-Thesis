"""SQL regression fixtures use only VALUES/SELECT, even against the LOCAL server.

Set HOOKLIGHT_GRAFANA_SQL_TESTS=1 to run the actual generated SQL through the
existing LOCAL container. No CREATE/INSERT/UPDATE, migrations, mail or workers.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location('build_dashboard', ROOT/'project/grafana/build_dashboard.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def render(sql, *, start='2026-10-01T00:00:00Z', end='2026-11-01T00:00:00Z', **variables):
    sql = sql.replace('$__timeFrom()', "'"+start+"'").replace('$__timeTo()', "'"+end+"'")
    return re.sub(r'\$\{(\w+):sqlstring\}', lambda m: "'"+variables.get(m[1], '__all').replace("'", "''")+"'", sql)


def execute_sql(sql):
    code = "import os,json,psycopg\nfrom psycopg.rows import dict_row\nsql="+repr(sql)+"\nwith psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:\n c.read_only=True\n print(json.dumps(c.execute(sql).fetchall(),default=str))"
    run = subprocess.run(['docker','compose','exec','-T','hooklight-ai','python','-'],
                         input=code, text=True, encoding='utf-8', capture_output=True, cwd=ROOT)
    assert run.returncode==0,run.stderr
    return json.loads(run.stdout)


FIXTURES = '''
campaigns AS (
 SELECT 'fixture-campaign'::text AS id,'Fixture'::text AS name,'completed'::text AS status,
 '00000000-0000-0000-0000-000000000001'::uuid AS organization_id,
 '2026-10-01T00:00:00Z'::timestamptz AS start_date,'2026-10-31T23:00:00Z'::timestamptz AS results_closed_at,
 NULL::timestamptz AS results_close_at,'local_safe'::text AS execution_mode
), organizations AS (
 SELECT '00000000-0000-0000-0000-000000000001'::uuid AS id,'Org fixture'::text AS name
), participants AS (
 SELECT '00000000-0000-0000-0000-000000000001'::uuid AS organization_id,v.id::uuid AS id,
 v.department::text AS department,'26-35'::text AS age_range FROM (VALUES
 ('00000000-0000-0000-0000-000000000011','Capital'),
 ('00000000-0000-0000-0000-000000000012','Otra')) v(id,department)
), campaign_delivery_attribution AS (
 SELECT '00000000-0000-0000-0000-000000000001'::uuid AS organization_id,'fixture-campaign'::text AS campaign_id,
 v.delivery::uuid AS delivery_id,v.participant::uuid AS participant_id,v.address::text AS recipient_key,
 v.kind::text AS recipient_type,v.at::timestamptz AS sent_at
 FROM (VALUES
 ('00000000-0000-0000-0000-000000000021','00000000-0000-0000-0000-000000000011','a@example.test','individual','2026-10-01T10:00:00Z'),
 ('00000000-0000-0000-0000-000000000022','00000000-0000-0000-0000-000000000011','a@example.test','individual','2026-10-02T10:00:00Z'),
 ('00000000-0000-0000-0000-000000000023','00000000-0000-0000-0000-000000000012','shared@example.test','shared_mailbox','2026-10-02T10:00:00Z')
 ) v(delivery,participant,address,kind,at)
), campaign_deliveries AS (
 SELECT d.organization_id,d.campaign_id,d.delivery_id AS id,'mailpit'::text AS transport,
 jsonb_build_object('id',d.participant_id,'name','Sede fixture','country','Argentina','province','Mendoza','department',p.department,'locality','Localidad fixture') AS site_snapshot
 FROM campaign_delivery_attribution d JOIN participants p ON p.id=d.participant_id
), campaign_event_attribution AS (
 SELECT '00000000-0000-0000-0000-000000000001'::uuid AS organization_id,'fixture-campaign'::text AS campaign_id,
 v.delivery::uuid AS delivery_id,v.kind::text AS event_type,v.at::timestamptz AS event_at
 FROM (VALUES
 ('00000000-0000-0000-0000-000000000021','click','2026-10-02T10:01:00Z'),
 ('00000000-0000-0000-0000-000000000021','click','2026-10-02T10:02:00Z'),
 ('00000000-0000-0000-0000-000000000023','open','2026-10-02T10:01:00Z')
 ) v(delivery,kind,at)
),
'''


def fixture_sql(suffix, **params):
    sql = render(builder.COHORT+'\n'+suffix, **params)
    return 'WITH '+FIXTURES+sql.split('WITH ',1)[1]


def test_dashboard_has_historical_scope_and_explicit_filter_contract():
    d = builder.build()
    assert d['time']['from'] == 'now-90d'
    assert any('from=${full_from:raw}' in link['url'] for link in d['links'])
    vs = {v['name']:v for v in d['templating']['list']}
    assert {'state','organization','mode','transport','campaign','department','country','browser'} <= vs.keys()
    assert all(v['includeAll'] and v['allValue']=="'__all'" for k,v in vs.items() if k!='full_from')
    panels = {p['id']:p for p in d['panels']}
    assert 'MAX(week)' not in panels[19]['targets'][0]['rawSql']
    assert 'LIMIT' not in panels[21]['targets'][0]['rawSql']
    assert 'CROSS JOIN (VALUES' in panels[21]['targets'][0]['rawSql']
    assert '${country:' not in panels[13]['targets'][0]['rawSql']
    assert '${browser:' not in panels[13]['targets'][0]['rawSql']
    assert '${country:' in panels[8]['targets'][0]['rawSql']
    assert builder.RISK in panels[20]['targets'][0]['rawSql']
    assert all(p['fieldConfig']['defaults']['noValue']=='N/D' for p in panels.values() if 'targets' in p)


@pytest.mark.skipif(os.getenv('HOOKLIGHT_GRAFANA_SQL_TESTS')!='1',reason='Opt-in read-only LOCAL SQL')
class TestActualSQL:
    def test_click_is_subset_of_open_and_does_not_replace_pixel_metric(self):
        rows=execute_sql(fixture_sql('SELECT * FROM counts ORDER BY recipient_type'))
        individual, shared=rows
        assert (individual['envios'],individual['n'],individual['aperturas'],individual['clics'])==(2,1,1,1)
        assert (shared['envios'],shared['n'],shared['aperturas'],shared['clics'])==(1,1,1,0)
        assert individual['inferidas']==1

    def test_same_person_other_delivery_does_not_supply_in_range_click(self):
        rows=execute_sql(fixture_sql('SELECT * FROM rates ORDER BY recipient_type',start='2026-10-02T00:00:00Z'))
        # Individual click belongs to the delivery sent before the range, not to
        # that recipient's second delivery. Old independent totals could show 200%.
        assert rows[0]['n']==1 and rows[0]['clics']==0 and rows[0]['aperturas']==0
        assert float(rows[0]['tasa_clic'])==0

    def test_open_without_click_stays_separate(self):
        row=execute_sql(fixture_sql("SELECT * FROM rates WHERE recipient_type='shared_mailbox'"))[0]
        assert row['aperturas']==1 and row['clics']==0
        assert float(row['tasa_apertura'])==100 and float(row['tasa_clic'])==0

    def test_no_denominator_is_null_not_zero(self):
        rows=execute_sql(fixture_sql("SELECT (SELECT tasa_clic FROM rates LIMIT 1) AS value",start='2026-10-20T00:00:00Z'))
        assert rows==[{'value':None}]

    def test_department_filters_before_population(self):
        rows=execute_sql(fixture_sql('SELECT * FROM rates',department='Capital'))
        assert len(rows)==1 and rows[0]['recipient_type']=='individual'

    def test_transport_filters_population_and_empty_result(self):
        assert execute_sql(fixture_sql('SELECT * FROM counts',transport='mailgun'))==[]

    def test_uncounted_clicks_cannot_exceed_population(self):
        for params in [{},{'start':'2026-10-02T10:00:30Z'},{'start':'2026-10-02T00:00:00Z'}]:
            for row in execute_sql(fixture_sql('SELECT * FROM rates',**params)):
                assert 0<=row['clics']<=row['aperturas']<=row['n']
                assert row['tasa_clic'] is None or 0<=float(row['tasa_clic'])<=100

    def test_same_recipient_in_two_campaigns_is_two_participations(self):
        sql=fixture_sql('SELECT campaign_id,n,clics FROM counts ORDER BY campaign_id,recipient_type')
        # Duplicate the campaign and its evidence, reusing recipient identities.
        for relation in ['campaigns','campaign_delivery_attribution','campaign_event_attribution']:
            sql=sql.replace(relation+' AS (','seed_'+relation+' AS (',1)
        sql=sql.replace('), organizations AS (',"), campaigns AS (SELECT * FROM seed_campaigns UNION ALL SELECT 'second-campaign',name,status,organization_id,start_date,results_closed_at,results_close_at,execution_mode FROM seed_campaigns), organizations AS (",1)
        sql=sql.replace('), campaign_deliveries AS (',"), campaign_delivery_attribution AS (SELECT * FROM seed_campaign_delivery_attribution UNION ALL SELECT organization_id,'second-campaign',delivery_id,participant_id,recipient_key,recipient_type,sent_at FROM seed_campaign_delivery_attribution), campaign_deliveries AS (",1)
        # The actual SQL starts immediately after the fixture CTEs.
        sql=sql.replace('),\nbounds AS (',"), campaign_event_attribution AS (SELECT * FROM seed_campaign_event_attribution UNION ALL SELECT organization_id,'second-campaign',delivery_id,event_type,event_at FROM seed_campaign_event_attribution),\nbounds AS (",1)
        rows=execute_sql(sql)
        assert len(rows)==4 and sum(r['n'] for r in rows)==4 and sum(r['clics'] for r in rows)==2

    def test_risk_uses_report_formula_and_excludes_invalid_population(self):
        source="WITH human_risk_score AS (SELECT * FROM (VALUES ('org','campaign','media',1,1,0),('org','campaign','media',1,1,1),('org','invalid','alta',0,1,1)) v(organization_id,campaign_id,difficulty,sent_users,open_users,click_users)) "
        rows=execute_sql(source+builder.RISK)
        by_id={r['campaign_id']:r['hooklight_risk_score'] for r in rows}
        assert by_id=={'campaign':63,'invalid':None}

    def test_secondary_cap_keeps_inconsistency_visible(self):
        # Exercise the real rates CTE with anomalous counts, without writing data.
        cte=builder.COHORT.split('), rates AS (',1)[1]
        sql="WITH counts AS (SELECT 1 AS n,2 AS clics,1 AS aperturas,0 AS sin_identidad), rates AS ("+cte+' SELECT * FROM rates'
        row=execute_sql(sql)[0]
        assert float(row['tasa_clic'])==100 and row['inconsistencia'] is True
