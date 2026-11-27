"""Only an explicitly named disposable native or Compose QA database is accepted."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict
import pytest

from app import funnel_metrics

START, END = '2026-01-01T00:00:00Z', '2026-02-01T00:00:00Z'


@pytest.fixture()
def db():
    dsn = os.getenv('HOOKLIGHT_FUNNEL_TEST_DSN')
    if not dsn:
        pytest.skip('Requiere hooklight_embudo_qa aislada con migración 109.')
    config = conninfo_to_dict(dsn)
    assert config['dbname'] == 'hooklight_embudo_qa'
    assert config['host'] in {'127.0.0.1', 'localhost', 'embudo-base'}
    with psycopg.connect(dsn) as c:
        yield c
        c.rollback()


def person(c, *, at='2026-01-03T10:00:00Z'):
    user, subscriber = uuid4(), uuid4()
    email = f'{user}@example.test'
    c.execute('''INSERT INTO app_users(id,oidc_issuer,email,created_at)
        VALUES (%s,'hooklight-self-service-email',%s,%s)''', (user, email, at))
    c.execute("INSERT INTO entitlement_subscribers(id,kind,user_id,plan_code) VALUES (%s,'person',%s,'free')",
              (subscriber, user))
    return user, subscriber, email


def lead(c, email, at, need='plus'):
    c.execute('''INSERT INTO public_contact_leads(id,name,email,need,message,privacy_accepted,created_at,delivery_status)
        VALUES (%s,'Persona sintética',%s,%s,'Consulta comercial sintética',true,%s,'failed')''',
              (uuid4(), email, need, at))


def test_cohort_deduplicates_and_respects_order_period_and_privacy(db):
    _, _, email = person(db)
    lead(db, email.upper(), '2026-01-04T00:00:00Z')
    lead(db, email, '2026-01-05T00:00:00Z')
    _, _, before = person(db)
    lead(db, before, '2026-01-01T00:00:00Z')
    _, _, later = person(db)
    lead(db, later, END)
    _, _, privacy = person(db)
    lead(db, privacy, '2026-01-04T00:00:00Z', 'privacy')
    _, _, outside = person(db, at='2025-12-20T00:00:00Z')
    lead(db, outside, '2026-01-04T00:00:00Z')
    lead(db, 'anonymous@example.test', '2026-01-04T00:00:00Z')
    assert db.execute('SELECT * FROM hooklight_funnel_conversion(%s,%s)', (START, END)).fetchone() == (4, 1, 25)
    assert db.execute('SELECT * FROM hooklight_funnel_conversion(%s,%s)', (END, END)).fetchone() == (0, 0, None)


def test_usage_suppresses_small_groups_and_activation_is_once_across_products(db):
    for i in range(5):
        user, subscriber, _ = person(db)
        for _ in range(i+1):
            db.execute('''INSERT INTO personal_guard_analyses(id,subscriber_id,content_hash,risk_level,risk_score,created_at)
                VALUES (%s,%s,%s,'Bajo',1,'2026-01-04')''', (uuid4(), subscriber, 'a'*64))
        if i==3:
            assert db.execute('SELECT * FROM hooklight_funnel_usage(%s,%s)', (START, END)).fetchall() == []
        if i==0:
            db.execute("INSERT INTO verify_accounts(visitor_hash,audience,subscriber_id) VALUES (%s,'account',%s)",
                       ('b'*64, subscriber))
            db.execute('''INSERT INTO verify_consultations(id,visitor_hash,consultation_type,risk_level,risk_score,content_hash,created_at)
                VALUES (%s,%s,'link','Bajo',1,%s,'2026-01-05')''', (uuid4(), 'b'*64, 'c'*64))
    usage = db.execute('SELECT * FROM hooklight_funnel_usage(%s,%s)', (START, END)).fetchall()
    assert len(usage)==1 and usage[0][:5]==('guard', 5, 15, 3, 3)
    assert float(usage[0][5]) == pytest.approx(4.8)
    assert db.execute("SELECT total FROM hooklight_funnel_totals(%s,%s) WHERE stage='activation'", (START, END)).fetchone()==(5,)


def test_legacy_unknown_is_not_reported_as_anonymous(db):
    for index, audience in enumerate(['legacy', 'anonymous']):
        visitor = str(index)*64
        db.execute('INSERT INTO verify_accounts(visitor_hash,audience) VALUES (%s,%s)', (visitor, audience))
        db.execute('''INSERT INTO verify_consultations(id,visitor_hash,consultation_type,risk_level,risk_score,content_hash,created_at)
            VALUES (%s,%s,'link','Bajo',1,%s,'2026-01-05')''', (uuid4(), visitor, 'd'*64))
    assert db.execute("SELECT total FROM hooklight_funnel_totals(%s,%s) WHERE stage='anonymous_trial'", (START, END)).fetchone()==(1,)


def test_reader_can_query_only_aggregate_interfaces(db):
    db.execute('SET LOCAL ROLE hooklight_funnel_reader')
    assert db.execute('SELECT * FROM hooklight_funnel_conversion(%s,%s)', (START, END)).fetchone()==(0, 0, None)
    db.execute('SELECT * FROM funnel_daily_totals').fetchall()
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute('SELECT * FROM app_users')


def test_parallel_counts_are_atomic_and_survive_outer_rollback(db, monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', os.environ['HOOKLIGHT_FUNNEL_TEST_DSN'])
    before = db.execute("SELECT coalesce(sum(total),0) FROM funnel_counters WHERE event='limit' AND product='verify'").fetchone()[0]
    db.rollback()
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(lambda _: funnel_metrics.record_counter('limit', 'verify'), range(16)))
    db.rollback()
    after = db.execute("SELECT sum(total) FROM funnel_counters WHERE event='limit' AND product='verify'").fetchone()[0]
    assert after-before==16


