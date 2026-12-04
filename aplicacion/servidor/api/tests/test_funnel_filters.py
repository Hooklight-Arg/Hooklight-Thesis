from uuid import uuid4

import pytest
from test_funnel_postgres import db,person,lead,START,END
from test_funnel_journey import consult


def verify(c,sid,at):
    actor=uuid4().hex*2
    c.execute("INSERT INTO verify_accounts(visitor_hash,audience,subscriber_id) VALUES (%s,'account',%s)",(actor,sid))
    c.execute('''INSERT INTO verify_consultations(id,visitor_hash,consultation_type,risk_level,risk_score,content_hash,created_at)
        VALUES (%s,%s,'link','Bajo',1,%s,%s)''',(uuid4(),actor,'a'*64,at))


def rows(c,product='all',start=START,end=END):
    return c.execute('SELECT * FROM hooklight_funnel_journey_product(%s,%s,%s)',(start,end,product)).fetchall()


def test_product_changes_queries_and_contacts_but_not_registration_base(db):
    _,sid,email=person(db)
    verify(db,sid,'2026-01-04')
    lead(db,email,'2026-01-05')
    consult(db,sid,'2026-01-06')  # Contact was before Guard use.
    _,sid,email=person(db)
    consult(db,sid,'2026-01-04')
    lead(db,email,'2026-01-05')
    person(db)
    assert [r[2] for r in rows(db)]==[None,3,2,2]
    assert [r[2] for r in rows(db,'verify')]==[None,3,1,1]
    assert [r[2] for r in rows(db,'guard')]==[None,3,2,1]
    for product in ('all','verify','guard'):
        r=rows(db,product)
        assert r[1][5]==100
        assert r[2][6]==r[1][2]-r[2][2] and r[3][6]==r[2][2]-r[3][2]
        assert float(r[3][5])==pytest.approx(round(r[3][2]*100/3,2))
    assert rows(db,'unknown')==[]


def test_trends_use_previous_equal_duration_and_filter_both_periods(db):
    # Current Jan 1..Feb 1 has 31 days. Previous is Dec 1..Jan 1.
    for i in range(4):
        _,sid,email=person(db)
        if i<2:
            verify(db,sid,'2026-01-04')
            lead(db,email,'2026-01-05')
    for i in range(2):
        _,sid,email=person(db,at='2025-12-03')
        if i==0:
            verify(db,sid,'2025-12-04')
            lead(db,email,'2025-12-05')
    person(db,at='2025-11-30T23:59:59Z')  # Must not enter previous period.
    result={r[0]:r[1:] for r in db.execute('SELECT * FROM hooklight_funnel_trends(%s,%s,%s)',(START,END,'verify'))}
    assert result['registrations']==(4,2,100,'up')
    assert result['conversion']==(50,50,0,'same')
    guard={r[0]:r[1:] for r in db.execute('SELECT * FROM hooklight_funnel_trends(%s,%s,%s)',(START,END,'guard'))}
    assert guard['registrations']==result['registrations']
    assert guard['conversion']==(0,0,None,'same')


def test_trends_handle_zero_missing_and_decrease_without_invented_percentages(db):
    _,sid,email=person(db)
    consult(db,sid)
    lead(db,email,'2026-01-05')
    r={r[0]:r[1:] for r in db.execute('SELECT * FROM hooklight_funnel_trends(%s,%s,%s)',(START,END,'all'))}
    assert r['registrations']==(1,0,None,'up')
    assert r['conversion']==(100,None,None,'unknown')
    for i in range(2):
        _,sid,email=person(db,at='2025-12-03')
        consult(db,sid,'2025-12-04')
        lead(db,email,'2025-12-05')
    r={r[0]:r[1:] for r in db.execute('SELECT * FROM hooklight_funnel_trends(%s,%s,%s)',(START,END,'all'))}
    assert r['registrations']==(1,2,-50,'down')
    assert r['conversion']==(100,100,0,'same')
    assert rows(db,start=END,end=END)==[]


def test_new_interfaces_return_only_aggregates_for_restricted_reader(db):
    db.execute('SET LOCAL ROLE hooklight_funnel_reader')
    assert [r[2] for r in rows(db)]==[None,0,0,0]
    db.execute('SELECT * FROM hooklight_funnel_trends(%s,%s,%s)',(START,END,'all')).fetchall()


def test_rate_change_is_calculated_before_rounding_the_display(db):
    for total,registered_at,query_at,contact_at in [(3,'2026-01-03','2026-01-04','2026-01-05'),
                                                  (6,'2025-12-03','2025-12-04','2025-12-05')]:
        for index in range(total):
            _,sid,email=person(db,at=registered_at)
            if index==0:
                consult(db,sid,query_at)
                lead(db,email,contact_at)
    r=db.execute("SELECT current_value,previous_value,change_percent FROM hooklight_funnel_trends(%s,%s,'all') WHERE metric='conversion'",(START,END)).fetchone()
    assert tuple(map(float,r))==pytest.approx((33.33,16.67,100))
