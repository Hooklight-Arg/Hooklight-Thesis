from datetime import date

import pytest
from fastapi import HTTPException

from app.product_summary import period_bounds


@pytest.mark.parametrize('period,expected', [
    ('today', ('2026-11-17', '2026-11-17')),
    ('7', ('2026-11-11', '2026-11-17')),
    ('30', ('2026-10-19', '2026-11-17')),
    ('90', ('2026-08-20', '2026-11-17')),
    ('month', ('2026-11-01', '2026-11-17')),
    ('previous_month', ('2026-10-01', '2026-10-31')),
])
def test_calendar_periods_use_inclusive_local_dates(period, expected):
    assert tuple(d.isoformat() for d in period_bounds(period, today=date(2026, 11, 17))) == expected


@pytest.mark.parametrize('start,end', [
    (None, None), ('invalid', '2026-11-17'), ('2026-02-30', '2026-11-17'),
    ('2026-11-18', '2026-11-17'), ('2026-11-01', '2026-11-18'),
    ('2025-11-17', '2026-11-17'), ('2024-02-29', '2025-02-28'),
])
def test_custom_ranges_reject_invalid_reversed_future_and_over_year(start, end):
    with pytest.raises(HTTPException) as failure:
        period_bounds('custom', start, end, today=date(2026, 11, 17))
    assert failure.value.status_code == 422


def test_leap_year_and_one_day_ranges():
    assert period_bounds('custom', '2024-02-29', '2025-02-27', today=date(2026, 11, 17)) == (date(2024, 2, 29), date(2025, 2, 27))
    assert period_bounds('custom', '2026-11-17', '2026-11-17', today=date(2026, 11, 17)) == (date(2026, 11, 17), date(2026, 11, 17))


def test_january_previous_month_crosses_year():
    assert period_bounds('previous_month', today=date(2026, 1, 3)) == (date(2025, 12, 1), date(2025, 12, 31))
