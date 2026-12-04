from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.canonical_reads import read_cursor
from app.main import app
from app.metric_cohort import SOURCE, cohort_sql, parameters
from app.operator_metrics import bounds, facets, load_dashboard, rates, sum_rates
from app.operator_repository import OperatorRepositoryError

NOW = datetime(2026, 10, 21, 12, tzinfo=timezone.utc)


def test_unequal_populations_recalculate_from_counts_never_average_percentages():
    result = sum_rates([rates(1, 1, 1), rates(99, 10, 0)])
    assert (result['sent'], result['opened'], result['clicked']) == (100, 11, 1)
    assert result['click_percent'] == 1
    assert result['open_percent'] == 11
    assert result['effectiveness_percent'] == 9.09
    assert rates()['click_percent'] is None
    assert rates()['effectiveness_percent'] is None
    assert rates(3, 0, 0)['click_percent'] == 0
    assert rates(3, 0, 0)['effectiveness_percent'] is None


def test_packaged_cohort_is_exact_canonical_grafana_source():
    root = Path(__file__).resolve().parents[4]
    assert SOURCE.read_bytes() == (root / 'aplicacion/grafana/queries/cohort.sql').read_bytes()
    sql = cohort_sql()
    assert '${' not in sql and '$__' not in sql
    assert "trim(p.area)" in sql
    malicious = "x' OR true; --"
    assert malicious not in sql
    assert parameters(NOW, NOW, area=malicious)['area'] == malicious


def test_inclusive_bounds_default_90_days_full_and_invalid_timezone():
    assert bounds(now=NOW) == (NOW-timedelta(days=90), NOW)
    assert bounds('full', now=NOW)[0].year == 1970
    assert bounds(end=NOW+timedelta(days=2), now=NOW)[1] == NOW
    with pytest.raises(OperatorRepositoryError):
        bounds(start=NOW+timedelta(seconds=1), now=NOW)
    with pytest.raises(OperatorRepositoryError):
        bounds(start=NOW.replace(tzinfo=None), now=NOW)


def test_facets_ignore_self_keep_real_options_and_scope_other_facets():
    dims = [dict(organization_id='a', organization_name='A', site_id=s, site_name=s,
                 campaign_id='c', campaign_name='Campaña', area=area, recipient_type='individual')
            for s, area in [('north', 'Finanzas'), ('south', 'Operaciones')]]
    choices = facets(dims, [{'id':'a', 'name':'A'}], {'site_id':'north'})
    assert choices['site_id']['visible'] is True
    assert len(choices['site_id']['items']) == 2
    assert choices['area']['visible'] is False
    assert choices['area']['items'][0]['label'] == 'Finanzas'
    assert choices['organization_id']['visible'] is False
    assert choices['campaign_id']['visible'] is False
    assert choices['recipient_type']['visible'] is False


def test_tenant_cannot_choose_another_organization_before_any_database_access():
    principal = AuthPrincipal(str(uuid4()), 'test@example.test', str(uuid4()), 'A', 'analyst', False)
    with pytest.raises(OperatorRepositoryError) as exc:
        load_dashboard(principal, organization_id=str(uuid4()))
    assert exc.value.status_code == 403


@pytest.mark.parametrize('role,kind', [('analyst','user'),('campaign_manager','user'),('platform_admin','technical')])
def test_global_read_requires_human_platform_authority(role, kind):
    principal = AuthPrincipal(str(uuid4()), 'test@example.test', str(uuid4()), 'A', role, False, kind)
    with pytest.raises(OperatorRepositoryError) as exc:
        with read_cursor(principal, 'global'):
            pytest.fail('Unauthorized global cursor yielded')
    assert exc.value.status_code == 403


def test_authenticated_api_validation_no_store_and_revocation(monkeypatch):
    client = TestClient(app)
    assert client.get('/v1/operator/metrics').status_code == 401
    membership = Membership(str(uuid4()), 'test@example.test', str(uuid4()), 'A', 'analyst', False)
    headers = {'Authorization':'Bearer '+issue_access_token(membership)}
    seen = []
    monkeypatch.setattr('app.operator_metrics.load_dashboard', lambda p, **kw: seen.append(kw) or {'totals':rates()})
    response = client.get('/v1/operator/metrics?period=full', headers=headers)
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.json()['totals']['click_percent'] is None
    assert seen[0]['period'] == 'full'
    for query in ['site_id=forged', 'organization_id=forged', 'recipient_type=person',
                  'period=custom', 'period=invalid']:
        assert client.get('/v1/operator/metrics?'+query, headers=headers).status_code == 422
    monkeypatch.setattr('app.auth.resolve_session_membership', lambda p: None)
    assert client.get('/v1/operator/metrics', headers=headers).status_code == 401


@pytest.mark.skipif(os.getenv('HOOKLIGHT_GRAFANA_SQL_TESTS') != '1', reason='Opt-in read-only LOCAL SQL')
@pytest.mark.parametrize('extra,expected', [({}, (2,2,1)), ({'area':'Capital'}, (1,1,1)),
    ({'recipient_type':'shared_mailbox'}, (1,1,0)), ({'area':'Otra'}, (1,1,0)),
    ({'area':'not present'}, (0,0,0)), ({'from_ts':'2026-10-02T00:00:00Z'}, (2,1,0))])
def test_actual_cohort_sql_population_filters_union_dedup_and_zero(extra, expected):
    from test_grafana_dashboard import FIXTURES, execute_sql
    from app.operator_metrics import aggregate_sql
    source = FIXTURES.replace("v.department::text AS department,", "v.department::text AS department,v.department::text AS area,")
    params = parameters('2026-10-01T00:00:00Z', '2026-11-01T00:00:00Z')
    params.update(extra)
    sql = re.sub(r'%\((\w+)\)s', lambda m: "'"+str(params[m[1]]).replace("'", "''")+"'", aggregate_sql())
    sql = 'WITH '+source+sql.split('WITH ',1)[1]
    rows = execute_sql(sql)
    total = next(r for r in rows if r['kind'] == 'total')
    assert tuple(total[k] for k in ('sent','opened','clicked')) == expected
    if not extra:
        sites = [r for r in rows if r['kind'] == 'site']
        assert len(sites) == 2
        assert sum(s['sent'] for s in sites) == total['sent']
        assert sorted((s['sent'], s['clicked']) for s in sites) == [(1,0),(1,1)]
