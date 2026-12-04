"""Real SQL tests use a disposable database, never fixtures in hooklight_app."""
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[5]
MIGRATION = ROOT / 'aplicacion/sql/schema/059_create_campaign_reaction_metrics.sql'


@pytest.fixture(scope='module')
def database():
    if os.getenv('HOOKLIGHT_REACTION_TEST_POSTGRES') != '1':
        pytest.skip('Enable disposable PostgreSQL validation explicitly')
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    config = conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])
    name = 'hooklight_qa_reaction_' + uuid4().hex[:12]
    target = make_conninfo(**{**config, 'dbname': name})
    with psycopg.connect(make_conninfo(**{**config, 'dbname': 'postgres'}), autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        try:
            with psycopg.connect(target) as conn:
                conn.execute('''CREATE TABLE campaigns(id text PRIMARY KEY, organization_id uuid NOT NULL);
                    CREATE TABLE participants(id uuid PRIMARY KEY,organization_id uuid NOT NULL,recipient_type text NOT NULL);
                    CREATE TABLE events(user_id uuid,campaign_id text,event_type text,event_time timestamp);
                    GRANT SELECT ON campaigns,participants,events TO hooklight_rls_runtime;''')
                for table in ('campaigns', 'participants'):
                    conn.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(sql.Identifier(table)))
                    conn.execute(sql.SQL("CREATE POLICY tenant ON {} FOR SELECT TO hooklight_rls_runtime USING (organization_id = NULLIF(current_setting('hooklight.organization_id',true),'')::uuid)").format(sql.Identifier(table)))
                conn.execute('''ALTER TABLE events ENABLE ROW LEVEL SECURITY;
                    CREATE POLICY tenant ON events FOR SELECT TO hooklight_rls_runtime USING
                    (EXISTS(SELECT 1 FROM campaigns c WHERE c.id=campaign_id));''')
                conn.execute(MIGRATION.read_text(encoding='utf-8'))
                conn.execute(MIGRATION.read_text(encoding='utf-8'))  # Idempotent.
            yield target
        finally:
            assert name.startswith('hooklight_qa_reaction_')
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


@pytest.fixture
def db(database):
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(database, row_factory=dict_row) as conn:
        with conn.transaction(force_rollback=True):
            conn.execute('DELETE FROM events; DELETE FROM participants; DELETE FROM campaigns')
            org = str(uuid4())
            conn.execute("INSERT INTO campaigns VALUES('test',%s)", (org,))
            yield conn, org


def add(conn, org, *, sent=0, opened=60, clicked=120, shared=False, duplicates=False):
    user = str(uuid4())
    conn.execute('INSERT INTO participants VALUES(%s,%s,%s)',
                 (user, org, 'shared_mailbox' if shared else 'individual'))
    start = datetime(2026, 10, 19, 12)
    for kind, seconds in [('click', clicked), ('sent', sent), ('open', opened)]:
        if seconds is not None:
            conn.execute("INSERT INTO events VALUES(%s,'test',%s,%s)", (user, kind, start+timedelta(seconds=seconds)))
            if duplicates:
                conn.execute("INSERT INTO events VALUES(%s,'test',%s,%s)", (user, kind, start+timedelta(seconds=seconds+10000)))
    return user


def result(conn):
    return conn.execute("SELECT * FROM campaign_reaction_metrics WHERE campaign_id='test'").fetchone()


@pytest.mark.parametrize('clickers', [0, 1, 4])
def test_minimum_sample_and_empty_campaign(db, clickers):
    conn, org = db
    for _ in range(clickers):
        add(conn, org)
    r = result(conn)
    assert r['individual_clickers'] == clickers
    assert r['median_open_to_click_seconds'] is r['first_hour_click_percent'] is None
    assert r['median_status'] == r['first_hour_status'] == 'insufficient_sample'


def test_opens_without_clicks(db):
    conn, org = db
    for _ in range(6):
        add(conn, org, clicked=None)
    assert result(conn)['individual_clickers'] == 0
    assert result(conn)['median_open_to_click_seconds'] is None


@pytest.mark.parametrize('opened', [None, 500])
def test_click_without_previous_open_infers_zero(db, opened):
    conn, org = db
    for _ in range(5):
        add(conn, org, opened=opened)
    r = result(conn)
    assert r['median_open_to_click_seconds'] == 0
    assert r['first_hour_click_percent'] == 100
    assert r['inferred_open_clickers'] == 5


@pytest.mark.parametrize('intervals, expected', [([0, 60, 120, 180, 100000], 120), ([60, 120, 180, 240, 300, 360], 210)])
def test_first_events_and_median_resist_outlier(db, intervals, expected):
    conn, org = db
    for seconds in intervals:
        add(conn, org, clicked=60+seconds, duplicates=True)
    r = result(conn)
    assert r['individual_clickers'] == len(intervals)
    assert r['median_open_to_click_seconds'] == expected


def test_first_hour_inclusive_boundary_and_earliest_send(db):
    conn, org = db
    for seconds in (0, 3599, 3600, 3601, 7200):
        add(conn, org, opened=None, clicked=seconds, duplicates=True)
    assert result(conn)['first_hour_click_percent'] == 60


@pytest.mark.parametrize('sent', [None, 121])
def test_missing_or_reversed_send_never_invents_first_hour(db, sent):
    conn, org = db
    for _ in range(4):
        add(conn, org)
    add(conn, org, sent=sent)
    r = result(conn)
    assert r['median_open_to_click_seconds'] == 60
    assert r['first_hour_click_percent'] is None
    assert r['clickers_with_valid_send'] == 4
    assert r['first_hour_status'] == 'insufficient_timestamps'


def test_shared_anonymous_and_foreign_events_do_not_unlock_sample(db):
    conn, org = db
    for _ in range(4):
        add(conn, org)
    for _ in range(8):
        add(conn, org, shared=True)
    add(conn, str(uuid4()))  # Inconsistent organization link excluded.
    conn.execute("INSERT INTO events VALUES(NULL,'test','click',now())")
    r = result(conn)
    assert r['individual_clickers'] == 4
    assert r['median_open_to_click_seconds'] is None


def test_invoker_privacy_tenants_and_timezone(db):
    conn, org = db
    private_user = add(conn, org)
    for _ in range(4):
        add(conn, org)
    before = result(conn)
    conn.execute("SET LOCAL TIME ZONE 'America/Argentina/Buenos_Aires'")
    assert result(conn) == before
    assert private_user not in json.dumps(before, default=str)
    assert not {'user_id', 'email', 'participant_id', 'first_click', 'first_open'} & before.keys()
    options = conn.execute("SELECT reloptions FROM pg_class WHERE oid='campaign_reaction_metrics'::regclass").fetchone()
    assert options['reloptions'] == ['security_invoker=true']
    role = conn.execute("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()
    assert not role['rolsuper'] and not role['rolbypassrls']
    conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
    for tenant in ('', str(uuid4())):
        conn.execute("SELECT set_config('hooklight.organization_id',%s,true)", (tenant,))
        assert conn.execute('SELECT * FROM campaign_reaction_metrics').fetchall() == []
    conn.execute("SELECT set_config('hooklight.organization_id',%s,true)", (org,))
    assert result(conn) == before


@pytest.mark.parametrize('available', [False, True])
def test_api_reads_campaign_aggregate_without_recalculating_or_pii(monkeypatch, available):
    from app.auth import AuthPrincipal
    from app import campaign_metrics as cm
    actor = AuthPrincipal(str(uuid4()), 'fixture@example.test', str(uuid4()), 'Fixture', 'analyst', False)
    reaction = dict(individual_clickers=5 if available else 4, inferred_open_clickers=0,
                    clickers_with_valid_send=5 if available else 4, minimum_clickers=5,
                    median_open_to_click_seconds=Decimal('60') if available else None,
                    first_hour_click_percent=Decimal('80') if available else None,
                    median_status='available' if available else 'insufficient_sample',
                    first_hour_status='available' if available else 'insufficient_sample')
    def rows(cursor, statement, scope):
        assert scope == ('test', actor.organization_id)
        if 'FROM campaigns WHERE' in statement:
            return [dict(id='test', name='Fixture', start_date=None, end_date=None, observed_until=None)]
        if 'FROM campaign_reaction_metrics' in statement:
            return [reaction.copy()]
        return []
    monkeypatch.setattr(cm, '_rows', rows)
    monkeypatch.setattr('app.research_reporting.report_references', lambda *_: [])
    r = cm.load_metrics(None, actor, 'test')['reaction_time']
    assert r['event_scope'] == 'all_recorded_events' and r['scope'] == 'campaign'
    assert r['median_open_to_click_seconds'] == (60.0 if available else None)
    assert r['first_hour_click_percent'] == (80.0 if available else None)
    assert actor.email not in json.dumps(r)


def report_data(reaction):
    from app.final_report import CampaignFinalReportData
    now = datetime(2026, 10, 19, 12, tzinfo=timezone.utc)
    return CampaignFinalReportData('synthetic-reaction', 'Muestra sintetica', 'Organizacion de prueba',
        now-timedelta(days=7), now-timedelta(days=4), now-timedelta(days=1), now,
        10, 10, 10, 0, 8, 8, 6, 6, metrics={'reaction_time': reaction})


@pytest.mark.parametrize('available', [True, False])
def test_pdf_values_and_insufficient_sample(available, monkeypatch):
    from app.final_report import build_campaign_final_report_pdf
    from pypdf import PdfReader
    reaction = dict(individual_clickers=5 if available else 4,
                    median_open_to_click_seconds=120.0 if available else None,
                    first_hour_click_percent=60.0 if available else None,
                    median_status='available' if available else 'insufficient_sample',
                    first_hour_status='available' if available else 'insufficient_sample')
    pdf = build_campaign_final_report_pdf(report_data(reaction))
    text = ' '.join(' '.join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages).split())
    # CSS text-transform uppercases headings in the actual PDF.
    normalized = text.casefold()
    if available:
        assert 'tiempo de reacción' in normalized and '2 minutos' in text and '60%' in text
        assert 'si la apertura se infiere del click, el intervalo es 0 s' in normalized
    else:
        assert 'tiempo de reacción' in normalized and 'muestra insuficiente' in normalized
        assert 'al menos cinco personas' in text
        reaction_text=normalized.split('tiempo de reacción',1)[1].split('qué comparar',1)[0]
        assert '2 minutos' not in reaction_text and '60%' not in reaction_text
        assert '60%' in text  # The independent campaign click rate stays visible.


def test_grafana_uses_campaign_view_and_keeps_null_values():
    dashboard = json.loads((ROOT / 'aplicacion/grafana/dashboards/Hooklight-Dashboard.json').read_text(encoding='utf-8'))
    panel = next(p for p in dashboard['panels'] if p['id'] == 31)
    query = panel['targets'][0]['rawSql']
    assert 'JOIN campaign_reaction_metrics r ON (c.organization_id,c.id)=(r.organization_id,r.campaign_id)' in query
    assert 'Muestra insuficiente' in query
    projection = query.rpartition('\nSELECT ')[2]
    assert projection.startswith("concat_ws(' · ', c.organization_name, c.name) AS \"Campaña\"")
    assert 'r.median_open_to_click_seconds AS' in projection
    assert 'r.first_hour_click_percent AS' in projection
    assert 'COALESCE(' not in projection and '$__timeFilter' not in query
    assert 'user_id' not in query and 'percentile_cont' not in query
