import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
import pytest

from app.plan_pricing import quote_company


@pytest.fixture()
def db():
    dsn=os.getenv('HOOKLIGHT_COMPANY_PRICING_TEST_DSN')
    if not dsn:
        pytest.skip('Requiere PostgreSQL exclusivo de precios por equipo.')
    assert dsn=='postgresql://planes_qa@127.0.0.1:25588/hooklight_planes_tramos_qa'
    with psycopg.connect(dsn,row_factory=dict_row,connect_timeout=3) as c:
        yield c
        c.rollback()


@pytest.mark.parametrize('size,total,percent',[(1,35,'28.57'),(10,35,'28.57'),(11,70,'30.00'),
    (50,70,'30.00'),(51,140,'29.29'),(100,140,'29.29')])
def test_real_prices_and_discount_at_tier_boundaries(db,size,total,percent):
    q=quote_company(db,size)
    assert q['comparison']['standalone_total_usd']==total
    assert str(q['comparison']['savings_percent'])==percent


@pytest.mark.parametrize('size',[101,135,1000000])
def test_real_100_plus_has_no_numeric_offer(db,size):
    q=quote_company(db,size)
    assert q['contact_required'] and q['comparison'] is None and q['pro_price_usd'] is None
    assert all(product['price_usd'] is None for product in q['products'])


def test_catalog_changes_recalculate_actual_savings(db):
    db.execute("UPDATE entitlement_company_product_prices SET price_usd=10 WHERE min_personas=1")
    assert quote_company(db,10)['comparison']['savings_percent']==pytest.approx(37.5)
    db.execute("UPDATE entitlement_plan_price_tiers SET base_usd=30 WHERE plan_code='pro' AND min_personas=1")
    assert quote_company(db,10)['comparison']['savings_percent']==25
    assert db.execute("SELECT price_usd FROM entitlement_addon_products WHERE code='verify_pack_30'").fetchone()['price_usd']==5
    assert db.execute("SELECT price_usd FROM entitlement_addon_products WHERE code='guard_pack_60'").fetchone()['price_usd']==6


def test_rollback_and_reapply(db):
    root=Path(__file__).resolve().parents[5]
    db.execute('SAVEPOINT company_rollback')
    for kind in ('rollback','schema'):
        sql=(root/f'aplicacion/sql/{kind}/114_company_standalone_tiers.sql').read_text().replace('BEGIN;','').replace('COMMIT;','')
        db.execute(sql)
        if kind=='rollback':
            assert db.execute("SELECT to_regclass('entitlement_company_product_prices') AS name").fetchone()['name'] is None
        else:
            assert db.execute('SELECT count(*) AS n FROM entitlement_company_product_prices').fetchone()['n']==12
    db.execute('ROLLBACK TO SAVEPOINT company_rollback')
