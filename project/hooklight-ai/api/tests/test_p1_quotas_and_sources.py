from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.entitlements import quota,require_available,ProductInput
from app.research_v2 import PublicSource


def test_monthly_and_daily_quota_wait_for_both_windows():
    now=datetime.now(timezone.utc)
    c=Mock()
    c.execute.return_value.fetchone.side_effect=[{'used':30,'renews_from':now-timedelta(hours=25)},
                                                {'used':20,'renews_from':now-timedelta(hours=2)}]
    q=quota(c,'subscriber',{'code':'plus','verify_limit':30,'verify_window_hours':720,'verify_daily_limit':20})
    assert q.remaining==0 and not q.security_limited
    assert q.next_available_at==now+timedelta(hours=695)
    with pytest.raises(HTTPException) as denied:require_available(q)
    assert denied.value.status_code==429 and int(denied.value.headers['Retry-After'])>0


@pytest.mark.parametrize('plan_code',['pro','clients'])
def test_organization_quota_filters_both_windows_by_person(plan_code):
    now=datetime.now(timezone.utc)
    c=Mock()
    c.execute.return_value.fetchone.side_effect=[{'used':30,'renews_from':now-timedelta(hours=1)},
                                                {'used':3,'renews_from':None}]
    q=quota(c,'subscriber',{'code':plan_code,'verify_limit':30,'verify_window_hours':720,'verify_daily_limit':100},
            person_hash='member')
    assert not q.security_limited and q.remaining==0 and q.limit==30
    monthly, daily = c.execute.call_args_list
    assert monthly.args[1] == (30, 'subscriber', 720, 'member')
    assert daily.args[1] == (100, 'subscriber', 'member')
    for query in (monthly, daily):
        assert 'learning_subject_hash=%s' in query.args[0].as_string()


@pytest.mark.parametrize('reason',['administration','evaluation','configured','support'])
def test_exemptions_skip_both_limits(reason):
    c=Mock()
    result=quota(c,'subject',{'code':'internal'},reason=reason)
    assert result.remaining is None and result.unlimited_reason==reason
    c.execute.assert_not_called()


def source(**changes):
    return dict(title='Fuente de contrato',publisher='Editor ficticio',url='https://example.org/caso',
        final_url='https://example.org/caso',date_status='not_stated',content_sha256='a'*64,
        paraphrase='Descripción de contrato sin contenido de publicación.',locator='Revisión de contrato',**changes)


def test_legacy_source_serialization_keeps_original_evidence_shape():
    old=source(retrieved_at=datetime.now(timezone.utc))
    serialized=PublicSource(**old).model_dump(mode='json')
    assert not {'manual_verification','verified_by','verified_at','manual_reason'}&serialized.keys()


def test_manual_source_attestation_never_claims_http_retrieval():
    manual=source(manual_verification=True,verified_by=uuid4(),verified_at=datetime.now(timezone.utc),
        manual_reason='Revisé la publicación y su descripción del correo ficticio.',hash_basis='human_attestation_sha256')
    assert PublicSource(**manual).retrieved_at is None
    with pytest.raises(ValidationError):PublicSource(**{**manual,'retrieved_at':datetime.now(timezone.utc)})
    with pytest.raises(ValidationError):PublicSource(**{**manual,'manual_reason':'corto'})


def test_product_reason_requires_ten_meaningful_characters():
    with pytest.raises(ValidationError):ProductInput(revision=1,enabled=False,reason='          ')


def test_manual_review_is_visible_in_human_audit():
    from app.audit_presentation import describe
    result=describe({'action':'brand_submission_reviewed','resource_type':'brand_reference_submission',
        'category':'references','actor_role':'platform_admin','details':{'decision':'approved','manual_verification':True,
        'manual_reason':'Verifiqué la publicación ficticia de QA.'}})
    assert 'verificación manual' in result['summary']
    assert any(change['after']=='Verifiqué la publicación ficticia de QA.' for change in result['changes'])
