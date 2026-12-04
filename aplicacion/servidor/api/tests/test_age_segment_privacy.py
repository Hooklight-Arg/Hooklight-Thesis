"""Age aggregates must enforce the same threshold and subtraction protection as areas."""
from app.client_report import report_context
from app.report_privacy import SMALL_AREA_LABEL, COMPLEMENTARY_AREA_LABEL
from datetime import datetime, timezone


def test_age_groups_below_five_and_complement_are_redacted_before_rendering():
    now = datetime.now(timezone.utc)
    result = report_context('Demo', now, now, now, {'age_segments': [
        dict(label='18-25', sent_users=4, click_users=1),
        dict(label='26-35', sent_users=5, click_users=2),
        dict(label='36-45', sent_users=7, click_users=3)]})
    group = next(g for g in result['segments'] if g['title'] == 'Por rango de edad')
    assert [r['label'] for r in group['rows']] == ['36-45']
    assert group['unavailable'] == [dict(label='18-25', unavailable_reason=SMALL_AREA_LABEL),
                                   dict(label='26-35', unavailable_reason=COMPLEMENTARY_AREA_LABEL)]


def test_exactly_five_people_remain_publishable_without_a_hidden_group():
    now = datetime.now(timezone.utc)
    result = report_context('Demo', now, now, now, {'age_segments': [
        dict(label='18-25', sent_users=5, click_users=1)]})
    group = next(g for g in result['segments'] if g['title'] == 'Por rango de edad')
    assert group['rows'][0]['n'] == 5
    assert group['unavailable'] == []


def test_dashboard_api_hides_all_counts_and_rates_for_small_age_and_complement():
    from app.operator_metrics import private_segments, rates
    rows = private_segments([dict(name='18-25', **rates(4, 3, 1)),
                             dict(name='26-35', **rates(5, 4, 2)),
                             dict(name='36-45', **rates(7, 5, 3))])
    assert rows[0]['unavailable_reason'] == SMALL_AREA_LABEL
    assert rows[1]['unavailable_reason'] == COMPLEMENTARY_AREA_LABEL
    assert all(rows[i][key] is None for i in (0, 1) for key in
               ('sent', 'opened', 'clicked', 'open_percent', 'click_percent', 'effectiveness_percent'))
    assert rows[2]['sent'] == 7


def test_repeated_exposures_do_not_turn_four_people_into_a_publishable_age_group():
    from app.operator_metrics import private_segments, rates
    rows = private_segments([dict(name='18-25', people=4, **rates(8, 6, 2))])
    assert rows[0]['unavailable_reason'] == SMALL_AREA_LABEL
    assert rows[0]['sent'] is None and rows[0]['click_percent'] is None


def test_grafana_sql_redacts_four_people_and_the_five_person_complement(monkeypatch):
    import os
    import pytest
    if os.getenv('HOOKLIGHT_GRAFANA_SQL_TESTS') != '1':
        pytest.skip('Requiere el PostgreSQL descartable de la suite de Grafana.')
    from test_grafana_dashboard import builder, execute_sql
    cohort = """WITH flags AS (
      SELECT CASE WHEN i<=4 THEN '18-25' WHEN i<=9 THEN '26-35' ELSE '36-45' END AS age_band,
        'individual'::text AS recipient_type,i::text AS recipient_key,'fixture'::text AS campaign_id,
        true AS opened,(i%2=0) AS clicked FROM generate_series(1,15) i
    )"""
    monkeypatch.setattr(builder, 'COHORT', cohort)
    rows = execute_sql(builder.grouped('age_band', 'Edad', privacy=True))
    assert rows[0]['Con envío'] is None and rows[0]['Tasa de clic (%)'] is None
    assert rows[1]['Con envío'] is None and rows[1]['Tasa de clic (%)'] is None
    assert rows[2]['Con envío'] == 6
