from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.auth import AuthPrincipal
from app.partner_commercial import (CommercialInput, ReferralFields, TERMS, bind_client, check_console,
                                    normalize_code, resolve_code)
from app.partner_documents import TERMS_VERSION, receipt_conditions, terms_html_sections
from app.partner_enrollment import ApplicationInput
from app.self_service import RegisterInput, OAuthStart
from app.public_contact import ContactRequest

CODE='HL-'+'A'*20
PARTNER='22222222-2222-4222-8222-222222222222'
USER='11111111-1111-4111-8111-111111111111'


@pytest.mark.parametrize('value',[CODE,CODE.lower(),' '+CODE+' '])
def test_referral_code_normalizes_for_manual_entry(value):
    assert normalize_code(value)==CODE


@pytest.mark.parametrize('value',['bad','HL-123',19,True,'https://other.example/'])
def test_malformed_codes_are_rejected(value):
    with pytest.raises((ValueError,ValidationError)):
        ReferralFields(referral_code=value)


def test_client_cannot_override_internal_commission_or_price():
    assert TERMS['referred']==dict(commission_percent=30,pays_console=False,console_monthly_usd=0)
    assert TERMS['reseller']==dict(commission_percent=50,pays_console=True,console_monthly_usd=19)
    for data in [dict(partner_type='referred',commission_percent=99),dict(partner_type='reseller',console_monthly_usd=0)]:
        with pytest.raises(ValidationError): CommercialInput(**data)
    with pytest.raises(ValidationError): RegisterInput(email='new@example.com',referral_code=CODE,discount=30)
    with pytest.raises(ValidationError): OAuthStart(browser_challenge='a'*64,intent='signup',referral_code=CODE,commission_percent=99)


def test_partner_type_is_an_explicit_required_application_choice():
    assert ApplicationInput.model_fields['partner_type'].is_required()
    assert TERMS_VERSION=='2026-11-26'
    current=terms_html_sections()
    assert '30 %' in current and '50 %' in current and 'USD 19' in current and 'precio de lista' in current
    assert '20 %' not in current
    assert '20 %' in terms_html_sections('2026-11-17')
    assert '20 %' in receipt_conditions({},'2026-11-17')
    assert '30 %' in receipt_conditions({'partner_type':'referred'},TERMS_VERSION)
    assert '50 %' in receipt_conditions({'partner_type':'reseller'},TERMS_VERSION)


def test_historical_terms_page_downloads_its_own_pdf_version(monkeypatch):
    from app import partner_enrollment
    monkeypatch.setattr(partner_enrollment,'_local',lambda:None)
    page=partner_enrollment.terms_page('2026-11-17').body.decode()
    assert '/partner/inscripcion/terminos.pdf?version=2026-11-17' in page
    assert '20 %' in page and '50 %' not in page


def test_verified_customer_attribution_is_first_assignment_only():
    c=Mock()
    c.execute.return_value.fetchone.return_value={'organization_id':PARTNER,'referral_code':CODE,'partner_type':'referred','commission_percent':30}
    bind_client(c,USER,CODE,'email')
    sql,params=c.execute.call_args.args
    assert 'ON CONFLICT(client_user_id) DO NOTHING' in sql
    assert params==(USER,PARTNER,CODE,'referred',30,'email')
    assert 'partner_clients' not in sql  # Attribution does not grant a portfolio.


def test_invalid_or_inactive_code_is_rejected_without_disclosing_internal_data():
    c=Mock();c.execute.return_value.fetchone.return_value=None
    with pytest.raises(HTTPException) as exc: resolve_code(c,CODE)
    assert exc.value.status_code==422
    assert resolve_code(c,CODE,strict=False) is None


def test_another_portfolio_is_not_available_through_commercial_profile(monkeypatch):
    from app import partner_portfolio,partner_commercial
    from app.partner_repository import PartnerRepositoryError
    def unavailable(*args): raise PartnerRepositoryError('Cartera no disponible.',404)
    monkeypatch.setattr(partner_portfolio,'resolve_portfolio',unavailable)
    with pytest.raises(HTTPException) as exc: partner_commercial.own_commercial(PARTNER,Mock())
    assert exc.value.status_code==404


@pytest.mark.parametrize('kind,expected',[('referred',['partners']),('reseller',['partners','simulation','guard','verify','academy']),(None,['partners','simulation','guard','verify','academy'])])
def test_referred_has_only_program_access_without_paid_product_grants(kind,expected):
    from app.entitlements import snapshot
    def one(row):
        result=Mock();result.fetchone.return_value=row;return result
    c=Mock()
    c.execute.side_effect=[one(dict(id='subscriber',active=True,plan_code='clients',kind='partner',organization_id=PARTNER)),
        one({'code':'clients'}),[{'code':code} for code in ['partners','simulation','guard','verify','academy']],
        one({'partner_type':kind})]
    assert snapshot(c,organization_id=PARTNER)['products']==expected


def test_trusted_oauth_signup_carries_server_bound_referral_to_new_verified_account(monkeypatch):
    from app import self_service
    from app.auth_repository import Membership
    member=Membership(USER,'client@example.com',None,None,'member',True)
    for name in ['lock_subject','lock_email']:
        monkeypatch.setattr(self_service,name,lambda *args:None)
    monkeypatch.setattr(self_service,'linked_user',lambda *args:None)
    monkeypatch.setattr(self_service,'email_owners',lambda *args:[])
    monkeypatch.setattr(self_service,'create_account',lambda *args,**kwargs:member)
    bind=Mock();monkeypatch.setattr(self_service,'bind_client',bind)
    attempt=dict(provider='google',subject='google-subject',return_to='/',email='client@example.com',trusted_email=True,signup=True,referral_code=CODE)
    connection=Mock()
    connection.execute.return_value.fetchone.return_value=None  # No original Google identity for this new customer.
    result,_=self_service.finish_attempt(connection,attempt,Mock(),'127.0.0.1')
    assert result==member
    assert bind.call_args.args[1:]==(USER,CODE,'google')
    bind.reset_mock()
    monkeypatch.setattr(self_service,'linked_user',lambda *args:{'id':USER,'email':member.email,'is_active':True})
    monkeypatch.setattr(self_service,'membership_for',lambda *args:member)
    self_service.finish_attempt(Mock(),attempt,Mock(),'127.0.0.1')
    bind.assert_not_called()  # Logging in never moves an existing account to another Partner.


def test_untrusted_oauth_email_verification_keeps_the_original_referral(monkeypatch):
    from app import self_service
    monkeypatch.setattr(self_service,'lock_subject',lambda *args:None)
    monkeypatch.setattr(self_service,'linked_user',lambda *args:None)
    monkeypatch.setattr(self_service,'email_required',lambda:None)
    queue=Mock(return_value='one-time-token');monkeypatch.setattr(self_service,'queue_verification',queue)
    attempt=dict(provider='microsoft',subject='tenant:subject',return_to='/',email='client@example.com',trusted_email=False,signup=True,referral_code=CODE,browser_challenge=b'proof')
    result,_=self_service.finish_attempt(Mock(),attempt,Mock(email='client@example.com'),'127.0.0.1')
    assert result['status']=='check_inbox'
    assert queue.call_args.kwargs['referral_code']==CODE


@pytest.mark.parametrize('method,path',[
    ('GET','/v1/partner/overview'),('GET','/v1/partner/organizations/one'),
    ('POST','/v1/partner/company-invitations'),('POST','/v1/partner/organizations/one/campaigns'),
    ('GET','/v1/partner/team'),('GET','/v1/partner/activity'),
])
def test_referred_partner_cannot_operate_clients_or_simulations(monkeypatch,method,path):
    from app import partner_commercial
    c=Mock();c.execute.return_value.fetchone.return_value={'partner_type':'referred'}
    monkeypatch.setattr(partner_commercial,'database',lambda:nullcontext(c))
    p=AuthPrincipal(USER,'partner@example.com',PARTNER,'Partner','partner_admin',True)
    with pytest.raises(HTTPException) as exc: check_console(p,path,method)
    assert exc.value.status_code==403
    for allowed in ['/v1/partner/profile','/v1/partner/commercial','/v1/partner/account','/v1/partner/portfolios']:
        check_console(p,allowed,'GET')
    c.execute.return_value.fetchone.return_value={'partner_type':'reseller'}
    check_console(p,path,method)
