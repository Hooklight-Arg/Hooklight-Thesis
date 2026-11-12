"""Bounded B04 PostgreSQL/HTTP proof. --apply-local installs only 035 + its bridge.

Original tables are compared by hash. No provider, send, guard reset or external
request is used. Temporary HTTP uses lifespan off and is always removed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit, urlunsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

MIGRATION = '035_create_campaign_email_identities.sql'
NEW_TABLES = ('campaign_emails', 'campaign_legacy_draft_links', 'campaign_email_requests')


def old_tables(connection):
    return tuple(row[0] for row in connection.execute("""SELECT tablename FROM pg_tables
        WHERE schemaname='public' AND tablename<>ALL(%s) ORDER BY tablename""",
        (list(NEW_TABLES) + ['hooklight_schema_migrations'],)).fetchall())


def snapshot(connection, tables):
    result = {}
    for table in tables:
        rows = connection.execute(sql.SQL('SELECT row_to_json(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
        result[table] = {'count': len(rows), 'sha256': hashlib.sha256('\n'.join(row[0] for row in rows).encode()).hexdigest()}
    return result


def legacy_preview(connection):
    rows = connection.execute("""SELECT CASE
        WHEN d.organization_id IS NULL THEN 'missing_organization'
        WHEN d.campaign_id IS NULL THEN 'missing_campaign'
        WHEN c.organization_id IS DISTINCT FROM d.organization_id THEN 'inconsistent_campaign'
        WHEN d.participant_id IS NOT NULL AND p.organization_id IS DISTINCT FROM d.organization_id THEN 'inconsistent_participant'
        ELSE 'eligible' END AS reason,count(*)
        FROM ai_campaign_drafts d LEFT JOIN campaigns c ON c.id=d.campaign_id
        LEFT JOIN participants p ON p.id=d.participant_id GROUP BY 1 ORDER BY 1""").fetchall()
    return dict(rows)


def backfill(connection):
    from app.campaign_emails import bridge_legacy_drafts
    campaigns = connection.execute('''SELECT DISTINCT c.organization_id,c.id
        FROM campaigns c JOIN ai_campaign_drafts d ON d.campaign_id=c.id AND d.organization_id=c.organization_id
        ORDER BY c.organization_id,c.id''').fetchall()
    created = 0
    for organization_id, campaign_id in campaigns:
        connection.execute('SET LOCAL ROLE hooklight_rls_runtime')
        connection.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(organization_id),))
        with connection.cursor(row_factory=dict_row) as cursor:
            created += bridge_legacy_drafts(cursor, campaign_id)
        connection.execute('RESET ROLE')
    return created


def assert_schema(connection):
    rows = connection.execute('''SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class
        WHERE relnamespace='public'::regnamespace AND relname=ANY(%s) ORDER BY relname''', (list(NEW_TABLES),)).fetchall()
    assert len(rows) == 3 and all(row[1:] == (True, True) for row in rows)
    assert connection.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone() == (False, False)
    for table in NEW_TABLES:
        assert not connection.execute('SELECT has_table_privilege(%s,%s,%s)', ('hooklight_rls_runtime', table, 'DELETE')).fetchone()[0]
    assert not connection.execute("SELECT has_column_privilege('hooklight_rls_runtime','campaign_emails','campaign_id','UPDATE')").fetchone()[0]
    assert connection.execute("SELECT has_column_privilege('hooklight_rls_runtime','campaign_emails','name','UPDATE')").fetchone()[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--apply-local', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / 'api'))
    source = os.environ['HOOKLIGHT_DATABASE_URL']
    config = conninfo_to_dict(source)
    migration = (args.root / 'sql/schema' / MIGRATION).read_text(encoding='utf-8')
    from app.local_delivery_worker import local_delivery_worker_enabled
    assert not local_delivery_worker_enabled(), 'Refuse validation with an effective delivery worker'
    if args.apply_local:
        assert config.get('dbname') == 'hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT') == 'local'
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute("SET LOCAL lock_timeout='5s'")
            tables = old_tables(c)
            for table in tables:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before = snapshot(c, tables)
            preview = legacy_preview(c)
            checksum = hashlib.sha256(migration.encode()).hexdigest()
            name = 'schema/' + MIGRATION
            stored = c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s', (name,)).fetchone()
            if stored:
                assert stored[0] == checksum, 'Applied migration must not be rewritten'
            else:
                latest = c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]
                assert latest == 'schema/034_create_contextual_campaigns.sql', latest
                c.execute(migration)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)', (name, checksum))
            assert_schema(c)
            created = backfill(c)
            bridge_before = snapshot(c, NEW_TABLES)
            assert backfill(c) == 0
            assert snapshot(c, NEW_TABLES) == bridge_before
            assert snapshot(c, tables) == before, 'Original evidence changed; transaction rolls back'
        print(json.dumps({'migration': name, 'sha256': checksum, 'newly_applied': not bool(stored),
                          'legacy_preview': preview, 'bridge_created': created, 'repeat_created': 0,
                          'old_tables_preserved': len(tables),
                          'original_snapshot_sha256': hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
                          'protected_snapshot': {t: before[t] for t in ('campaigns','ai_campaign_drafts','campaign_deliveries',
                              'events','live_test_runs','live_test_send_guard','organization_memberships','security_audit_logs')},
                          'new_snapshot': bridge_before, 'force_rls_and_privileges': 'ok'}))
        return

    dbname = 'hooklight_qa_b04_' + uuid4().hex[:12]
    admin = make_conninfo(**{**config, 'dbname': 'postgres'})
    target = urlunsplit(urlsplit(source)._replace(path='/' + dbname))
    created, server, client = False, None, None
    checks = []
    with psycopg.connect(source) as c:
        real_tables = old_tables(c) + tuple(t for t in NEW_TABLES if c.execute('SELECT to_regclass(%s)', (t,)).fetchone()[0])
        real_before = snapshot(c, real_tables)
    try:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
            created = True
        org_a, org_b = uuid4(), uuid4()
        p1, p2, pb = uuid4(), uuid4(), uuid4()
        roles = ['platform_admin', 'campaign_manager', 'approver', 'analyst', 'member', 'partner_admin', 'partner_manager', 'partner_analyst']
        users = {role: uuid4() for role in roles}
        draft_a = uuid5(NAMESPACE_URL, f'hooklight:a:{p1}:1')
        draft_equal, draft_closed, draft_live = uuid4(), uuid4(), uuid4()
        ambiguous_participant = uuid4()
        delivery, delivery_unknown = uuid4(), uuid4()
        with psycopg.connect(target) as c:
            for path in sorted((args.root / 'sql/schema').glob('*.sql')):
                if path.name < MIGRATION:
                    if path.name.startswith('015_'):
                        # Historical orphan predates the NOT VALID tenant check.
                        # New NULL tenants must remain forbidden by the real schema.
                        c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                        c.execute("""INSERT INTO ai_campaign_drafts(id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html)
                            VALUES(%s,1,'Histórico','Sin contexto','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>')""", (uuid4(),))
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root / 'sql/views').glob('*.sql')):
                c.execute(path.read_text(encoding='utf-8'))
            for org, name in [(org_a, 'Organización sintética A'), (org_b, 'Organización sintética B')]:
                c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,%s,'Synthetic')", (org, name))
            for role, user in users.items():
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')", (user, role + '@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)', (uuid4(), user, org_a, role))
            for participant, org in [(p1, org_a), (p2, org_a), (pb, org_b)]:
                c.execute("INSERT INTO participants(id,organization_id,email,consent) VALUES(%s,%s,%s,true)", (participant, org, str(participant) + '@example.com'))
            for campaign, org in [('a', org_a), ('a2', org_a), ('closed', org_a), ('live', org_a), ('b', org_b)]:
                c.execute("""INSERT INTO campaigns(id,name,organization_id,status,is_active,start_date,end_date)
                    VALUES(%s,%s,%s,'draft',false,NOW()-INTERVAL '5 days',NOW()+INTERVAL '5 days')""", (campaign, 'Campaña ' + campaign, org))
            c.execute("UPDATE campaigns SET status='completed',end_date=NOW()-INTERVAL '1 day',tracking_status='closed',results_closed_at=NOW()-INTERVAL '1 hour',results_close_at=NOW()-INTERVAL '1 hour' WHERE id='closed'")
            c.execute("UPDATE campaigns SET execution_mode='local_live_test' WHERE id='live'")
            fixtures = [(draft_a, org_a, 'a', p1), (draft_equal, org_a, 'a', p2),
                        (draft_closed, org_a, 'closed', p1), (draft_live, org_a, 'live', p1),
                        (uuid4(), org_a, None, None),
                        (uuid4(), org_a, 'b', None), (ambiguous_participant, org_a, 'a', pb)]
            for draft, org, campaign, participant in fixtures:
                c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,scenario,
                    subject,sender_name,sender_email,html_body,landing_html)
                    VALUES(%s,%s,%s,%s,'Portal','Acceso al portal','Hooklight','qa@example.com','<p>Educativo</p>','<p>Seguro</p>')""", (draft, org, campaign, participant))
            for n, d_id, part, d_draft in [(1, delivery, p1, draft_closed), (2, delivery_unknown, p2, None)]:
                c.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,
                    scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                    VALUES(%s,%s,'closed',%s,%s,1,
                    (CURRENT_DATE-2+%s::time) AT TIME ZONE 'America/Argentina/Buenos_Aires',
                    CURRENT_DATE-2,%s,%s,'sent',NOW()-INTERVAL '2 days')""",
                    (d_id, org_a, part, d_draft, f'10:0{n}:00', f'10:0{n}:00', 600+n))
            for kind, d_id in [('sent', delivery), ('open', delivery), ('click', delivery), ('open', None)]:
                c.execute("INSERT INTO events(user_id,campaign_id,event_type,delivery_id) VALUES(%s,'closed',%s,%s)", (p1, kind, d_id))
            tables = old_tables(c)
            baseline = snapshot(c, tables)
            c.execute(migration)
            c.execute(migration)
            assert_schema(c)
            assert snapshot(c, tables) == baseline
        os.environ['HOOKLIGHT_DATABASE_URL'] = target
        os.environ['HOOKLIGHT_AUTH_SIGNING_SECRET'] = 'synthetic-b04-only-signing-key-at-least-32-bytes'
        from app.auth import AuthPrincipal, issue_access_token
        from app.auth_repository import Membership
        from app.campaign_emails import EmailCreateInput, create_campaign_email, list_campaign_emails, load_campaign_email, legacy_email_id
        from app.operator_repository import list_campaign_drafts, load_campaign_monitoring, persist_generated_variants, OperatorRepositoryError, load_generation_rows
        from app.final_report import load_campaign_final_report, build_campaign_final_report_pdf
        actor = AuthPrincipal(str(users['campaign_manager']), 'campaign_manager@example.com', str(org_a), 'A', 'campaign_manager', False)
        legacy_before = list_campaign_drafts(actor, 'a')
        monitor_before = load_campaign_monitoring(actor, 'closed')
        report_before = asdict(load_campaign_final_report('closed', actor)); report_before.pop('generated_at')
        with psycopg.connect(target) as c:
            assert legacy_preview(c) == {'eligible': 4, 'inconsistent_campaign': 1, 'inconsistent_participant': 1, 'missing_campaign': 1, 'missing_organization': 1}
            assert backfill(c) == 4
            bridge_before = snapshot(c, NEW_TABLES)
            assert backfill(c) == 0 and snapshot(c, NEW_TABLES) == bridge_before
            assert snapshot(c, tables) == baseline
        assert list_campaign_drafts(actor, 'a') == legacy_before
        assert load_campaign_monitoring(actor, 'closed') == monitor_before
        report_after = asdict(load_campaign_final_report('closed', actor)); report_after.pop('generated_at')
        assert report_before == report_after
        assert build_campaign_final_report_pdf(load_campaign_final_report('closed', actor)).startswith(b'%PDF')
        assert len(list_campaign_emails(actor, 'a')['items']) == 2
        assert legacy_email_id(draft_a) != legacy_email_id(draft_equal)
        checks += ['migration_repeatable_original_hashes_unchanged', 'force_rls_restricted_privileges',
                   'deterministic_one_identity_per_draft_repeated_backfill', 'ambiguous_legacy_unmapped',
                   'legacy_draft_endpoint_and_monitoring_unchanged', 'closed_report_data_and_pdf_compatible']
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0)); port = listener.getsockname()[1]
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--app-dir', str(args.root / 'api'),
                                   '--host', '127.0.0.1', '--port', str(port), '--lifespan', 'off', '--no-access-log'],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import httpx
        client = httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=10, trust_env=False)
        deadline = time.monotonic()+15
        while True:
            try:
                response = client.get('/health/ready'); assert response.status_code == 200, response.text
                break
            except httpx.ConnectError:
                if server.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('Isolated B04 HTTP runtime not ready')
                time.sleep(0.1)
        def headers(role='campaign_manager'):
            return {'Authorization': 'Bearer ' + issue_access_token(Membership(str(users[role]), role+'@example.com', str(org_a), 'A', role, False))}
        def payload(name='Acceso al portal'):
            return {'name': name, 'scenario': 'Portal institucional', 'idempotency_key': str(uuid4()), 'expected_version': 1}
        endpoint = '/v1/operator/campaigns/a2/emails'
        request = payload()
        first = client.post(endpoint, json=request, headers=headers()); assert first.status_code == 201, first.text
        email_id = first.json()['email']['email_id']
        assert first.json()['email']['campaign_id'] == 'a2' and first.json()['email']['organization_id'] == str(org_a)
        assert client.post(endpoint, json=request, headers=headers()).json()['replayed'] is True
        assert client.post(endpoint, json={**request, 'name': 'Otra'}, headers=headers()).status_code == 409
        assert client.post(endpoint, json=request, headers=headers('platform_admin')).status_code == 409
        for name in ['Actualización de contraseña', 'Beneficios empleados']:
            assert client.post(endpoint, json=payload(name), headers=headers('platform_admin')).status_code == 201
        listed = client.get(endpoint, headers=headers()).json()['items']
        assert len(listed) == 3 and len({e['email_id'] for e in listed}) == 3
        assert all(e['campaign_id'] == 'a2' and e['organization_id'] == str(org_a) for e in listed)
        detail = client.get(endpoint+'/'+email_id, headers=headers()).json()
        assert detail['content_semantics'] == 'empty' and detail['execution_selection'] is None and detail['revision_id'] is None
        rename = {'name': 'Acceso seguro al portal', 'expected_version': 1, 'idempotency_key': str(uuid4())}
        renamed = client.patch(endpoint+'/'+email_id, json=rename, headers=headers()); assert renamed.status_code == 200, renamed.text
        assert renamed.json()['email']['email_id'] == email_id and renamed.json()['email']['version'] == 2
        assert client.patch(endpoint+'/'+email_id, json=rename, headers=headers()).json()['replayed'] is True
        assert client.patch(endpoint+'/'+email_id, json={**rename, 'idempotency_key': str(uuid4())}, headers=headers()).status_code == 409
        assert client.get('/v1/operator/campaigns/a/emails/'+email_id, headers=headers()).status_code == 404
        assert client.get('/v1/operator/campaigns/b/emails', headers=headers()).status_code == 404
        assert client.post('/v1/operator/campaigns/b/emails', json=payload(), headers=headers()).status_code == 404
        for role in roles[2:]:
            assert client.post(endpoint, json=payload(), headers=headers(role)).status_code == 403
        assert client.get(endpoint, headers=headers('analyst')).status_code == 403
        assert client.get(endpoint, headers=headers('approver')).status_code == 200
        assert client.get(endpoint).status_code == 401
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s', (users['campaign_manager'],))
        assert client.get(endpoint, headers=headers()).status_code == 401
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s', (users['campaign_manager'],))
        assert client.post('/v1/operator/campaigns/closed/emails', json=payload(), headers=headers()).status_code == 409
        assert client.post('/v1/operator/campaigns/live/emails', json=payload(), headers=headers()).status_code == 409
        assert client.get('/v1/operator/campaigns/live/emails/'+str(legacy_email_id(draft_live)), headers=headers()).status_code == 200
        attribution = client.get('/v1/operator/campaigns/closed/email-legacy-attribution', headers=headers()).json()
        assert len(attribution['deliveries']) == 2 and sum(d['email_id'] is None for d in attribution['deliveries']) == 1
        assert len(attribution['events']) == 4 and sum(e['email_id'] is None for e in attribution['events']) == 1
        assert all(d['email_id'] in {None, str(legacy_email_id(draft_closed))} for d in attribution['deliveries'])
        checks += ['http_create_three_human_named_emails_same_campaign', 'durable_retry_actor_conflict',
                   'empty_identity_not_approved_selected_or_sent', 'rename_preserves_identity_version_retry_stale',
                   'same_org_campaign_separation_and_multi_org_404', 'roles_jwt_revocation_internal_content',
                   'closed_and_live_read_only', 'delivery_event_legacy_exact_and_unattributed']
        concurrent = EmailCreateInput(**payload('Correo concurrente'))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: create_campaign_email(actor, 'a2', concurrent), range(4)))
        assert len({r['email']['email_id'] for r in results}) == 1 and sum(not r['replayed'] for r in results) == 1
        checks.append('concurrent_create_one_receipt_one_identity')
        # Real fallback generator and original compatible writer, never a provider.
        from app.campaign_generator import generate_campaign_variants_from_row
        from app.models import InstitutionalParticipantRow
        row = InstitutionalParticipantRow(organization_name='Organización sintética A', organization_industry='Synthetic',
            authority_first_name='Ana', authority_last_name='Pérez', authority_role='Dirección',
            authority_email='ana@example.com', authorization_confirmed=True, allowed_start_date='2026-10-01',
            allowed_end_date='2026-10-31', campaign_id='a', first_name='QA', email=str(p1)+'@example.com',
            campaign_goal='Concientización preventiva')
        variants = generate_campaign_variants_from_row(row, variant_count=1, force_offline=True)
        persist_generated_variants(actor, 'a', [(str(p1), variants)])
        original_id = str(legacy_email_id(draft_a))
        count_before = len(list_campaign_emails(actor, 'a')['items'])
        persist_generated_variants(actor, 'a', [(str(p1), variants)])
        assert len(list_campaign_emails(actor, 'a')['items']) == count_before
        assert load_campaign_email(actor, 'a', original_id)['email']['email_id'] == original_id
        try:
            load_generation_rows(actor, 'a2')
        except OperatorRepositoryError as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError('Untargeted legacy generation accepted explicit emails')
        checks += ['offline_legacy_regeneration_same_identity', 'explicit_generation_deferred_fail_closed']
        def denied(statement, params, code):
            with psycopg.connect(target) as c:
                c.execute('SET LOCAL ROLE hooklight_rls_runtime')
                c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(org_a),))
                try:
                    c.execute(statement, params)
                except psycopg.Error as exc:
                    assert exc.sqlstate == code, exc.sqlstate
                else:
                    raise AssertionError('Unsafe SQL succeeded')
                c.rollback()
        denied("INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin) VALUES(%s,%s,'b','Cross','Cross','explicit')", (uuid4(), org_b), '42501')
        denied("INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin) VALUES(%s,%s,'b','Cross','Cross','explicit')", (uuid4(), org_a), '23503')
        denied("UPDATE campaign_emails SET campaign_id='a' WHERE id=%s", (email_id,), '42501')
        denied('INSERT INTO campaign_legacy_draft_links(legacy_draft_id,organization_id,campaign_id,email_id) VALUES(%s,%s,%s,%s)',
               (ambiguous_participant, org_a, 'a2', email_id), '23503')
        for table in NEW_TABLES:
            denied('DELETE FROM '+table, (), '42501')
        denied('UPDATE campaign_legacy_draft_links SET email_id=%s WHERE legacy_draft_id=%s', (uuid4(), draft_a), '42501')
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(org_b),))
            assert c.execute('SELECT id FROM campaign_emails').fetchall() == []
            assert c.execute('UPDATE campaign_emails SET name=name RETURNING id').fetchall() == []
        os.environ['HOOKLIGHT_EMAIL_IDENTITY_WRITES_ENABLED'] = 'false'
        try:
            create_campaign_email(actor, 'a2', EmailCreateInput(**payload()))
        except OperatorRepositoryError as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError('Rollback writes gate ignored')
        assert list_campaign_emails(actor, 'a2')['items'] and list_campaign_drafts(actor, 'a')
        assert load_campaign_monitoring(actor, 'closed') == monitor_before
        os.environ.pop('HOOKLIGHT_EMAIL_IDENTITY_WRITES_ENABLED')
        checks += ['rls_read_update_insert_and_parent_fk', 'identity_and_correspondence_immutable_to_runtime', 'logical_rollback_keeps_reads_and_evidence']
        with psycopg.connect(target) as c:
            after = snapshot(c, tables)
            for table in tables:
                if table not in {'ai_campaign_drafts','security_audit_logs'}:
                    assert after[table] == baseline[table], table
        with psycopg.connect(source) as c:
            assert snapshot(c, real_tables) == real_before
        checks += ['no_org_campaign_recipient_delivery_event_guard_mutation', 'real_local_unchanged']
        print(json.dumps({'passed': len(checks), 'checks': checks, 'temporary_database': dbname,
                          'organization_id': str(org_a), 'campaign_id': 'a2', 'email_id': email_id,
                          'real_local_unchanged': True, 'real_tables_compared': len(real_tables)}))
    finally:
        if client:
            client.close()
        if server:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill(); server.wait(timeout=5)
        os.environ['HOOKLIGHT_DATABASE_URL'] = source
        if created:
            with psycopg.connect(admin, autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('temporary_database_removed=ok')


if __name__ == '__main__':
    main()
