from copy import deepcopy
from contextlib import nullcontext
from datetime import date, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from app.authorization_renewals import RenewalInput, SECTIONS, section_changes, validate_confirmations, capability
from app import authorization_renewals
from app.auth import AuthPrincipal
from app.operator_repository import OperatorRepositoryError


@pytest.mark.parametrize('statuses,expected', [
    ([], 'awaiting_first_completion'),
    ([('draft', False), ('archived', True)], 'awaiting_first_completion'),
    ([('completed', False), ('running', False)], 'running'),
    ([('scheduled', True)], 'running'),
    ([('completed', False), ('scheduled', False)], 'eligible'),
])
def test_renewal_availability(statuses, expected):
    campaigns = [dict(status=status, is_active=active) for status, active in statuses]
    assert authorization_renewals.renewal_availability(campaigns) == expected


@pytest.mark.parametrize('status,message', [
    ('draft', 'Disponible cuando termine la primera simulación.'),
    ('running', 'La empresa tiene una simulación en curso.'),
])
def test_issue_link_rejects_ineligible_organization_before_issuing(monkeypatch, status, message):
    class Connection:
        def execute(self, sql, _params):
            assert 'hooklight_issue_renewal_link' not in sql
            return self

        def fetchone(self):
            return {'visible': True}

        def fetchall(self):
            return [{'status': status, 'is_active': False}]

    actor = AuthPrincipal(str(uuid4()), 'admin@example.test', None, None, 'platform_admin', False)
    monkeypatch.setattr(authorization_renewals, '_command', lambda *_a, **_kw: nullcontext(Connection()))
    with pytest.raises(OperatorRepositoryError, match=message) as error:
        authorization_renewals.issue_link(actor, uuid4())
    assert error.value.status_code == 409


def renewal_fixture():
    return dict(submission_key=str(uuid4()), organization_name='Cooperativa Ejemplo', organization_sector='Educación',
                organization_country='Argentina', organization_province='Mendoza', organization_department='Capital',
                organization_domain=None, organization_domains=[], email_setup_type='external_service', recipient_mode='individual',
                contact_name='Ana Ejemplo', contact_role='Directora', contact_email='ana@example.org', contact_phone=None,
                participants=[dict(participant_id=str(uuid4()), first_name='Eva', last_name='Ejemplo', email='eva@example.org', area='Soporte', role='Analista', age="26-35", location=None)], shared_mailboxes=[],
                systems=[dict(system_id=str(uuid4()), name='Portal Ejemplo', sector='Educación', declared_usage='Portal de uso interno', visibility='commercial_internal_use')],
                allowed_start_date=(date.today()+timedelta(days=2)).isoformat(), allowed_end_date=(date.today()+timedelta(days=7)).isoformat(),
                campaign_goal='Concientización', authorization_confirmed=True, detailed_information_opened=True, information_acknowledged=True,
                confirmations={k:'same' for k in [*SECTIONS,'recipient_count']}, instrument_reviewed=True, final_signature_confirmation=True)


def test_period_consent_and_signature_are_always_new_not_scope_changes():
    p=renewal_fixture();q=deepcopy(p);q['allowed_end_date']=(date.today()+timedelta(days=10)).isoformat()
    assert validate_confirmations(p,q,p['confirmations'])==[]


@pytest.mark.parametrize('field',['authorization_confirmed','instrument_reviewed','final_signature_confirmation','information_acknowledged','detailed_information_opened'])
def test_each_new_acceptance_is_required(field):
    p=renewal_fixture();p[field]=False
    with pytest.raises(ValidationError):RenewalInput.model_validate(p)


def test_omitted_confirmation_is_rejected():
    p=renewal_fixture();del p['confirmations']['recipient_count']
    with pytest.raises(ValidationError):RenewalInput.model_validate(p)


def test_same_cannot_hide_address_change_and_recipient_id_survives():
    p=renewal_fixture();q=deepcopy(p);q['participants'][0]['email']='eva@example.com'
    with pytest.raises(OperatorRepositoryError):validate_confirmations(p,q,p['confirmations'])
    q['confirmations']['recipient_data']='update'
    diff=validate_confirmations(p,q,q['confirmations'])
    assert diff==[dict(section='recipient_data',label='email',before='eva@example.org',after='eva@example.com',scope=True)]


def test_remove_and_add_require_count_decision_even_when_total_is_equal():
    p=renewal_fixture();q=deepcopy(p);q['participants'][0]['participant_id']=None
    with pytest.raises(OperatorRepositoryError):validate_confirmations(p,q,p['confirmations'])
    q['confirmations']['recipient_count']='update'
    assert [x['label'] for x in validate_confirmations(p,q,q['confirmations'])]==['Dar de baja','Agregar']


def test_foreign_or_duplicate_recipient_identity_is_rejected():
    p=renewal_fixture()
    for entries in [[{**p['participants'][0],'participant_id':str(uuid4())}],p['participants']*2]:
        q={**p,'participants':entries}
        with pytest.raises(OperatorRepositoryError):section_changes(p,q)


def test_system_removal_is_scope_change_and_purpose_is_not():
    p=renewal_fixture();q=deepcopy(p);q['systems']=[];q['campaign_goal']='Nueva finalidad'
    diff=section_changes(p,q)
    assert any(x['section']=='systems' and x['scope'] for x in diff)
    assert any(x['section']=='purpose' and not x['scope'] for x in diff)


@pytest.mark.parametrize('header',[None,'Bearer arbitrary','Renewal '+('a'*100)])
def test_public_prefill_requires_private_capability(header):
    with pytest.raises(OperatorRepositoryError):capability(header)
