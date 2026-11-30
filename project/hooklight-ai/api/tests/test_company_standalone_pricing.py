from decimal import Decimal as D
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import entitlements
from app.plan_pricing import pro_savings, quote_company


def connection(size=10, prices=(7,7,6,15), pro=25):
    c = Mock()
    low, high = (1,10) if size <= 10 else (11,50) if size <= 50 else (51,100) if size <= 100 else (101,None)
    c.execute.return_value.fetchone.return_value = dict(plan_code='pro', min_personas=low,
        max_personas=high, base_usd=D(pro), adicional_por_persona=D(0), umbral_adicional=None, price_usd=D(pro))
    c.execute.return_value.fetchall.return_value = [dict(product_code=code,price_usd=D(price))
        for code,price in zip(('verify','guard','academy','simulation'),prices)]
    return c


@pytest.mark.parametrize('size,prices,pro,total,percent', [
    (1,(7,7,6,15),25,35,'28.57'), (10,(7,7,6,15),25,35,'28.57'),
    (11,(14,14,12,30),49,70,'30.00'), (50,(14,14,12,30),49,70,'30.00'),
    (51,(28,28,24,60),99,140,'29.29'), (100,(28,28,24,60),99,140,'29.29'),
])
def test_quote_uses_same_tier_and_real_discount(size,prices,pro,total,percent):
    c=connection(size,prices,pro)
    q=quote_company(c,size)
    assert [product['price_usd'] for product in q['products']]==list(map(D,prices))
    assert q['pro_price_usd']==pro
    assert q['comparison']==dict(standalone_total_usd=D(total),savings_usd=D(total-pro),savings_percent=D(percent))
    assert not q['contact_required']
    assert c.execute.call_args.args[1]==(q['min_personas'],)


def test_discount_tracks_catalog_changes_instead_of_fixed_percentage():
    assert pro_savings(D(25),[D(10)]*4)['savings_percent']==D('37.50')
    assert pro_savings(D(30),[D(10)]*4)['savings_percent']==D('25.00')
    assert pro_savings(D(40),[D(10)]*4)['savings_percent']==0
    assert pro_savings(D(50),[D(10)]*4)['savings_percent']==D('-25.00')
    assert pro_savings(D(0),[D(0)]*4)['savings_percent'] is None


@pytest.mark.parametrize('size',[101,135,1000000])
def test_100_plus_is_contact_without_price_or_discount(size):
    c=connection(size)
    result=quote_company(c,size)
    assert result['contact_required']
    assert result['pro_price_usd'] is result['comparison'] is None
    assert all(product['price_usd'] is None for product in result['products'])
    assert c.execute.call_count==1


def test_missing_catalog_never_looks_free():
    c=connection(prices=(7,7,6))
    assert quote_company(c,10) is None


@pytest.mark.parametrize('size',['0','-1','1.5','1.0','abc','1000001'])
def test_public_endpoint_rejects_invalid_size_without_db(size):
    app=FastAPI()
    app.include_router(entitlements.router)
    assert TestClient(app).get('/v1/plans/company/quote',params={'personas':size}).status_code==422
