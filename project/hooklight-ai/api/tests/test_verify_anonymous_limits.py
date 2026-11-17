from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from app.models import VerifyQuotaResponse
from app.rate_limit import client_identifier
from app.verify_anonymous_limits import anonymous_ip_actor,anonymous_ip_quota,record_anonymous_ip


def test_socket_peer_cannot_be_changed_with_browser_headers(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_TRUSTED_PROXY_HOPS','0')
    for forwarded in ('198.51.100.1','198.51.100.2'):
        request=Request({'type':'http','client':('192.0.2.10',1234),'headers':[(b'x-forwarded-for',forwarded.encode())]})
        assert client_identifier(request)=='192.0.2.10'


def test_ip_identity_is_keyed_and_normalizes_mapped_ipv4(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_AUTH_SIGNING_SECRET','unit-test-secret-for-ip-limits-over-32-characters')
    monkeypatch.delenv('HOOKLIGHT_VERIFY_HASH_SECRET_FILE',raising=False)
    assert anonymous_ip_actor('192.0.2.1')==anonymous_ip_actor('::ffff:192.0.2.1')
    assert len(anonymous_ip_actor('192.0.2.1'))==64
    with pytest.raises(HTTPException):anonymous_ip_actor(None)


@pytest.mark.parametrize('minute,daily,seconds',[(10,10,60),(1,20,86400),(10,20,86400)])
def test_both_windows_choose_the_real_next_available_time(minute,daily,seconds):
    now=datetime.now(timezone.utc);c=Mock()
    c.execute.return_value.fetchone.return_value=dict(minute_used=minute,minute_from=now,daily_used=daily,daily_from=now)
    result=anonymous_ip_quota(c,VerifyQuotaResponse(plan='free',remaining=3),'ip-hash')
    assert result.security_limited and result.remaining==0
    assert result.next_available_at==now+timedelta(seconds=seconds)


def test_signed_in_requests_skip_ip_counters():
    c=Mock();q=VerifyQuotaResponse(plan='plus',remaining=100)
    assert anonymous_ip_quota(c,q,None) is q
    record_anonymous_ip(c,None,'id')
    c.execute.assert_not_called()


def test_below_both_limits_preserves_free_quota():
    c=Mock();c.execute.return_value.fetchone.return_value=dict(minute_used=9,daily_used=19,minute_from=None,daily_from=None)
    q=VerifyQuotaResponse(plan='free',remaining=2)
    assert anonymous_ip_quota(c,q,'ip-hash') is q
