from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.subscription_addons import AddonSelection, balances, recommend


def catalog_connection(plus_price=10, verify_price=5):
    c = Mock()
    products = [dict(code='verify_pack_30', product_code='verify', price_usd=Decimal(verify_price)),
                dict(code='guard_pack_60', product_code='guard', price_usd=Decimal(6))]
    plans = [dict(code='free', audience='person', price_usd=Decimal(0), products=['verify', 'guard'], verify_limit=3, guard_limit=3),
             dict(code='plus', name='Plus', audience='person', price_usd=Decimal(plus_price), products=['verify', 'guard'], verify_limit=None, guard_limit=None)]
    c.execute.return_value.fetchall.side_effect = [products, plans]
    return c


@pytest.mark.parametrize('selection,recommended', [
    ({}, False), ({'verify_pack_30': 1}, False), ({'guard_pack_60': 1}, False),
    ({'verify_pack_30': 1, 'guard_pack_60': 1}, True),
    ({'verify_pack_30': 2}, True), ({'guard_pack_60': 2}, True),
])
def test_recommendation_from_catalog(selection, recommended):
    result = recommend(catalog_connection(), selection)
    assert bool(result['recommended_plan']) is recommended
    if recommended:
        assert result['recommended_plan']['code'] == 'plus'


def test_recommendation_tracks_price_changes_and_current_plan():
    assert recommend(catalog_connection(plus_price=12), {'verify_pack_30': 2})['recommended_plan'] is None
    assert recommend(catalog_connection(verify_price=6), {'verify_pack_30': 2})['total_usd'] == 12
    assert recommend(catalog_connection(), {'guard_pack_60': 2}, 'plus')['recommended_plan'] is None


@pytest.mark.parametrize('selection', [{'unknown': 1}, {'verify_pack_30': 0}, {'verify_pack_30': True},
                                        {'guard_pack_60': 1.5}, {'guard_pack_60': 101}])
def test_rejects_invalid_or_inactive_packs(selection):
    with pytest.raises(HTTPException) as error:
        AddonSelection.validate_selection(catalog_connection(), selection)
    assert error.value.status_code == 422


def test_balances_sum_packs_and_choose_earliest_renewal():
    now = datetime.now(timezone.utc)
    result = balances(2, [dict(quota=30, remaining=7, period_end=now+timedelta(days=8)),
                          dict(quota=30, remaining=30, period_end=now+timedelta(days=9))], now+timedelta(days=1))
    assert result == dict(base_remaining=2, addon_remaining=37, addon_limit=60, next_renewal_at=now+timedelta(days=1))
