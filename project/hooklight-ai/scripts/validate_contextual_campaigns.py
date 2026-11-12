"""B03 PostgreSQL/API proof in a disposable DB; --apply-local applies only 034.

No provider or transport is called. Existing LOCAL evidence is compared by hash.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

MIGRATION = '034_create_contextual_campaigns.sql'
TABLES = ('organizations', 'organization_authorizations', 'organization_memberships', 'participants',
          'intake_submissions', 'campaigns', 'ai_campaign_drafts', 'campaign_deliveries', 'events',
          'live_test_runs', 'live_test_send_guard', 'live_test_authorizations', 'security_audit_logs',
          'organization_classifications', 'organization_classification_history')


def snapshot(connection, tables=TABLES):
    result = {}
    for table in tables:
        rows = connection.execute(sql.SQL('SELECT row_to_json(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
        result[table] = {'count': len(rows), 'sha256': hashlib.sha256('\n'.join(row[0] for row in rows).encode()).hexdigest()}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--apply-local', action='store_true')
    parser.add_argument('--runtime-http', action='store_true', help='Use an isolated LOCAL HTTP runtime against the disposable DB, without lifespan workers')
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / 'api'))
    source = os.environ['HOOKLIGHT_DATABASE_URL']
    config = conninfo_to_dict(source)
    migration = (args.root / 'sql/schema' / MIGRATION).read_text(encoding='utf-8')
    if args.apply_local:
        if config.get('dbname') != 'hooklight_app' or os.environ.get('HOOKLIGHT_ENVIRONMENT') != 'local':
            raise RuntimeError('Only LOCAL hooklight_app is authorized')
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute("SET LOCAL lock_timeout='5s'")
            for table in TABLES:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before = snapshot(c)
            checksum = hashlib.sha256(migration.encode()).hexdigest()
            name = 'schema/' + MIGRATION
            stored = c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s', (name,)).fetchone()
            if stored and stored[0] != checksum:
                raise RuntimeError('Refuse rewrite of applied migration')
            if not stored:
                c.execute(migration)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)', (name, checksum))
            assert snapshot(c) == before, 'Historical evidence changed; rollback'
            assert c.execute("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname='campaign_creation_requests'").fetchone() == (True,)
        print(json.dumps({'migration': name, 'applied': not bool(stored), 'historical_unchanged': True, 'snapshot': before}))
        return
    dbname = 'hooklight_qa_b03_' + uuid4().hex[:12]
    admin = make_conninfo(**{**config, 'dbname': 'postgres'})
    target = make_conninfo(**{**config, 'dbname': dbname})
    if source.startswith(('postgresql://', 'postgres://')):
        target = urlunsplit(urlsplit(source)._replace(path='/' + dbname))
    created = False
    server = None
    client = None
    checks = []
    with psycopg.connect(source) as c:
        real_before = snapshot(c, TABLES + ('campaign_creation_requests', 'app_users'))
    try:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
            created = True
        a, b = uuid4(), uuid4()
        auth_a, auth_b = uuid4(), uuid4()
        roles = ['platform_admin', 'campaign_manager', 'approver', 'analyst', 'member', 'partner_admin', 'partner_manager', 'partner_analyst']
        users = {role: uuid4() for role in roles}
        with psycopg.connect(target) as c:
            for path in sorted((args.root / 'sql/schema').glob('*.sql')):
                if path.name < MIGRATION:
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root / 'sql/views').glob('*.sql')):
                c.execute(path.read_text(encoding='utf-8'))
            for org, label in [(a, 'AXION energy'), (b, 'Organización B')]:
                c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,%s,'Synthetic')", (org, label))
            for role, user in users.items():
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')", (user, role + '@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)', (uuid4(), user, a, role))
            for org, auth in [(a, auth_a), (b, auth_b)]:
                c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                    authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,notes)
                    VALUES(%s,%s,'Ana','Pérez','Dirección','ana@example.com','simulacion_controlada_de_phishing',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days','Concientización preventiva')""", (auth, org))
                c.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,operator_review_status)
                    VALUES(%s,%s,'Ana Pérez','Dirección','ana@example.com','{}','completed','approved')""", (auth, org))
                c.execute("""INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,created_at)
                    VALUES(%s,'Campaña histórica',%s,%s,'completed',false,NULL)""", ('legacy-' + str(org), org, auth))
            assert c.execute('SELECT count(*) FROM campaigns WHERE created_at IS NULL').fetchone()[0] == 2
            baseline = snapshot(c)
            c.execute(migration)
            c.execute(migration)
            assert snapshot(c) == baseline
            assert c.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname='campaign_creation_requests'").fetchone() == (True, True)
            assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone() == (False, False)
            assert c.execute("SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='v' AND NOT ('security_invoker=true'=ANY(COALESCE(reloptions,'{}')))").fetchone()[0] == 0
        checks += ['incremental_repeatable_migration_preserves_history', 'force_rls_runtime_no_bypass', 'invoker_views']
        os.environ['HOOKLIGHT_DATABASE_URL'] = target
        os.environ['HOOKLIGHT_AUTH_SIGNING_SECRET'] = 'synthetic-b03-only-signing-key-at-least-32-bytes'
        from app.auth import AuthPrincipal, issue_access_token
        from app.auth_repository import Membership
        from app.campaign_creation import CampaignCreateInput, create_context_campaign, list_context_campaigns
        from app.operator_repository import OperatorRepositoryError, list_intake_submissions, load_intake_submission, load_campaign_monitoring
        from app.main import app
        if args.runtime_http:
            import httpx
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            server = subprocess.Popen(
                [sys.executable, '-m', 'uvicorn', 'app.main:app', '--app-dir', str(args.root / 'api'),
                 '--host', '127.0.0.1', '--port', str(port), '--lifespan', 'off', '--no-access-log'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            client = httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=10, trust_env=False)
            deadline = time.monotonic() + 15
            while True:
                try:
                    ready = client.get('/health/ready')
                    assert ready.status_code == 200, ready.text
                    break
                except httpx.ConnectError:
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('Isolated LOCAL HTTP runtime did not become ready')
                    time.sleep(0.1)
            assert client.get('/operator/campaign-create.js').status_code == 200
            checks.append('local_http_runtime_ready_and_asset_no_lifespan_workers')
        else:
            from fastapi.testclient import TestClient
            client = TestClient(app)  # no lifespan: never starts background workers
        actor = AuthPrincipal(str(users['campaign_manager']), 'campaign_manager@example.com', str(a), 'AXION energy', 'campaign_manager', False)
        def headers(role='campaign_manager'):
            member = Membership(str(users[role]), role + '@example.com', str(a), 'AXION energy', role, False)
            return {'Authorization': 'Bearer ' + issue_access_token(member)}
        def payload(name='Concientización Octubre 2026', auth=auth_a, key=None):
            return {'name': name, 'authorization_id': str(auth), 'idempotency_key': str(key or uuid4())}
        endpoint = f'/v1/operator/organizations/{a}/campaigns'
        options = client.get(f'/v1/operator/organizations/{a}/campaign-options', headers=headers())
        assert options.status_code == 200 and [r['id'] for r in options.json()['authorizations']] == [str(auth_a)]
        request = payload()
        first = client.post(endpoint, headers=headers(), json=request)
        assert first.status_code == 201, first.text
        first_id = first.json()['campaign']['id']
        again = client.post(endpoint, headers=headers(), json=request)
        assert again.json()['replayed'] and again.json()['campaign']['id'] == first_id
        assert client.post(endpoint, headers=headers(), json={**request, 'name': 'Otra'}).status_code == 409
        second = client.post(endpoint, headers=headers('platform_admin'), json=payload('Concientización Noviembre 2026'))
        assert second.status_code == 201 and second.json()['campaign']['id'] != first_id
        campaigns = client.get(endpoint, headers=headers()).json()['items']
        assert len(campaigns) == 3 and {item['organization_id'] for item in campaigns} == {str(a)}
        assert {item['name'] for item in campaigns} == {'Campaña histórica', 'Concientización Octubre 2026', 'Concientización Noviembre 2026'}
        assert all(not item['is_active'] for item in campaigns)
        checks += ['api_human_names_multiple_campaigns', 'persisted_context_list', 'same_key_replay_different_payload_conflict', 'admin_and_manager_allowed']
        for role in roles[2:]:
            assert client.post(endpoint, headers=headers(role), json=payload()).status_code == 403
        assert client.post(endpoint, json=payload()).status_code == 401
        assert client.post(endpoint, headers=headers(), json=payload(' ')).status_code == 422
        assert client.post(endpoint, headers=headers(), json=payload(auth=auth_b)).status_code == 404
        assert client.post(f'/v1/operator/organizations/{b}/campaigns', headers=headers(), json=payload(auth=auth_b)).status_code == 403
        assert client.get(f'/v1/operator/organizations/{b}/campaigns', headers=headers()).status_code == 403
        missing_actor = replace(actor, organization_id=str(uuid4()))
        try:
            create_context_campaign(missing_actor, missing_actor.organization_id, CampaignCreateInput(**payload()))
        except OperatorRepositoryError as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError('Missing organization accepted')
        checks += ['all_unauthorized_roles_denied', 'jwt_required', 'invalid_name', 'cross_org_authorization_and_target_denied', 'missing_organization']
        # Real membership resolution, including revocation, not a TestClient auth double.
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s', (users['campaign_manager'],))
        assert client.get(endpoint, headers=headers()).status_code == 401
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s', (users['campaign_manager'],))
        checks.append('real_membership_revocation')
        # One durable receipt/one audit under concurrent requests.
        concurrent = CampaignCreateInput(**payload('Simulación Portal Interno'))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: create_context_campaign(actor, a, concurrent), range(4)))
        assert len({r['campaign']['id'] for r in results}) == 1 and sum(not r['replayed'] for r in results) == 1
        intakes = list_intake_submissions(actor)
        assert len(intakes) == 1 and intakes[0]['campaign_id'] == 'legacy-' + str(a)
        assert load_intake_submission(actor, str(auth_a))['intake']['campaign_id'] == 'legacy-' + str(a)
        assert load_campaign_monitoring(actor, 'legacy-' + str(a))['campaign']['name'] == 'Campaña histórica'
        checks += ['concurrent_retries_atomic', 'intake_listing_not_multiplied', 'legacy_detail_and_monitoring']
        with psycopg.connect(target) as c:
            assert c.execute('SELECT created_at FROM campaigns WHERE id=%s', ('legacy-' + str(a),)).fetchone() == (None,)
            assert c.execute('SELECT created_at FROM campaigns WHERE id=%s', (first_id,)).fetchone()[0] is not None
        checks.append('legacy_null_date_selected_by_both_intake_joins')
        for column, value in [('authorization_confirmed', False), ('accepts_no_real_credentials', False), ('accepts_educational_use', False), ('accepts_aggregate_reporting', False), ('accepts_data_minimization', False)]:
            with psycopg.connect(target) as c:
                c.execute(sql.SQL('UPDATE organization_authorizations SET {}=%s WHERE id=%s').format(sql.Identifier(column)), (value, auth_a))
            try:
                create_context_campaign(actor, a, CampaignCreateInput(**payload()))
            except OperatorRepositoryError as exc:
                assert exc.status_code == 409
            else:
                raise AssertionError('Missing consent accepted')
            with psycopg.connect(target) as c:
                c.execute(sql.SQL('UPDATE organization_authorizations SET {}=true WHERE id=%s').format(sql.Identifier(column)), (auth_a,))
        with psycopg.connect(target) as c:
            c.execute("UPDATE intake_submissions SET operator_review_status='pending' WHERE id=%s", (auth_a,))
        assert client.get(f'/v1/operator/organizations/{a}/campaign-options', headers=headers()).json()['authorizations'] == []
        with psycopg.connect(target) as c:
            c.execute("UPDATE intake_submissions SET operator_review_status='approved' WHERE id=%s", (auth_a,))
            c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()-INTERVAL '1 second' WHERE id=%s", (auth_a,))
        assert client.get(f'/v1/operator/organizations/{a}/campaign-options', headers=headers()).json()['authorizations'] == []
        checks += ['consent_flags_required', 'unapproved_or_expired_authorization_not_offered']
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(b),))
            assert c.execute('SELECT campaign_id FROM campaign_creation_requests').fetchall() == []
            assert c.execute('SELECT id FROM campaigns').fetchall() == [('legacy-' + str(b),)]
            assert c.execute('UPDATE campaigns SET name=name WHERE id=%s RETURNING id', (first_id,)).fetchall() == []
        def denied(statement, params, code):
            with psycopg.connect(target) as c:
                c.execute('SET LOCAL ROLE hooklight_rls_runtime')
                c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(a),))
                try:
                    c.execute(statement, params)
                except psycopg.Error as exc:
                    assert exc.sqlstate == code, (exc.sqlstate, str(exc))
                else:
                    raise AssertionError('Invalid SQL succeeded')
                c.rollback()
        denied('INSERT INTO campaigns(id,name,organization_id,is_active) VALUES(%s,\'Cross\',%s,false)', (str(uuid4()), b), '42501')
        denied('DELETE FROM campaign_creation_requests', (), '42501')
        denied("UPDATE campaigns SET status='running' WHERE id=%s", (first_id,), '23514')
        denied('UPDATE campaigns SET authorization_id=%s WHERE id=%s', (auth_b, first_id), '23503')
        checks += ['rls_read_update_insert_isolation', 'receipts_cannot_be_deleted_by_runtime', 'new_execution_gate', 'composite_authorization_integrity']
        with psycopg.connect(target) as c:
            after = snapshot(c)
            for table in TABLES:
                if table not in {'campaigns', 'security_audit_logs', 'organization_authorizations'}:
                    assert after[table] == baseline[table], table
            assert after['campaigns']['count'] == baseline['campaigns']['count'] + 3
            assert after['security_audit_logs']['count'] == baseline['security_audit_logs']['count'] + 3
            assert c.execute('SELECT count(*) FROM campaign_creation_requests').fetchone()[0] == 3
        checks += ['no_organization_or_membership_creation', 'no_deliveries_events_live_runs_or_guards_changed', 'one_audit_per_creation']
        with psycopg.connect(source) as c:
            assert snapshot(c, TABLES + ('campaign_creation_requests', 'app_users')) == real_before
        checks.append('real_local_database_unchanged')
        print(json.dumps({'checks': checks, 'passed': len(checks), 'temporary_database': dbname,
                          'runtime_http': args.runtime_http, 'real_local_unchanged': True,
                          'preserved_real_tables': len(real_before), 'legacy_created_at': None,
                          'organization_id': str(a), 'campaign_id': first_id,
                          'campaign_name': first.json()['campaign']['name'], 'listed_campaigns': len(campaigns)}))
    finally:
        if client is not None:
            client.close()
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        os.environ['HOOKLIGHT_DATABASE_URL'] = source
        if created:
            with psycopg.connect(admin, autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('temporary_database_removed=ok')


if __name__ == '__main__':
    main()
