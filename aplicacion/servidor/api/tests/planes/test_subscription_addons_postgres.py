"""Opt-in only on this change's disposable PostgreSQL database."""
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from dataclasses import replace

import psycopg
from psycopg.rows import dict_row
import pytest
from fastapi import HTTPException
from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient

from app import entitlements as ent
from app.auth import AuthPrincipal
from app.guard_repository import personal_guard_quota, save_guard_analysis, require_guard_quota, GuardRepositoryError
from app.models import EmailAnalysisRequest, VerifyConsultationRequest
from app.risk_engine import analyze_email_risk
from app.subscription_addons import active_packs, allocate, recommend
from app.verify_repository import content_hash


@pytest.fixture()
def db(monkeypatch):
    dsn = os.getenv('HOOKLIGHT_ADDONS_TEST_DSN')
    if not dsn:
        pytest.skip('Requiere PostgreSQL exclusivo de add-ons.')
    assert dsn == 'postgresql://addons_qa@127.0.0.1:55487/hooklight_addons_qa'
    with psycopg.connect(dsn, row_factory=dict_row) as c:
        @contextmanager
        def database():
            yield c
        monkeypatch.setattr(ent, 'database', database)
        monkeypatch.setattr('app.funnel_metrics.record_counter', lambda *a: None)
        yield c
        c.rollback()


@pytest.fixture()
def person(db, monkeypatch):
    uid, sid = uuid4(), uuid4()
    email = f'{uid}@example.com'
    db.execute("INSERT INTO app_users(id,oidc_issuer,email) VALUES(%s,'addons-qa',%s)", (uid,email))
    db.execute("INSERT INTO entitlement_subscribers(id,kind,user_id,plan_code) VALUES(%s,'person',%s,'free')", (sid,uid))
    principal = AuthPrincipal(str(uid),email,None,None,'member',True)
    monkeypatch.setattr(ent, 'require_authenticated_user', lambda *a: principal)
    return principal, sid


def grant(db, sid, product, quantity=1, start=None, auto=True):
    start = start or datetime.now(timezone.utc)-timedelta(minutes=1)
    return db.execute('''INSERT INTO entitlement_subscriber_addons
        (id,subscriber_id,addon_code,quantity,quota,period_start,period_end,auto_renew)
        SELECT %s,%s,code,%s,quota*%s,%s,%s::timestamptz+interval '1 month',%s
        FROM entitlement_addon_products WHERE product_code=%s RETURNING *''',
        (uuid4(),sid,quantity,quantity,start,start,auto,product)).fetchone()


def verify(db, sid):
    plan = db.execute("SELECT * FROM entitlement_plans WHERE code='free'").fetchone()
    return ent.quota(db, content_hash('subscriber',str(sid)), {**plan,'_subscriber_id':sid})


def use_base(db, sid, product, count=3):
    if product == 'verify':
        db.execute('INSERT INTO verify_accounts(visitor_hash) VALUES(%s) ON CONFLICT DO NOTHING', (content_hash('subscriber',str(sid)),))
    for _ in range(count):
        if product == 'verify':
            db.execute("INSERT INTO verify_consultations(id,visitor_hash,consultation_type,risk_level,risk_score,signal_codes,content_hash) VALUES(%s,%s,'message','Bajo',0,'[]',repeat('a',64))",
                       (uuid4(),content_hash('subscriber',str(sid))))
        else:
            db.execute("INSERT INTO personal_guard_analyses(id,subscriber_id,content_hash,risk_level,risk_score) VALUES(%s,%s,'qa','Bajo',0)", (uuid4(),sid))


@pytest.mark.parametrize('product,amount', [('verify',30),('guard',60)])
def test_base_plus_addon_exhaustion_and_retry(db,person,product,amount):
    principal,sid = person
    grant(db,sid,product)
    use_base(db,sid,product)
    read = (lambda: verify(db,sid)) if product=='verify' else (lambda: personal_guard_quota(db, ent.snapshot(db,user_id=principal.user_id)))
    q = read()
    assert q.limit == amount+3 and q.base_remaining == 0 and q.addon_remaining == amount and q.remaining == amount
    for _ in range(amount):
        q = read()
        allocate(db,product,uuid4(),q.base_remaining,active_packs(db,sid,product))
    q = read()
    assert q.remaining == q.addon_remaining == q.base_remaining == 0
    if product=='verify':
        with pytest.raises(HTTPException) as error:
            ent.require_available(q)
        assert error.value.status_code == 429 and int(error.value.headers['Retry-After']) > 0
    else:
        with pytest.raises(GuardRepositoryError) as error:
            require_guard_quota(q)
        assert error.value.status_code == 429 and error.value.retry_after > 0


def test_real_verify_write_consumes_pack_and_weekly_reset_does_not_refill_it(db,person):
    _,sid = person
    grant(db,sid,'verify',2)
    use_base(db,sid,'verify')
    payload = VerifyConsultationRequest(consultation_type='message',sender='qa@example.com',subject='Prueba',content='Mensaje de prueba voluntario',voluntary_submission=True)
    result = ent.subscription_verify_consultation('QA',None,payload)
    assert result.quota.addon_remaining == 59
    assert db.execute('SELECT count(*) AS n FROM entitlement_addon_usage WHERE usage_id=%s',(result.consultation_id,)).fetchone()['n']==1
    db.execute("UPDATE verify_consultations SET created_at=now()-interval '8 days' WHERE visitor_hash=%s", (content_hash('subscriber',str(sid)),))
    q = verify(db,sid)
    assert q.base_remaining == 3 and q.addon_remaining == 59 and q.remaining == 62


def test_real_guard_write_consumes_pack(db,person):
    principal,sid = person
    grant(db,sid,'guard')
    use_base(db,sid,'guard')
    payload = EmailAnalysisRequest(sender='qa@example.com',subject='Prueba',body='Mensaje voluntario')
    save_guard_analysis(principal,payload,analyze_email_risk(payload))
    q = personal_guard_quota(db,ent.snapshot(db,user_id=principal.user_id))
    assert q.base_remaining == 0 and q.addon_remaining == 59


def test_daily_security_limit_still_blocks_with_pack_balance(db,person):
    _,sid = person
    grant(db,sid,'verify')
    use_base(db,sid,'verify')
    db.execute("UPDATE entitlement_plans SET verify_daily_limit=3 WHERE code='free'")
    q = verify(db,sid)
    assert q.security_limited and q.remaining == 0 and q.addon_remaining == 30
    assert q.next_available_at < datetime.now(timezone.utc)+timedelta(days=1,seconds=1)


def test_cancelled_expired_inactive_and_other_subscriber_never_grant_quota(db,person):
    principal,sid = person
    row=grant(db,sid,'verify')
    db.execute("UPDATE entitlement_subscriber_addons SET status='cancelled' WHERE id=%s",(row['id'],))
    assert active_packs(db,sid,'verify')==[]
    grant(db,sid,'verify',start=datetime(2020,1,1,tzinfo=timezone.utc),auto=False)
    assert active_packs(db,sid,'verify')==[]
    grant(db,sid,'verify')
    assert active_packs(db,uuid4(),'verify')==[]
    db.execute('UPDATE entitlement_subscribers SET active=false WHERE id=%s',(sid,))
    assert active_packs(db,sid,'verify')==[]
    assert ent.snapshot(db,user_id=principal.user_id)['products']==[]


@pytest.mark.parametrize('at,start,end', [
    ('2027-02-28T12:00Z','2027-02-28T12:00Z','2027-03-31T12:00Z'),
    ('2027-03-30T12:00Z','2027-02-28T12:00Z','2027-03-31T12:00Z'),
    ('2027-03-31T12:00Z','2027-03-31T12:00Z','2027-04-30T12:00Z'),
])
def test_calendar_month_renewal_has_no_end_of_month_drift(db,person,at,start,end):
    _,sid = person
    grant(db,sid,'verify',start=datetime(2027,1,31,12,tzinfo=timezone.utc))
    row = db.execute('SELECT * FROM hooklight_addon_periods(%s,%s)',(sid,at)).fetchone()
    assert row['period_start']==datetime.fromisoformat(start)
    assert row['period_end']==datetime.fromisoformat(end)


def test_new_month_does_not_carry_over_consumption(db,person):
    _,sid = person
    grant(db,sid,'verify',start=datetime(2020,1,15,tzinfo=timezone.utc))
    p=active_packs(db,sid,'verify')[0]
    db.execute("INSERT INTO entitlement_addon_usage VALUES('verify',%s,%s,%s)",(uuid4(),p['id'],p['period_start']-timedelta(days=40)))
    assert active_packs(db,sid,'verify')[0]['remaining']==30


def test_recommendation_uses_actual_db_prices(db):
    assert recommend(db,{'verify_pack_30':1,'guard_pack_60':1})['recommended_plan']['price_usd']==10
    db.execute("UPDATE entitlement_plans SET price_usd=12 WHERE code='plus'")
    assert recommend(db,{'verify_pack_30':1,'guard_pack_60':1})['recommended_plan'] is None


def test_company_recommendation_uses_pro_size_tiers(db):
    from app.plan_pricing import quote_pro
    price=quote_pro(db,10).price_usd
    packs=int(price/5)+1
    result=recommend(db,{'verify_pack_30':packs},audience='company',personas=10)
    assert result['recommended_plan']['code']=='pro'
    assert result['recommended_plan']['price_usd']==price
    db.execute("UPDATE entitlement_plan_price_tiers SET base_usd=1000 WHERE plan_code='pro'")
    assert recommend(db,{'verify_pack_30':packs},audience='company',personas=10)['recommended_plan'] is None


def test_migration_rollback_and_reapply(db):
    root=Path(__file__).resolve().parents[5]
    # A savepoint keeps the fixture's database intact, including the migration.
    db.execute('SAVEPOINT rollback_test')
    rollback=(root/'aplicacion/sql/rollback/113_subscription_addons.sql').read_text().replace('BEGIN;','').replace('COMMIT;','')
    db.execute(rollback)
    assert db.execute("SELECT to_regclass('entitlement_subscriber_addons') AS t").fetchone()['t'] is None
    migration=(root/'aplicacion/sql/schema/113_subscription_addons.sql').read_text().replace('BEGIN;','').replace('COMMIT;','')
    db.execute(migration)
    assert db.execute('SELECT count(*) AS n FROM entitlement_addon_products').fetchone()['n']==2
    db.execute('ROLLBACK TO SAVEPOINT rollback_test')


def test_administrative_grant_cancel_and_revoked_authority(db,person):
    from app.auth import require_authenticated_user
    from app.subscription_addons import register_routes
    principal,sid=person
    api=FastAPI()
    router=APIRouter()
    register_routes(router,ent.database,ent.admin,ent.authority,ent.lock_catalog,ent.audit)
    api.include_router(router)
    api.dependency_overrides[require_authenticated_user]=lambda: principal
    client=TestClient(api)
    path=f'/v1/administration/entitlements/subscribers/{sid}/addons'
    body=dict(addon_code='verify_pack_30',quantity=2,reason='Acuerdo comercial de QA')
    assert client.post(path,json=body).status_code==403
    principal=replace(principal,role='platform_admin')
    db.execute("UPDATE app_users SET platform_role='platform_admin' WHERE id=%s",(principal.user_id,))
    result=client.post(path,json=body)
    assert result.status_code==201, result.text
    addon=result.json()
    assert addon['quota']==60 and addon['auto_renew']
    assert verify(db,sid).remaining==63
    assert client.get(path).json()[0]['id']==addon['id']
    assert client.post(path+'/'+addon['id']+'/cancel',json={'reason':'Baja solicitada QA'}).status_code==200
    assert verify(db,sid).remaining==3
    assert db.execute("SELECT count(*) AS n FROM entitlement_audit WHERE resource=%s AND action LIKE 'addon.%%'",(str(sid),)).fetchone()['n']==2
    history=ent.subscriber_history(sid,principal)
    assert [event['action'] for event in history]==['addon.cancel','addon.grant']
    assert history[0]['addon_code']=='verify_pack_30'
    db.execute("INSERT INTO app_users(id,oidc_issuer,email,platform_role) VALUES(%s,'addons-qa',%s,'platform_admin')",(uuid4(),f'admin-{uuid4()}@example.com'))
    db.execute('UPDATE app_users SET platform_role=NULL WHERE id=%s',(principal.user_id,))
    assert client.post(path,json=body).status_code==403


def test_contact_records_exact_selection_without_grant(db,person,monkeypatch):
    from app import public_contact
    @contextmanager
    def contact_database():
        yield db
    monkeypatch.setattr(public_contact,'_database',contact_database)
    selected={'verify_pack_30':2,'guard_pack_60':1}
    payload=public_contact.ContactRequest(name='Persona QA',email='persona@example.com',need='verify',
        message='Quiero sumar estos packs a mi plan.',privacy_accepted=True,addon_selection=selected)
    lead_id=public_contact.save_lead(payload)
    assert db.execute('SELECT addon_selection FROM public_contact_leads WHERE id=%s',(lead_id,)).fetchone()['addon_selection']==selected
    assert db.execute('SELECT count(*) AS n FROM entitlement_subscriber_addons WHERE subscriber_id=%s',(person[1],)).fetchone()['n']==0
    payload=payload.model_copy(update={'addon_selection':{'unknown':1}})
    with pytest.raises(HTTPException) as error:
        public_contact.save_lead(payload)
    assert error.value.status_code==422
