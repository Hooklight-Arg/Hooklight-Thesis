from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import psycopg
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import funnel_metrics
from app.entitlements import require_available
from app.guard_repository import GuardRepositoryError, require_guard_quota
from app.main import app
from app.models import GuardQuotaResponse, VerifyQuotaResponse


def test_public_visit_records_only_fixed_counter(monkeypatch):
    calls = []
    monkeypatch.setattr(funnel_metrics, 'record_counter', lambda *args: calls.append(args))
    response = TestClient(app).post('/v1/public/funnel/visit')
    assert response.status_code == 204
    assert response.headers['cache-control'] == 'no-store'
    assert calls == [('visit', 'web')]
    assert response.content == b''


def test_counter_has_separate_commit_and_no_identity_metadata(monkeypatch):
    connection = MagicMock()
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', 'postgresql://unused')
    monkeypatch.setattr(funnel_metrics, 'connect', lambda *a, **kw: connection)
    assert funnel_metrics.record_counter('limit', 'verify')
    sql, params = connection.__enter__.return_value.execute.call_args.args
    assert params == ('limit', 'verify')
    assert 'ON CONFLICT' in sql
    connection.__exit__.assert_called_once_with(None, None, None)


def test_metrics_outage_keeps_original_quota_response_and_logs_no_secret(monkeypatch, caplog):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', 'postgresql://secret:password@unused/db')
    def fail(*a, **kw):
        raise psycopg.OperationalError('secret:password')
    monkeypatch.setattr(funnel_metrics, 'connect', fail)
    with pytest.raises(HTTPException) as error:
        require_available(VerifyQuotaResponse(plan='free', remaining=0), track=True)
    assert error.value.status_code == 429
    assert 'secret' not in caplog.text and 'password' not in caplog.text


@pytest.mark.parametrize('security,event', [(False, 'limit'), (True, 'security_limit')])
def test_verify_quota_events_distinguish_commercial_and_security(monkeypatch, security, event):
    calls = []
    monkeypatch.setattr(funnel_metrics, 'record_counter', lambda *args: calls.append(args))
    q = VerifyQuotaResponse(plan='free', remaining=0, security_limited=security,
                            next_available_at=datetime.now(timezone.utc)+timedelta(hours=1))
    with pytest.raises(HTTPException):
        require_available(q, track=True)
    assert calls == [(event, 'verify')]
    calls.clear()
    with pytest.raises(HTTPException):
        require_available(q)  # Internal usage is not an acquisition event.
    require_available(q.model_copy(update={'remaining': 1}), track=True)
    assert not calls


def test_guard_records_rejected_attempt_at_repository_quota_boundary(monkeypatch):
    calls = []
    monkeypatch.setattr(funnel_metrics, 'record_counter', lambda *args: calls.append(args))
    q = GuardQuotaResponse(limit=3, remaining=0, window_hours=168,
                           next_renewal_at=datetime.now(timezone.utc)+timedelta(hours=1))
    with pytest.raises(GuardRepositoryError) as error:
        require_guard_quota(q)
    assert error.value.status_code == 429
    assert calls == [('limit', 'guard')]
    require_guard_quota(q.model_copy(update={'remaining': 1}))
    assert calls == [('limit', 'guard')]


def test_counter_rejects_arbitrary_dimensions():
    with pytest.raises(ValueError):
        funnel_metrics.record_counter('someone@example.test', 'web')
