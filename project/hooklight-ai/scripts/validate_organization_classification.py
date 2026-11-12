"""B02: disposable PostgreSQL integration, or guarded LOCAL metadata migration.

No provider, workflow, transport, mode change, historical write or secret output.
--apply-local applies ONLY 033 to hooklight_app and checks evidence before commit.
"""
import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


TABLES = ('organizations','campaigns','ai_campaign_drafts','campaign_deliveries','events',
          'live_test_runs','live_test_send_guard','live_test_authorizations',
          'organization_memberships','participants','organization_authorizations','security_audit_logs')
MIGRATION = '033_create_organization_classification.sql'


def snapshot(connection):
    result = {}
    for table in TABLES:
        rows = connection.execute(sql.SQL('SELECT row_to_json(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
        result[table] = {'count': len(rows), 'sha256': hashlib.sha256('\n'.join(row[0] for row in rows).encode()).hexdigest()}
    return result


def metadata(connection):
    return connection.execute('''SELECT o.id::text,o.name,m.classification,m.source,m.archived,m.version
        FROM organizations o JOIN organization_classifications m ON m.organization_id=o.id ORDER BY o.id''').fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True, help='Root containing api/ and sql/')
    parser.add_argument('--apply-local', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(args.root / 'api'))
    source = os.environ['HOOKLIGHT_DATABASE_URL']
    config = conninfo_to_dict(source)
    migration_text = (args.root / 'sql/schema' / MIGRATION).read_text(encoding='utf-8')
    if args.apply_local:
        if config.get('dbname') != 'hooklight_app' or os.environ.get('HOOKLIGHT_ENVIRONMENT') != 'local':
            raise RuntimeError('Only the authorized LOCAL hooklight_app may be migrated')
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            # Prevent concurrent evidence writes inside this short proof transaction.
            for table in TABLES:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before = snapshot(c)
            checksum = hashlib.sha256(migration_text.encode()).hexdigest()
            name = 'schema/' + MIGRATION
            stored = c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s', (name,)).fetchone()
            if stored and stored[0] != checksum:
                raise RuntimeError('Applied migration checksum differs; refuse rewrite')
            if not stored:
                c.execute(migration_text)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)', (name,checksum))
            after = snapshot(c)
            assert after == before, 'Historical evidence changed; rolling back migration'
            rows = metadata(c)
        print(json.dumps({'applied': not bool(stored), 'migration': name, 'historical_unchanged': True,
                          'snapshot': before, 'classification': rows}, ensure_ascii=False, default=str))
        return

    name = 'hooklight_qa_b02_' + uuid4().hex[:12]
    admin = make_conninfo(**{**config, 'dbname':'postgres'})
    target = make_conninfo(**{**config, 'dbname':name})
    created = False
    checks = []
    try:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
            created = True
        with psycopg.connect(target) as c:
            for path in sorted((args.root / 'sql/schema').glob('*.sql')):
                if path.name < MIGRATION:
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root / 'sql/views').glob('*.sql')):
                c.execute(path.read_text(encoding='utf-8'))
            orgs = [uuid4() for _ in range(4)]
            users = [uuid4() for _ in range(4)]
            for org, label in zip(orgs, ['Operative candidate','QA name is not evidence','Exclusive run','Mixed use']):
                c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,%s,'Synthetic')", (org,label))
            for user, org, role in zip(users, [orgs[0],orgs[1],orgs[1],orgs[1]], ['platform_admin','analyst','partner_admin','campaign_manager']):
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')", (user, str(user)+'@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)', (uuid4(),user,org,role))
            for org in orgs[2:]:
                campaign = 'live-' + str(org)
                c.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,execution_mode) VALUES(%s,'Synthetic',%s,'draft',false,'local_live_test')", (campaign,org))
                c.execute("INSERT INTO live_test_runs(campaign_id,organization_id,recipient_email,created_by,state) VALUES(%s,%s,'synthetic@example.com',%s,'failed_or_uncertain')", (campaign,org,users[0]))
            c.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active) VALUES('ordinary','Ordinary',%s,'draft',false)", (orgs[3],))
            before = snapshot(c)
            c.execute(migration_text)
            assert snapshot(c) == before
            rows = metadata(c)
            assert {r[0]:r[2] for r in rows} == {str(o): ('live_test' if o == orgs[2] else 'unclassified') for o in orgs}
            history = c.execute('SELECT count(*) FROM organization_classification_history').fetchone()[0]
            c.execute(migration_text)
            assert metadata(c) == rows and c.execute('SELECT count(*) FROM organization_classification_history').fetchone()[0] == history
            assert snapshot(c) == before
            checks.extend(['historical_hashes','exclusive_run_backfill','mixed_and_name_only_unclassified','idempotent_migration'])
            assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone() == (False,False)
            assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN ('organization_classifications','organization_classification_history') AND relrowsecurity AND relforcerowsecurity").fetchone()[0] == 2
            assert c.execute("SELECT count(*) FROM pg_class WHERE relkind='v' AND relname='recipient_metrics' AND 'security_invoker=true'=ANY(reloptions)").fetchone()[0] == 1
            checks.extend(['runtime_nobypass_noinherit','force_rls','security_invoker_preserved'])

        os.environ['HOOKLIGHT_DATABASE_URL'] = target  # this process only; not service mode/config.
        from app.auth import AuthPrincipal
        from app.models import OrganizationClassificationUpdateRequest as Update
        from app.organization_repository import load_organization_directory, update_organization_classification
        from app.operator_repository import OperatorRepositoryError
        actor = AuthPrincipal(str(users[0]),'synthetic@example.com',str(orgs[0]),'Synthetic','platform_admin',False)
        directory = load_organization_directory(actor)
        assert directory['total'] == 3 and len(directory['organizations']) == 3 and len(directory['alerts']) == 2
        assert load_organization_directory(actor,include_tests=True)['total'] == 4
        assert len(load_organization_directory(actor,include_tests=True,limit=1,offset=1)['organizations']) == 1
        assert load_organization_directory(actor,search='QA')['organizations'][0]['classification'] == 'unclassified'
        checks.extend(['backend_filters_and_counts','pagination','no_name_inference','alerts_outside_filters'])
        for user,role in zip(users[1:], ['analyst','partner_admin','campaign_manager']):
            principal = replace(actor,user_id=str(user),organization_id=str(orgs[1]),role=role)
            result = load_organization_directory(principal,include_tests=True,include_archived=True)
            assert result['total'] == 1 and result['organizations'][0]['organization_id'] == str(orgs[1])
            assert result['alerts'] == []
        checks.append('client_partner_manager_membership_scope')
        live_actor = replace(actor,organization_id=str(orgs[2]))
        update = Update(classification='live_test',archived=True,expected_version=1,reason='Synthetic explicit archive review')
        update_organization_classification(live_actor,orgs[2],update)
        hidden = load_organization_directory(live_actor)
        assert hidden['total'] == 3 and hidden['selected_organization']['archived'] and len(hidden['alerts']) == 2
        assert load_organization_directory(live_actor,include_tests=True,include_archived=True)['total'] == 4
        checks.append('archive_preserves_selected_context_and_alerts')
        try:
            update_organization_classification(live_actor,orgs[2],update)
        except OperatorRepositoryError as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError('Stale classification was accepted')
        checks.append('optimistic_concurrency')

        def denied(statement, params=(), user=users[1], context=orgs[1]):
            with psycopg.connect(target) as c:
                c.execute('SET LOCAL ROLE hooklight_rls_runtime')
                c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(context),))
                c.execute("SELECT set_config('hooklight.actor_user_id',%s,true)", (str(user),))
                try:
                    c.execute(statement,params)
                except psycopg.Error as exc:
                    assert exc.sqlstate == '42501', exc.sqlstate
                else:
                    raise AssertionError('Unauthorized SQL accepted')
                c.rollback()
        denied("UPDATE organization_classifications SET classification='qa'")
        denied("DELETE FROM organization_classification_history")
        denied('SELECT hooklight_organization_directory(%s)', (users[0],))
        command = 'SELECT hooklight_update_organization_classification(%s,%s,1,\'qa\',false,\'Synthetic forbidden request\')'
        denied(command,(users[1],orgs[1]))
        denied(command,(users[2],orgs[1]),user=users[2])
        denied(command,(users[0],orgs[2]),user=users[0],context=orgs[0])
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)", (str(orgs[1]),))
            assert c.execute('SELECT organization_id FROM organization_classifications').fetchall() == [(orgs[1],)]
            assert c.execute('SELECT organization_id FROM organization_classification_history').fetchall() == [(orgs[1],)]
        checks.extend(['direct_write_denied','audit_delete_denied','global_function_not_runtime','non_admin_db_denied','cross_org_admin_denied','runtime_select_isolation'])
        with psycopg.connect(target) as c:
            assert snapshot(c) == before
            new_org=uuid4()
            c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'QA ambiguous new','Synthetic')",(new_org,))
            assert c.execute('SELECT classification FROM organization_classifications WHERE organization_id=%s',(new_org,)).fetchone()[0]=='unclassified'
            c.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,execution_mode) VALUES('new-run','New',%s,'draft',false,'local_live_test')",(new_org,))
            c.execute("INSERT INTO live_test_runs(campaign_id,organization_id,recipient_email,created_by) VALUES('new-run',%s,'synthetic@example.com',%s)",(new_org,users[0]))
            assert c.execute('SELECT classification FROM organization_classifications WHERE organization_id=%s',(new_org,)).fetchone()[0]=='live_test'
        checks.extend(['metadata_updates_preserve_all_evidence','new_org_default','new_run_provenance_trigger'])
        print(json.dumps({'checks':checks,'passed':len(checks),'temporary_database':name,'historical_unchanged':True}))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
            print('temporary_database_removed=ok')


if __name__ == '__main__':
    main()
