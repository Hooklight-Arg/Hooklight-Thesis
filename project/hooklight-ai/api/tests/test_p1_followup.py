from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.admin_brand_catalog import SubmissionReview
from app.entitlements import quota,minute_quota,verify_security_actor
from app.models import VerifyQuotaResponse

@pytest.mark.parametrize('decision',['approved','rejected'])
def test_reason_optional_normally_and_ten_characters_when_manual(decision):
    payload=dict(item_hash='a'*64,decision=decision,idempotency_key=uuid4())
    assert SubmissionReview(**payload).notes==''
    with pytest.raises(ValidationError):SubmissionReview(**payload,manual_verification=True,notes='123456789')
    assert SubmissionReview(**payload,manual_verification=True,notes='1234567890').notes=='1234567890'

def test_free_has_no_daily_query():
    c=Mock();c.execute.return_value.fetchone.return_value={'used':2,'renews_from':None}
    result=quota(c,'subject',dict(code='free',verify_limit=3,verify_window_hours=168,verify_daily_limit=None))
    assert result.remaining==1 and not result.security_limited
    assert c.execute.call_count==1

def test_minute_exemptions_and_expiry():
    c=Mock();q=VerifyQuotaResponse(plan='pro',remaining=None,unlimited_reason='configured')
    assert minute_quota(c,q,'actor') is q;c.execute.assert_not_called()
    now=datetime.now(timezone.utc);c.execute.return_value.fetchone.return_value={'used':10,'renews_from':now}
    limited=minute_quota(c,VerifyQuotaResponse(plan='pro',remaining=900),'actor')
    assert limited.security_limited and limited.remaining==0 and limited.next_available_at==now+timedelta(minutes=1)

def test_minute_actor_survives_company_switch(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_AUTH_SIGNING_SECRET','unit-test-private-hash-key-with-over-32-characters')
    monkeypatch.delenv('HOOKLIGHT_VERIFY_HASH_SECRET_FILE',raising=False)
    principal=Mock(user_id=str(uuid4()),organization_id=str(uuid4()))
    original=verify_security_actor(principal,None);principal.organization_id=str(uuid4())
    assert verify_security_actor(principal,None)==original
