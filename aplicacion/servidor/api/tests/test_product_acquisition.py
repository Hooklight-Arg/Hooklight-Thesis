from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import Mock

import pytest

from app.auth import AuthPrincipal
from app.product_acquisition import acquisition_usage, guard_has_used


PERSON = AuthPrincipal('11111111-1111-4111-8111-111111111111', 'one@example.test', None, None, 'member', True)
SUBSCRIBER = '22222222-2222-4222-8222-222222222222'
ORG = '33333333-3333-4333-8333-333333333333'


@pytest.mark.parametrize('used', [False, True])
def test_guard_installation_signal_is_all_time_and_bound_to_personal_subscription(used):
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'has_used': used}
    assert guard_has_used(connection, PERSON, {'subscriber': {'id': SUBSCRIBER}}) is used
    query, params = connection.execute.call_args.args
    assert 'personal_guard_analyses' in query and 'subscriber_id=%s' in query
    assert params == (SUBSCRIBER,)
    assert 'created_at' not in query  # An old analysis still proves prior use.


def test_organization_guard_signal_is_own_use_in_the_active_organization():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'has_used': True}
    guard_has_used(connection, replace(PERSON, organization_id=ORG), {'subscriber': {'id': SUBSCRIBER}})
    query, params = connection.execute.call_args.args
    assert 'organization_id=%s AND analyzed_by=%s' in query
    assert params == (ORG, PERSON.user_id)


def test_support_does_not_claim_client_installation_or_personal_usage():
    connection = Mock()
    support = replace(PERSON, support=True, organization_id=ORG)
    assert guard_has_used(connection, support, {}) is None
    assert acquisition_usage(connection, support, {}) == {}
    connection.execute.assert_not_called()


def test_verify_organization_usage_is_bound_to_person_and_subscriber():
    from app.academy_repository import learning_subject_hash
    from app.verify_repository import content_hash
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'has_used': True}
    result = acquisition_usage(connection, replace(PERSON, organization_id=ORG),
                               {'subscriber': {'id': SUBSCRIBER}, 'products': ['verify']})
    assert result == {'verify': {'has_used': True}}
    query, params = connection.execute.call_args.args
    assert 'visitor_hash=%s AND learning_subject_hash=%s' in query
    assert params == (content_hash('subscriber', SUBSCRIBER), learning_subject_hash(PERSON.user_id))
    assert 'created_at' not in query


def test_simulator_usage_is_only_for_the_entitled_active_organization():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'has_used': False}
    access = {'subscriber': {'id': SUBSCRIBER}, 'products': ['simulation']}
    assert acquisition_usage(connection, PERSON, access) == {}
    connection.execute.assert_not_called()
    assert acquisition_usage(connection, replace(PERSON, organization_id=ORG), access) == {'simulation': {'has_used': False}}
    assert connection.execute.call_args.args[1] == (ORG,)
    connection.reset_mock()
    assert acquisition_usage(connection, replace(PERSON, organization_id=ORG), {'products': []}) == {}
    connection.execute.assert_not_called()


def test_my_entitlements_reads_usage_with_the_same_authoritative_snapshot(monkeypatch):
    from app import entitlements
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'has_used': True}
    monkeypatch.setattr(entitlements, 'database', lambda: nullcontext(connection))
    monkeypatch.setattr(entitlements, 'snapshot', lambda c, **kw: {
        'plan': {'code': 'free'}, 'products': ['verify'], 'subscriber': {'id': SUBSCRIBER},
    })
    result = entitlements.my_entitlements(PERSON)
    assert result['usage'] == {'verify': {'has_used': True}}
