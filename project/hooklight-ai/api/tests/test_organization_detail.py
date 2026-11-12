from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.auth import AuthPrincipal
from app.operator_repository import OperatorRepositoryError
from app.organization_detail import RequestInput, ReviewInput, enabled, filter_generation_rows, profile_hash, read, review_changes, virtual_recipient_id


def test_detail_is_off_by_default_and_never_enabled_outside_local(monkeypatch):
    monkeypatch.delenv('HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED',raising=False)
    assert not enabled()
    monkeypatch.setenv('HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED','true')
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','production')
    assert not enabled()
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    assert enabled()


def test_tenant_cannot_select_another_organization_before_database_access():
    principal=AuthPrincipal(str(uuid4()),'analyst@example.com',str(uuid4()),'A','analyst',False)
    with pytest.raises(OperatorRepositoryError) as exc:
        with read(principal,uuid4()):pytest.fail('cross-tenant cursor yielded')
    assert exc.value.status_code==404


def test_request_contract_requires_a_real_period_and_unique_recipient_identities():
    pid=uuid4()
    body=dict(expected_version=0,start=date(2026,11,9),end=date(2026,11,27),brands=['ARCA'],participant_ids=[pid])
    assert RequestInput(**body).start< RequestInput(**body).end
    for changes in [dict(end=body['start']),dict(participant_ids=[pid,pid]),dict(brands=[]),dict(participant_ids=[])]:
        with pytest.raises(ValidationError):RequestInput(**(body|changes))


def test_company_review_does_not_accept_correction_requested_or_unknown_fields():
    body=dict(expected_version=1,expected_profile_hash='a'*64,decision='approved',checked=True,reason='Datos del formulario revisados')
    assert ReviewInput(**body).decision=='approved'
    with pytest.raises(ValidationError):ReviewInput(**(body|dict(decision='correction_requested')))
    with pytest.raises(ValidationError):ReviewInput(**(body|dict(organization_id=str(uuid4()))))


def test_review_hash_is_stable_and_changes_with_visible_data():
    assert profile_hash(dict(name='A',contact_name='B'))==profile_hash(dict(contact_name='B',name='A'))
    assert profile_hash(dict(name='A'))!=profile_hash(dict(name='B'))


def test_feature_off_does_not_query_new_sidecars_or_change_existing_generation(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED','false')
    rows=[{'participant_id':'a','authorized_brand_names':'ARCA'}]
    assert filter_generation_rows(None,'c',rows) is rows


def test_saved_selection_narrows_generation_without_mutating_signed_rows(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ORGANIZATION_DETAIL_ENABLED','true');monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    class Cursor:
        def execute(self,*args):pass
        def fetchone(self):return {'edits':{'participant_ids':['a'],'brands':['ARCA']}}
    rows=[{'participant_id':pid,'authorized_brand_names':'ARCA, Microsoft 365','system_names':['ARCA','Microsoft 365'],
           'declared_system_contexts':[{'name':'ARCA'},{'name':'Microsoft 365'}]} for pid in ['a','b']]
    result=filter_generation_rows(Cursor(),'c',rows)
    assert len(result)==1 and result[0]['participant_id']=='a'
    assert result[0]['system_names']==['ARCA'] and result[0]['authorized_brand_names']=='ARCA'
    assert rows[0]['authorized_brand_names']=='ARCA, Microsoft 365' and len(rows)==2


def test_pending_signed_recipient_identity_is_stable_and_bound_to_request():
    first,second=uuid4(),uuid4()
    assert virtual_recipient_id(first,'individual','A@EXAMPLE.COM')==virtual_recipient_id(first,'individual','a@example.com')
    assert virtual_recipient_id(first,'individual','a@example.com')!=virtual_recipient_id(second,'individual','a@example.com')


def test_default_diff_does_not_reveal_personal_addresses_or_names():
    changes=[{'section':'recipient_data','label':'email','before':'old@example.com','after':'new@example.com','scope':True},
             {'section':'organization','label':'organization_name','before':'A','after':'B'}]
    safe=review_changes(changes)
    assert 'example.com' not in str(safe) and safe[1]['after']=='B'
    assert changes[0]['after']=='new@example.com'
