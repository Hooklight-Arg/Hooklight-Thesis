from collections import Counter
from datetime import date,datetime,timedelta

import pytest

from app.campaign_policy import TZ,CALENDAR,holiday,may_send,plan,validate_period
from app.argentina_holidays import annual_days,easter


APPROVED=datetime(2026,10,29,12,tzinfo=TZ)


def entries(count=6,kind='individual'):
    return [dict(participant_id='person',frequency_key='stable-person',email_id=str(i),recipient_type=kind,
                 brand=['Microsoft','ARCA','Mercado Pago','Banco Galicia','Edemsa','Microsoft'][i%6]) for i in range(count)]


def test_weekly_goal_daily_cap_distinct_times_and_messages():
    rows,warnings=plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED)
    assert not warnings
    assert sorted(Counter(date.fromisoformat(r['local_date']).isocalendar()[:2] for r in rows).values())==[2,2,2]
    assert len({r['local_date'] for r in rows})==len({r['scheduled_at'][11:16] for r in rows})==6
    assert len({r['email_id'] for r in rows})==6
    assert all(may_send(date.fromisoformat(r['local_date']),r['brand']) for r in rows)
    assert rows==plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED)[0]


def test_shared_mailboxes_may_share_day():
    rows,_=plan(entries(6,'shared_mailbox'),date(2026,11,16),date(2026,11,20),APPROVED)
    assert max(Counter(r['local_date'] for r in rows).values())>1
    with pytest.raises(ValueError):plan(entries(),date(2026,11,16),date(2026,11,20),APPROVED)


@pytest.mark.parametrize('seed', ['hooklight-v2', 'weekly-1', 'weekly-2', 'weekly-3'])
def test_weekly_minimum_is_allocated_before_optional_capacity(seed):
    rows,warnings=plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED,seed=seed)
    assert not warnings
    assert sorted(Counter(date.fromisoformat(r['local_date']).isocalendar()[:2] for r in rows).values())==[2,2,2]


def test_weekly_minimum_accounts_for_history_and_restricted_brands():
    history=[dict(participant_id='person',frequency_key='stable-person',email_id='0',
                  scheduled_at='2026-11-09T14:00:00-03:00',local_date='2026-11-09',sequence_number=1)]
    rows,warnings=plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED,history=history)
    assert not warnings and len(rows)==5
    assert sorted(Counter(date.fromisoformat(r['local_date']).isocalendar()[:2] for r in [*history,*rows]).values())==[2,2,2]
    assert all(may_send(date.fromisoformat(r['local_date']),r['brand']) for r in rows)


def test_impossible_minimum_remains_an_explicit_warning_without_dropping_emails():
    rows,warnings=plan(entries(5),date(2026,11,9),date(2026,11,27),APPROVED)
    assert len(rows)==5 and len(warnings)==1
    assert '2–3 correos por semana' in warnings[0]
    assert len({r['local_date'] for r in rows})==5


@pytest.mark.parametrize('brand,expected',[('ARCA',False),('Banco Galicia',False),('Microsoft',True),('Mercado Pago',True),('Edemsa',True)])
def test_holiday_policy_is_brand_specific(brand,expected):
    assert may_send(date(2026,11,23),brand)==expected


def test_bank_only_day_does_not_block_arca():
    assert may_send(date(2026,11,10),'ARCA')
    assert not may_send(date(2026,11,10),'Banco Galicia')


def test_recheck_old_draft_and_minimum_weekdays():
    with pytest.raises(ValueError,match='una semana'):validate_period(date(2026,11,5),date(2026,11,20),APPROVED+timedelta(days=1))
    with pytest.raises(ValueError,match='5 días'):validate_period(date(2026,11,5),date(2026,11,10),APPROVED)


def test_preferred_company_window_and_exhaustion():
    rows,_=plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED,window=('13:00','16:30'))
    assert all('13:00'<=r['scheduled_at'][11:16]<'16:30' for r in rows)
    with pytest.raises(ValueError):validate_period(date(2026,11,9),date(2026,11,27),APPROVED,window=('23:00','07:00'))


def test_edited_identity_keeps_daily_history_and_does_not_resend():
    history=[dict(participant_id='old-id',frequency_key='stable-person',email_id='0',
                  scheduled_at='2026-11-16T14:00:00-03:00',local_date='2026-11-16',sequence_number=1)]
    rows,_=plan(entries(),date(2026,11,9),date(2026,11,27),APPROVED,
                now=datetime(2026,11,16,15,tzinfo=TZ),history=history)
    assert all(r['email_id']!='0' and r['local_date']>'2026-11-16' for r in rows)
    assert history[0]['participant_id']=='old-id'


def test_unknown_brand_calendar_and_missing_timezone_block():
    with pytest.raises(ValueError):may_send(date(2026,11,23),'Sin política')
    with pytest.raises(ValueError):may_send(date(2029,1,1),'Microsoft')
    with pytest.raises(ValueError):validate_period(date(2026,11,9),date(2026,11,27),datetime(2026,10,29))


def test_declared_custom_service_can_use_an_ordinary_workday():
    assert may_send(date(2026,12,2),'Sistema Cauce')


def test_strict_all_holidays_policy_blocks_custom_services_without_guessing_their_class():
    config={'holiday_extras':{},'holidays_mode':'all'}
    assert not may_send(date(2026,12,8),'Sistema Cauce',config)
    with pytest.raises(ValueError,match='política de feriados'):
        may_send(date(2026,12,8),'Sistema Cauce',dict(config,holidays_mode='brand'))


def test_custom_closure_blocks_even_a_known_digital_brand():
    config={'holiday_extras':{'2026-12-02':'Cierre interno revisado'},'holidays_mode':'brand'}
    assert not may_send(date(2026,12,2),'Microsoft',config)


def test_custom_brand_schedule_respects_strict_holidays_and_daily_frequency():
    from app.platform_settings import DEFAULTS
    config=dict(DEFAULTS,holidays_mode='all')
    selected=[dict(participant_id='persona',frequency_key='misma-persona',email_id=str(i),
                   recipient_type='individual',brand=brand) for i,brand in enumerate(['Servicio Cauce','Portal Nordía'])]
    rows,_=plan(selected,date(2026,12,2),date(2026,12,8),APPROVED,config=config)
    assert len(rows)==2 and len({r['local_date'] for r in rows})==2
    assert all(r['local_date']!='2026-12-08' for r in rows)


@pytest.mark.parametrize('year',[2026,2027,2028])
def test_calendar_has_complete_declared_multi_year_coverage(year):
    assert str(year) in CALENDAR['years']
    for day in (date(year,1,1),date(year,5,1),date(year,7,9),date(year,12,25)):
        assert holiday(day)['kind']=='national'


@pytest.mark.parametrize('brand,expected',[('ARCA',False),('Banco Galicia',False),('Microsoft',True),('Mercado Pago',True),('Edemsa',True)])
def test_2027_holiday_preserves_brand_policy(brand,expected):
    assert may_send(date(2027,3,24),brand)==expected
    assert may_send(date(2027,3,26),brand)==expected


def test_2027_2028_movable_holidays_and_bank_only_dates():
    assert easter(2027)==date(2027,3,28)
    assert easter(2028)==date(2028,4,16)
    for at in (date(2027,2,8),date(2027,2,9),date(2027,6,21),date(2027,8,16),date(2027,10,11),date(2028,2,29)):
        assert holiday(at)['kind']=='national'
    assert holiday(date(2027,3,25))['kind']=='bank'
    assert not may_send(date(2027,3,25),'Banco Galicia')
    assert may_send(date(2027,3,25),'ARCA')
    assert holiday(date(2027,11,6))['kind']=='bank'
    # An optional weekend transfer or tourism day requires an explicit override.
    assert '2027-11-19' not in annual_days(2027)


def test_campaign_plans_2027_without_relaxing_frequency_or_brand_rules():
    rows,warnings=plan(entries(),date(2027,3,22),date(2027,4,9),APPROVED,window=('13:00','16:30'))
    assert len(rows)==6
    assert len({r['local_date'] for r in rows})==6
    assert len({r['scheduled_at'][11:16] for r in rows})==6
    assert all(r['local_date'].startswith('2027-') and '13:00'<=r['scheduled_at'][11:16]<'16:30' for r in rows)
    assert all(may_send(date.fromisoformat(r['local_date']),r['brand']) for r in rows)


def test_cross_year_campaign_and_no_provider_needed():
    rows,_=plan(entries(),date(2026,12,28),date(2027,1,15),APPROVED)
    assert len(rows)==6
    assert all(may_send(date.fromisoformat(r['local_date']),r['brand']) for r in rows)
