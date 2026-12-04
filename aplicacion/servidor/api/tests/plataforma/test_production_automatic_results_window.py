"""The automatic worker must obey the same production observation window as HTTP."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize('offset,expected', [(-1, False), (0, True), (1, True)])
def test_automatic_closure_waits_for_campaign_end_when_grace_expires_first(monkeypatch, offset, expected):
    from app import administrative_notifications, authority_notifications, campaign_schedule_repository as repository
    end = datetime(2026, 12, 8, 20, tzinfo=timezone.utc)
    source = dict(campaign_id='synthetic-window', organization_id='synthetic-org', authorization_id='synthetic-auth',
        start_date=end-timedelta(days=6), end_date=end, last_sent_at=end-timedelta(days=5), results_grace_hours=72,
        pending_execution=False, results_closed_at=None, tracking_status='open', status='running')
    statements = []
    class Connection:
        def execute(self, sql, params=None):
            statements.append((sql, params))
            return SimpleNamespace(fetchall=lambda: [dict(source)] if sql.startswith(repository.AUTHORITY_SOURCE) else [],
                                   fetchone=lambda: {'status':'running'})
    @contextmanager
    def connection():
        yield Connection()
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT', 'production')
    monkeypatch.setenv('HOOKLIGHT_PRODUCTION_CAMPAIGNS_ENABLED', 'true')
    monkeypatch.setattr(administrative_notifications, 'connection', connection)
    monkeypatch.setattr(authority_notifications, 'eligible_context', lambda _: None)
    monkeypatch.setattr(repository, 'authority_context', lambda *args: dict(source))
    repository.sync_authority_notification_jobs(end+timedelta(seconds=offset))
    closures = [params for sql,params in statements if sql.startswith('UPDATE campaigns SET')]
    assert bool(closures) is expected
    if expected:
        assert closures[0][0] == end and closures[0][1] == end
