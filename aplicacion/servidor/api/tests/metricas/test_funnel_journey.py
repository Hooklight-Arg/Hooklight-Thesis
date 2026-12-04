from uuid import uuid4
from datetime import datetime, timezone

import pytest

from test_funnel_postgres import db, person, lead, START, END


def consult(c, subscriber, at='2026-01-04T12:00:00Z'):
    c.execute('''INSERT INTO personal_guard_analyses(id,subscriber_id,content_hash,risk_level,risk_score,created_at)
        VALUES (%s,%s,%s,'Bajo',1,%s)''', (uuid4(),subscriber,'a'*64,at))


def journey(c, start=START, end=END):
    return c.execute('SELECT * FROM hooklight_funnel_journey(%s,%s)', (start,end)).fetchall()


def test_steps_are_nested_people_with_contact_only_after_first_consultation(db):
    _, sid, email = person(db)
    consult(db,sid)
    consult(db,sid,'2026-01-06')
    lead(db,email.upper(),'2026-01-05')
    lead(db,email,'2026-01-07')
    _, sid, email = person(db)
    lead(db,email,'2026-01-04')  # Asked before consulting: not the last step.
    consult(db,sid,'2026-01-05')
    _, _, email = person(db)
    lead(db,email,'2026-01-05')  # Never consulted.
    _, sid, email = person(db)
    consult(db,sid,END)  # End is exclusive.
    lead(db,email,END)
    _, sid, email = person(db)
    consult(db,sid)
    lead(db,email,'2026-01-05','privacy')
    _, sid, email = person(db,at='2025-12-20')
    consult(db,sid)
    lead(db,email,'2026-01-05')  # Registered outside the selected range.
    _, sid, email = person(db)
    consult(db,sid)
    lead(db,email,'2026-01-04T12:00:00Z')
    lead(db,'invitado@example.test','2026-01-05')
    db.execute("INSERT INTO funnel_counters(bucket,event,product,total) VALUES ('2026-01-02','visit','web',999)")
    rows=journey(db)
    assert [r[2] for r in rows]==[None,6,4,2]
    assert [r[3] for r in rows]==[None,None,6,4]
    assert rows[0][4] is None and rows[1][4] is None
    assert float(rows[2][4])==pytest.approx(66.67)
    assert rows[3][4]==50


def test_empty_and_no_consultations_have_no_invented_percentages(db):
    assert [r[2] for r in journey(db)]==[None,0,0,0]
    assert all(r[4] is None for r in journey(db))
    person(db)
    rows=journey(db)
    assert [r[2] for r in rows]==[None,1,0,0]
    assert rows[2][4]==0 and rows[3][4] is None


def test_query_before_registration_cannot_advance_a_person(db):
    _, sid, email=person(db)
    consult(db,sid,'2026-01-02')
    lead(db,email,'2026-01-05')
    assert [r[2] for r in journey(db)]==[None,1,0,0]


def test_usage_keeps_only_average_and_maximum_and_suppresses_small_groups(db):
    for index in range(5):
        _,sid,_=person(db)
        for _ in range(index+1):
            consult(db,sid)
        if index==3:
            assert db.execute('SELECT * FROM hooklight_funnel_usage_simple(%s,%s)',(START,END)).fetchall()==[]
    assert db.execute('SELECT * FROM hooklight_funnel_usage_simple(%s,%s)',(START,END)).fetchall()==[('guard',3,5)]


def test_daily_registrations_use_argentina_dates_and_exact_range(db):
    person(db,at='2026-01-03T02:59:59Z')  # Before the selected local day.
    person(db,at='2026-01-03T03:00:00Z')
    person(db,at='2026-01-04T02:59:59Z')
    person(db,at='2026-01-04T03:00:00Z')  # End is exclusive.
    rows=db.execute('SELECT * FROM hooklight_funnel_registrations(%s,%s)',
                    ('2026-01-03T03:00:00Z','2026-01-04T03:00:00Z')).fetchall()
    assert len(rows)==1 and rows[0][1]==2
    assert rows[0][0]==datetime(2026,1,3,3,tzinfo=timezone.utc)


def test_restricted_reader_can_see_journey_but_not_people(db):
    db.execute('SET LOCAL ROLE hooklight_funnel_reader')
    assert [r[2] for r in journey(db)]==[None,0,0,0]
    db.execute('SELECT * FROM hooklight_funnel_usage_simple(%s,%s)',(START,END)).fetchall()
    db.execute('SELECT * FROM hooklight_funnel_registrations(%s,%s)',(START,END)).fetchall()
