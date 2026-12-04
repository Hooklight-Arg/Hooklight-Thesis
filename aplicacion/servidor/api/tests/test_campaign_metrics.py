import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.campaign_metrics import aggregate_metrics
from app.auth import issue_access_token
from app.auth_repository import Membership
from app.main import app

NOW = datetime(2026, 10, 5, 12, tzinfo=timezone.utc)
ORG, EMAIL_A, EMAIL_C, REV_A1, REV_A2, REV_C4 = [str(uuid4()) for _ in range(6)]
CAMPAIGN = {'id': 'x', 'start_date': NOW-timedelta(days=2), 'end_date': NOW, 'observed_until': NOW}


def delivery(eid=EMAIL_A, rid=REV_A2, number=2, did=None, shared=False):
    return dict(delivery_id=did or uuid4(), participant_id=uuid4(), status='sent', scheduled_for=NOW-timedelta(days=1),
                sent_at=NOW-timedelta(hours=2), email_id=eid, revision_id=rid, revision_number=number,
                email_name='Acceso al portal', recipient_key='private@example.test', recipient_type='shared_mailbox' if shared else 'individual')


def event(d, kind='open', at=None, linked=True):
    return dict(event_id=uuid4(), delivery_id=d['delivery_id'] if linked else None, user_id=d['participant_id'],
                email_id=d['email_id'] if linked else None, revision_id=d['revision_id'] if linked else None,
                event_type=kind, event_at=at or NOW-timedelta(hours=1))


def rate(metrics, metric='opened_unique', unit='deliveries', population='accepted'):
    return next(r for r in metrics['rates'] if (r['metric'], r['unit'], r['population']) == (metric, unit, population))


def test_campaign_union_revisions_legacy_raw_events_and_private_keys():
    a1, a2, c = delivery(rid=REV_A1, number=1), delivery(), delivery(EMAIL_C, REV_C4, 4, shared=True)
    unknown = delivery(None, None, None)
    es = [event(a1), event(a1), event(a2, 'click'), event(c), event(c, 'click'), event(unknown), event(c, linked=False)]
    rs = [dict(delivery_id=a1['delivery_id'],email_id=EMAIL_A,revision_id=REV_A1,event_type='delivered',received_at=NOW-timedelta(hours=1))]
    result = aggregate_metrics(ORG, CAMPAIGN, [a1, a2, c, unknown], es, rs)
    total = result['total']
    assert rate(total)['attribution'] == 'mixed'
    assert total['delivery_count'] == 4 and total['events']['open']['events'] == 5
    assert total['unique_recipients'] == 1  # The same address across all dimensions.
    assert rate(total, unit='unique_recipients')['denominator'] == 1
    assert rate(total)['numerator'] == 4  # Click-only a2 implies opening; repeated evidence is one delivery.
    assert total['delivered_deliveries'] == 1
    assert result['legacy_unattributed']['delivery_count'] == 1
    assert result['legacy_unattributed']['events']['open']['events'] == 2
    a = next(e for e in result['emails'] if e['email_id'] == EMAIL_A)
    assert [r['number'] for r in a['revisions']] == [1, 2]
    assert a['metrics']['delivery_count'] == 2
    assert a['revisions'][0]['metrics']['events']['open']['events'] == 2
    assert a['revisions'][1]['metrics']['events']['click']['events'] == 1
    assert sum(e['metrics']['events'].get('open', {}).get('events', 0) for e in result['emails']) + result['legacy_unattributed']['events']['open']['events'] == total['events']['open']['events']
    encoded = json.dumps(result, default=str)
    assert 'private@example.test' not in encoded and str(c['participant_id']) not in encoded


def test_same_cohort_period_delivered_and_shared_denominators_zero_is_unavailable():
    a, c = delivery(), delivery(EMAIL_C, REV_C4, 4, shared=True)
    c['sent_at'] = None; c['status'] = 'claimed'
    es = [event(a, at=NOW-timedelta(days=4)), event(c, 'click'), event(a, 'click', NOW+timedelta(hours=1))]
    result = aggregate_metrics(ORG, CAMPAIGN, [a, c], es, [])
    assert rate(result['total'])['numerator'] == 0
    assert rate(result['total'], 'clicked_unique')['numerator'] == 0
    assert rate(result['total'], unit='shared_mailboxes')['percent'] is None
    assert rate(result['total'], population='delivered')['denominator'] == 0
    assert result['total']['events']['click']['events'] == 2  # Raw evidence is retained.
    assert all(r['numerator'] <= r['denominator'] for r in result['total']['rates'])


def test_missing_legacy_period_is_not_invented():
    result = aggregate_metrics(ORG, {**CAMPAIGN, 'start_date': None}, [], [], [])
    assert result['total']['rates'] == []


@pytest.mark.parametrize('shared', [False, True])
def test_click_only_implies_opening_for_every_dimension_population_and_unit(shared):
    d = delivery(shared=shared)
    events = [event(d, 'click'), event(d, 'click')]
    receipts = [dict(delivery_id=d['delivery_id'],email_id=d['email_id'],revision_id=d['revision_id'],
                     event_type='delivered',received_at=NOW-timedelta(hours=1))]
    result = aggregate_metrics(ORG, CAMPAIGN, [d], events, receipts)
    dimensions = [result['total'], result['emails'][0]['metrics'], result['emails'][0]['revisions'][0]['metrics']]
    for metrics in dimensions:
        assert metrics['events'].get('open', {}).get('events', 0) == 0  # No fabricated pixel event.
        assert metrics['events']['click']['events'] == 2
        for click in (r for r in metrics['rates'] if r['metric'] == 'clicked_unique'):
            opened = rate(metrics, unit=click['unit'], population=click['population'])
            assert opened['denominator'] == click['denominator']
            assert opened['numerator'] == click['numerator']
            assert opened['percent'] == click['percent'] == (100 if click['denominator'] else None)


def test_opening_is_union_of_disjoint_openers_clickers_and_overlap_not_max_or_sum():
    a, b, c = delivery(), delivery(), delivery(None, None, None)
    b['recipient_key'] = 'second@example.test'
    c['recipient_key'] = 'third@example.test'
    events = [event(a), event(a), event(b, 'click'), event(b, 'click'), event(c), event(c, 'click')]
    result = aggregate_metrics(ORG, CAMPAIGN, [a,b,c], events, [])
    assert rate(result['total'], unit='unique_recipients')['numerator'] == 3
    assert rate(result['total'], 'clicked_unique', unit='unique_recipients')['numerator'] == 2
    assert rate(result['legacy_unattributed'])['percent'] == 100
    assert result['total']['events']['open']['events'] == 3
    assert result['total']['events']['click']['events'] == 3


def test_click_outside_period_or_without_matching_delivery_does_not_infer_opening():
    d = delivery()
    events = [event(d,'click',at=NOW+timedelta(seconds=1)),event(d,'click',linked=False)]
    result = aggregate_metrics(ORG,CAMPAIGN,[d],events,[])
    assert rate(result['total'])['percent'] == 0
    assert rate(result['total'],'clicked_unique')['percent'] == 0


@pytest.mark.parametrize('origins,expected', [([('manual',None)],'Edicion manual'),
    ([('ai_provider','openai')],'IA mediante openai'), ([('offline_fallback',None)],'Fallback local')])
def test_pdf_generation_label_observes_executed_origin_provider(origins,expected):
    from app.final_report import _executed_generation_label
    assert expected in _executed_generation_label(origins)


def test_all_legacy_campaign_is_not_mixed_or_explicit():
    d = delivery(None,None,None)
    result = aggregate_metrics(ORG,CAMPAIGN,[d],[event(d)],[])
    assert rate(result['total'])['attribution'] == 'legacy_unattributed'


@pytest.mark.parametrize('role', ['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_monitoring_roles_and_typed_canonical_filters(monkeypatch, role):
    calls = []
    monkeypatch.setattr('app.main.load_campaign_monitoring', lambda p, c, **kw: calls.append(kw) or {'metrics': {}})
    headers = {'Authorization': 'Bearer '+issue_access_token(Membership(str(uuid4()),'qa@example.test',ORG,'Synthetic',role,False))}
    response = TestClient(app).get(f'/v1/operator/campaigns/x/monitoring?email_id={EMAIL_A}&revision_id={REV_A2}', headers=headers)
    assert response.status_code == (200 if role in {'platform_admin','campaign_manager','approver','analyst'} else 403)
    if response.status_code == 200:
        assert str(calls[0]['email_id']) == EMAIL_A and str(calls[0]['revision_id']) == REV_A2
        assert TestClient(app).get('/v1/operator/campaigns/x/monitoring?email_id=forged',headers=headers).status_code == 422


def test_revocation_and_missing_jwt(monkeypatch):
    assert TestClient(app).get('/v1/operator/campaigns/x/monitoring').status_code == 401
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda p: None)
    headers = {'Authorization': 'Bearer '+issue_access_token(Membership(str(uuid4()),'qa@example.test',ORG,'Synthetic','analyst',False))}
    assert TestClient(app).get('/v1/operator/campaigns/x/monitoring',headers=headers).status_code == 401
