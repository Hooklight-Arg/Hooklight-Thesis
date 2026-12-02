"""Read-only regression check for a disposable, unsent Mailgun detail fixture.

Requires HOOKLIGHT_DATABASE_URL with a hooklight_qa_* database and an approved
one-intention campaign. Does not send, change the clock, create data or migrate.
"""
import argparse
import json
import os
from datetime import timedelta

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--campaign-id', required=True)
    args = parser.parse_args()
    dsn = os.environ['HOOKLIGHT_DATABASE_URL']
    assert conninfo_to_dict(dsn).get('dbname', '').startswith('hooklight_qa_'), 'Disposable QA database required'
    checks = []
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        connection.read_only = True
        with connection.cursor() as cursor:
            cursor.execute('SELECT * FROM campaigns WHERE id=%s', (args.campaign_id,))
            campaign = cursor.fetchone()
            assert campaign and campaign['execution_mode'] == 'local_live_test'
            cursor.execute('SELECT count(*) AS count FROM campaign_execution_units WHERE campaign_id=%s', (args.campaign_id,))
            assert cursor.fetchone()['count'] == 0, 'Use an unsent fixture'
            cursor.execute('SELECT * FROM campaign_schedule_intentions WHERE campaign_id=%s ORDER BY position', (args.campaign_id,))
            intentions = cursor.fetchall()
            assert len(intentions) == 1, 'Use a one-intention fixture'
            intention = intentions[0]
            actor = campaign['activation_approved_by']
            assert actor
            cursor.execute('SET LOCAL ROLE hooklight_rls_runtime')
            cursor.execute("SELECT set_config('hooklight.organization_id',%s,true),set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)",
                           (str(campaign['organization_id']), str(actor)))
            cursor.execute('SELECT hooklight_detail_policy_enabled(%s) AS policy,hooklight_detail_editable(%s) AS editorial',
                           (args.campaign_id, args.campaign_id))
            predicates = cursor.fetchone()
            assert predicates['policy'] and not predicates['editorial']
            checks.append('live policy applies without unlocking editorial writes')
            params = [args.campaign_id, intention['participant_id'], intention['email_id'], intention['scheduled_for'],
                      json.dumps(intention['document'])]
            statement = 'SELECT hooklight_validate_detail_intention(%s,%s,%s,%s,%s::jsonb)'
            cursor.execute(statement, params)
            checks.append('approved live intention accepted under runtime RLS role')
            from uuid import uuid4
            from zoneinfo import ZoneInfo
            local = intention['scheduled_for'].astimezone(ZoneInfo('America/Argentina/Buenos_Aires'))
            sunday = (local - timedelta(days=local.weekday()) + timedelta(days=6)).replace(hour=13, minute=0, second=0, microsecond=0)
            for label, changed in (
                ('unapproved recipient rejected', {1: uuid4()}),
                ('outside preferred window rejected', {3: local.replace(hour=0, minute=0, second=0, microsecond=0)}),
                ('weekend rejected', {3: sunday}),
            ):
                invalid = params.copy()
                for position, value in changed.items():
                    invalid[position] = value
                try:
                    with connection.transaction():
                        cursor.execute(statement, invalid)
                except psycopg.errors.CheckViolation:
                    checks.append(label)
                else:
                    raise AssertionError(label)
    print(json.dumps({'read_only': True, 'campaign_id': args.campaign_id, 'checks': checks}))


if __name__ == '__main__':
    main()
