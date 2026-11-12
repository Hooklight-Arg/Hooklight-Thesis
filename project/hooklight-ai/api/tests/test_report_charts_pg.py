"""Exercise the new first-click SQL only against an explicitly disposable server."""
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.report_charts import load_click_timeline

START = datetime(2026,10,20,12)
CLOSE = datetime(2026,10,23,12,tzinfo=timezone.utc)


@pytest.fixture
def db():
    if os.getenv('HOOKLIGHT_REPORT_TEST_POSTGRES')!='1':
        pytest.skip('Requires an explicitly disposable PostgreSQL server')
    import psycopg
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        with conn.transaction(force_rollback=True):
            conn.execute('''CREATE TEMP TABLE campaigns(id text,organization_id uuid);
                CREATE TEMP TABLE participants(id uuid,organization_id uuid,recipient_type text);
                CREATE TEMP TABLE events(campaign_id text,user_id uuid,event_type text,event_time timestamp)''')
            org=str(uuid4())
            conn.execute("INSERT INTO campaigns VALUES('curve',%s)",(org,))
            yield conn,org


def add(conn, org, seconds, *, sent=0, shared=False, duplicate=False):
    person=str(uuid4())
    conn.execute('INSERT INTO participants VALUES(%s,%s,%s)',(person,org,'shared_mailbox' if shared else 'individual'))
    if sent is not None:
        conn.execute("INSERT INTO events VALUES('curve',%s,'sent',%s)",(person,START+timedelta(seconds=sent)))
    conn.execute("INSERT INTO events VALUES('curve',%s,'click',%s)",(person,START+timedelta(seconds=seconds) if seconds is not None else None))
    if duplicate:
        conn.execute("INSERT INTO events VALUES('curve',%s,'click',%s)",(person,START+timedelta(hours=3)))


def read(conn, org, close=CLOSE):
    with conn.cursor() as cursor:
        return load_click_timeline(cursor,SimpleNamespace(organization_id=org),'curve',close)


def test_curve_deduplicates_first_clicks_includes_minute_60_and_excludes_shared_and_other_tenants(db):
    conn,org=db
    for seconds in [30,600,3600,3601,7200]:
        add(conn,org,seconds,duplicate=True)
    add(conn,org,0,shared=True)
    add(conn,str(uuid4()),0)
    result=read(conn,org)
    assert result == (dict(hours=0.,cumulative=0,clickers=5),dict(hours=1.,cumulative=3,clickers=5),dict(hours=2.,cumulative=5,clickers=5))
    assert read(conn,str(uuid4()))==()
    assert all(set(row)=={'hours','cumulative','clickers'} for row in result)


@pytest.mark.parametrize('n',[0,1,4])
def test_curve_is_omitted_below_five(db,n):
    conn,org=db
    for _ in range(n):add(conn,org,60)
    assert read(conn,org)==()


@pytest.mark.parametrize('sent,click',[(None,60),(120,60),(0,None)])
def test_missing_or_inverted_time_omits_whole_curve(db,sent,click):
    conn,org=db
    for _ in range(5):add(conn,org,60)
    add(conn,org,click,sent=sent)
    assert read(conn,org)==()


def test_curve_stops_at_the_results_close_and_accepts_zero_time(db):
    conn,org=db
    for seconds in [0,60,90,100,7200]:add(conn,org,seconds)
    assert read(conn,org,datetime(2026,10,20,13,tzinfo=timezone.utc))==()
    assert read(conn,org)[0]['cumulative']==1
