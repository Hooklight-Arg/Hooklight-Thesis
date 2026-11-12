"""Read-only evidence for the installed LOCAL fictional circuit; no secrets saved."""
import json
import os
import sys
from datetime import timezone
from pathlib import Path

sys.path.insert(0, '/app')
import psycopg
from psycopg.rows import dict_row
from app.auth import issue_access_token, AuthPrincipal
from app.auth_repository import Membership
from app.operator_repository import load_campaign_monitoring
from app.runtime_config import is_local_environment, is_local_safe_mode


def main():
    assert is_local_environment() and is_local_safe_mode()
    assert os.environ['HOOKLIGHT_EMAIL_TRANSPORT'] == 'mailpit'
    assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'] == 'false'
    evidence = json.loads(Path(sys.argv[1]).read_text())
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
        c.read_only = True
        user = c.execute("""SELECT u.id::text,u.email FROM app_users u
            JOIN organization_memberships m ON m.user_id=u.id
            WHERE u.is_active AND m.is_active AND m.role='platform_admin'
            ORDER BY u.id LIMIT 1""").fetchone()
        assert user
        membership = Membership(user['id'], user['email'], None, None, 'platform_admin', False)
        if '--token-only' in sys.argv:
            # The host harness captures stdout directly and pipes it to Node stdin.
            print(issue_access_token(membership, lifetime=600))
            return
        results = []
        for case in evidence['cases']:
            principal = AuthPrincipal(user['id'], user['email'], evidence['organization'],
                                      'Laboratorio ficticio Faro', 'platform_admin', False)
            report = load_campaign_monitoring(principal, case['campaign'])
            assert report['campaign']['status'] == 'completed'
            assert report['transports'] == [{'transport': 'mailpit', 'count': 2}]
            counts = {event['event_type']: event['events'] for event in report['events']}
            assert counts == {'click': 2, 'open': 2, 'sent': 2}
            for event in report['event_times']:
                original = c.execute("""SELECT min(event_time) AS first_at,max(event_time) AS last_at
                    FROM events WHERE campaign_id=%s AND event_type=%s""",
                    (case['campaign'], event['event_type'])).fetchone()
                for key in ('first_at', 'last_at'):
                    assert event[key] == original[key].replace(tzinfo=timezone.utc)
                    assert event[key] <= report['campaign']['results_closed_at']
            revision = c.execute('SELECT document FROM campaign_email_revisions WHERE id=%s',
                                 (case['revision'],)).fetchone()['document']
            assert revision['provider'] == 'groq' and revision['origin'] == 'ai_provider'
            results.append({'campaign': case['campaign'], 'events': counts,
                            'transport': 'mailpit', 'groq_model': revision['model'],
                            'event_timezone': 'UTC_explicit', 'closed': True})
        print(json.dumps({'result': 'PASS', 'cases': results, 'writes': 0}))


if __name__ == '__main__':
    main()
