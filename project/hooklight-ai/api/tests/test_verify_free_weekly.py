from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
import pytest
from app.entitlements import quota
from app.verify_repository import _usage_for_update


@pytest.mark.parametrize('used,remaining',[(0,3),(2,1),(3,0)])
def test_free_weekly_quota_reads_limit_and_window(used,remaining):
    c=Mock();first=datetime.now(timezone.utc)-timedelta(days=6)
    c.execute.return_value.fetchone.return_value={'used':used,'renews_from':first if used>=3 else None}
    q=quota(c,'subject',dict(code='free',verify_limit=3,verify_window_hours=168,verify_daily_limit=None))
    assert q.limit==3 and q.window_hours==168 and q.remaining==remaining
    assert q.next_available_at==(first+timedelta(days=7) if used>=3 else None)
    assert c.execute.call_args.args[1]==(3,'subject',168)


def test_legacy_helper_uses_the_live_free_plan_too():
    c=Mock();first=datetime.now(timezone.utc)-timedelta(days=6)
    c.fetchone.side_effect=[('free',None),(3,168),(3,first)]
    result=_usage_for_update(c,'visitor-hash',lock=False)
    assert result.remaining==0 and result.next_available_at==first+timedelta(days=7)
    assert c.execute.call_args.args[1]==(3,'visitor-hash',168)
