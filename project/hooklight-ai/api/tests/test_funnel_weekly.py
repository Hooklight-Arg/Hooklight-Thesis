from datetime import datetime,timezone

import pytest
from test_funnel_postgres import db,person,lead,START,END
from test_funnel_journey import consult
from test_funnel_filters import verify


def weekly(c,product='all',start=START,end=END):
    return c.execute('SELECT * FROM hooklight_funnel_weekly(%s,%s,%s)',(start,end,product)).fetchall()


def test_later_contact_stays_in_registration_week_and_requires_query(db):
    _,sid,email=person(db,at='2026-01-03')
    consult(db,sid,'2026-01-04')
    lead(db,email,'2026-01-20')
    lead(db,email,'2026-01-21')
    _,_,email=person(db,at='2026-01-03')
    lead(db,email,'2026-01-20')  # No query: not a conversion.
    person(db,at='2026-01-12')
    rows=weekly(db)
    assert rows[0][0]==datetime(2025,12,29,3,tzinfo=timezone.utc)
    assert rows[0][1:]==(2,1,50)
    assert sum(r[1] for r in rows)==3 and sum(r[2] for r in rows)==1
    assert next(r for r in rows if r[0]==datetime(2026,1,19,3,tzinfo=timezone.utc))[1:]==(0,0,None)


def test_product_filter_and_weekly_sums_match_person_journey(db):
    _,sid,email=person(db)
    verify(db,sid,'2026-01-04')
    lead(db,email,'2026-01-05')
    consult(db,sid,'2026-01-06')
    _,sid,email=person(db,at='2026-01-12')
    consult(db,sid,'2026-01-13')
    lead(db,email,'2026-01-14')
    for product,contacts in [('all',2),('verify',1),('guard',1)]:
        rows=weekly(db,product)
        assert sum(r[1] for r in rows)==2 and sum(r[2] for r in rows)==contacts
        journey=db.execute('SELECT step,persons FROM hooklight_funnel_journey_product(%s,%s,%s)',(START,END,product)).fetchall()
        assert dict(journey)[2]==sum(r[1] for r in rows) and dict(journey)[4]==sum(r[2] for r in rows)


def test_partial_range_uses_argentina_week_and_excludes_end(db):
    person(db,at='2026-01-05T02:59:59Z')  # Sunday Argentina.
    person(db,at='2026-01-05T03:00:00Z')  # Monday Argentina, excluded end.
    rows=weekly(db,start='2026-01-04T03:00:00Z',end='2026-01-05T03:00:00Z')
    assert len(rows)==1 and rows[0][1:]==(1,0,0)
    assert rows[0][0]==datetime(2025,12,29,3,tzinfo=timezone.utc)
    assert weekly(db,'invalid')==[]
    assert weekly(db,start=END,end=END)==[]


def test_existing_usage_totals_for_donut_keep_small_groups_private(db):
    people=[]
    for index in range(5):
        _,sid,_=person(db)
        people.append(sid)
        for _ in range(index+1):
            consult(db,sid)
        if index<4:
            verify(db,sid,'2026-01-04')
    sql='SELECT product,consultations FROM hooklight_funnel_usage(%s,%s) ORDER BY product'
    assert db.execute(sql,(START,END)).fetchall()==[('guard',15)]
    verify(db,people[-1],'2026-01-04')
    assert db.execute(sql,(START,END)).fetchall()==[('guard',15),('verify',5)]


def test_weekly_is_aggregate_only_for_reader_and_empty_week_is_unknown_rate(db):
    db.execute('SET LOCAL ROLE hooklight_funnel_reader')
    rows=weekly(db)
    assert rows and all(r[1:]==(0,0,None) for r in rows)
