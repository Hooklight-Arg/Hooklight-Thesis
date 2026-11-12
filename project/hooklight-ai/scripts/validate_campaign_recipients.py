"""B06 real PostgreSQL/API checks in disposable DB; bounded LOCAL migration.

No lifespan, worker, provider or workflow is started. --read-local is read-only.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row

MIGRATION = '037_create_email_recipient_sets.sql'
TABLES = ('campaign_email_recipient_sets','campaign_email_recipient_members',
          'campaign_revision_recipient_sets','campaign_recipient_requests')


def snapshot(c, tables):
    result = {}
    for table in tables:
        rows = c.execute(sql.SQL('SELECT to_jsonb(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
        result[table] = {'count':len(rows),'sha256':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
    return result


def old_tables(c):
    return [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>ALL(%s) ORDER BY tablename",
                                 (list(TABLES)+['hooklight_schema_migrations'],)).fetchall()]


def schema(c):
    rows = c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==4 and all(r==(True,True) for r in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    for table in TABLES:
        for action in ('UPDATE','DELETE'):
            assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,action)).fetchone()[0]
    assert c.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'hooklight_%recipient%' AND prosecdef").fetchone()[0]==0


def capture(c):
    from app.campaign_recipients import capture_legacy_recipients
    count = 0
    for org,campaign in c.execute('SELECT DISTINCT organization_id,campaign_id FROM campaign_legacy_draft_links ORDER BY 1,2').fetchall():
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org),))
        with c.cursor(row_factory=dict_row) as cur:
            count += capture_legacy_recipients(cur,campaign)['captured']
        c.execute('RESET ROLE')
    return count


def denied(c, statement, params, expected):
    c.execute('SAVEPOINT denied')
    try:
        c.execute(statement,params)
    except psycopg.Error as exc:
        c.execute('ROLLBACK TO SAVEPOINT denied')
        assert exc.sqlstate==expected,(exc.sqlstate,expected,str(exc))
    else:
        raise AssertionError('Unexpected SQL success: '+statement)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--apply-local',action='store_true')
    parser.add_argument('--read-local',action='store_true')
    parser.add_argument('--runtime-app',action='store_true')
    parser.add_argument('--baseline',type=Path,help='Migration log to verify historical/new table hashes by read only')
    args = parser.parse_args()
    sys.path.insert(0,'/app' if args.runtime_app else str(args.root/'api'))
    from app.local_delivery_worker import local_delivery_worker_enabled
    assert not local_delivery_worker_enabled(),'Refuse enabled delivery worker'
    source = os.environ['HOOKLIGHT_DATABASE_URL']
    config = conninfo_to_dict(source)
    migration = (args.root/'sql/schema'/MIGRATION).read_text(encoding='utf-8')
    checksum = hashlib.sha256(migration.encode()).hexdigest()
    if args.apply_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute("SET LOCAL lock_timeout='5s'")
            tables = old_tables(c)
            for table in tables:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before = snapshot(c,tables)
            stored = c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()
            if stored:
                assert stored[0]==checksum
            else:
                latest = c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]
                assert latest=='schema/036_create_immutable_email_revisions.sql',latest
                c.execute(migration)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',('schema/'+MIGRATION,checksum))
            schema(c)
            count = capture(c)
            after = snapshot(c,TABLES)
            assert capture(c)==0 and snapshot(c,TABLES)==after
            assert snapshot(c,tables)==before,'Historical data changed; rollback'
            orphan = c.execute('SELECT count(*) FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()[0]
            c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        print(json.dumps({'migration':MIGRATION,'sha256':checksum,'newly_applied':not bool(stored),
            'legacy_captured':count,'repeat_created':0,'orphans_preserved':orphan,'old_tables_preserved':len(tables),
            'before':before,'new_tables':after,'rls':'ok'},ensure_ascii=False))
        return
    if args.read_local:
        from app.auth import issue_access_token
        from app.auth_repository import Membership
        with psycopg.connect(source,row_factory=dict_row) as c:
            row = c.execute('''SELECT s.organization_id::text,s.campaign_id,s.email_id::text,s.document,s.content_hash,
                u.id::text AS user_id,u.email,m.role,o.name FROM campaign_email_recipient_sets s
                JOIN organizations o ON o.id=s.organization_id JOIN organization_memberships m
                  ON m.is_active AND (m.organization_id=s.organization_id OR m.role='platform_admin')
                JOIN app_users u ON u.id=m.user_id AND u.is_active WHERE m.role IN ('platform_admin','campaign_manager','approver')
                ORDER BY s.email_id LIMIT 1''').fetchone()
            assert row
            token = issue_access_token(Membership(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False))
            base = 'http://127.0.0.1:8010'
            root = '/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+row['email_id']
            for path in ['/health/ready',root+'/recipients',root+'/recipients?version=1',root+'/revisions']:
                with urllib.request.urlopen(urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token}),timeout=10) as response:
                    assert response.status==200
                    body = json.load(response)
                    if 'recipient_set' in body:
                        assert body['recipient_set']['content_hash']==row['content_hash'] and body['counts']['assigned_recipients']==1
            assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()['sha256']==checksum
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b06_%'").fetchone()['n']==0
        preserved = None
        periodic = None
        if args.baseline:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8-sig').splitlines()[0])
            expected = {**baseline['before'],**baseline['new_tables']}
            historical = {t:v for t,v in expected.items() if t!='simulation_workbook_sync'}
            with psycopg.connect(source) as c:
                actual = snapshot(c,historical)
                assert actual==historical, [t for t in historical if actual[t]!=historical[t]]
                periodic = {'before':expected['simulation_workbook_sync'],'after':snapshot(c,['simulation_workbook_sync'])['simulation_workbook_sync']}
                schema(c)
            preserved = len(historical)
        print(json.dumps({'running_http_reads':4,'checksum':'ok','worker':False,'writes':0,'external_calls':0,
            'historical_and_new_tables_preserved':preserved,'periodic_workbook':periodic}))
        return

    dbname = 'hooklight_qa_b06_'+uuid4().hex[:12]
    target = urlunsplit(urlsplit(source)._replace(path='/'+dbname))
    admin = make_conninfo(**{**config,'dbname':'postgres'})
    with psycopg.connect(source) as c:
        real_tables = [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'simulation_workbook_sync' ORDER BY tablename").fetchall()]
        real_before = snapshot(c,real_tables)
        periodic_before = snapshot(c,['simulation_workbook_sync'])
    created = False
    checks = []
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
            created = True
        org_a,org_b,auth_a,auth_b,auth_other = [uuid4() for _ in range(5)]
        p_a,p_shared,p_b,p_other,p_no = [uuid4() for _ in range(5)]
        roles = ('platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst')
        users = {r:uuid4() for r in roles}
        draft = uuid4()
        with psycopg.connect(target) as c:
            for path in sorted((args.root/'sql/schema').glob('*.sql')):
                if path.name < MIGRATION:
                    if path.name.startswith('015_'):
                        c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                        for _ in range(2):
                            c.execute("""INSERT INTO ai_campaign_drafts(id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html)
                                VALUES(%s,1,'Histórico','Sin contexto','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>')""",(uuid4(),))
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root/'sql/views').glob('*.sql')):
                c.execute(path.read_text(encoding='utf-8'))
            for org in (org_a,org_b):
                c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Institución sintética','Education')",(org,))
            for role,user in users.items():
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(user,role+'@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(uuid4(),user,org_a,role))
            for org,authorization in [(org_a,auth_a),(org_a,auth_other),(org_b,auth_b)]:
                c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                    authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,notes)
                    VALUES(%s,%s,'Ana','Pérez','Dirección','ana@example.com','simulacion_controlada_de_phishing',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days','Concientización preventiva')""",(authorization,org))
                c.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,operator_review_status)
                    VALUES(%s,%s,'Ana Pérez','Dirección','ana@example.com','{}','completed','approved')""",(authorization,org))
            for pid,org,authorization,consent in [(p_a,org_a,auth_a,True),(p_shared,org_a,auth_a,True),(p_b,org_b,auth_b,True),(p_other,org_a,auth_other,True),(p_no,org_a,auth_a,False)]:
                c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,first_name,email,consent) VALUES(%s,%s,%s,'Ana',%s,%s)",(pid,org,authorization,str(pid)+'@example.com',consent))
            c.execute("""UPDATE participants SET recipient_type='shared_mailbox',shared_mailbox_label='Mesa institucional',
                shared_mailbox_usage_scope='single_area',shared_mailbox_estimated_users=50 WHERE id=%s""",(p_shared,))
            for campaign,org,authorization in [('a',org_a,auth_a),('other',org_a,auth_other),('closed',org_a,auth_a),('live',org_a,auth_a),('b',org_b,auth_b)]:
                c.execute("""INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,start_date,end_date)
                    VALUES(%s,'Campaña sintética',%s,%s,'draft',false,NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days')""",(campaign,org,authorization))
            c.execute("UPDATE campaigns SET status='completed',end_date=NOW()-INTERVAL '1 day',results_closed_at=NOW()-INTERVAL '1 hour',results_close_at=NOW()-INTERVAL '1 hour',tracking_status='closed',start_date=NOW()-INTERVAL '5 days' WHERE id='closed'")
            c.execute("UPDATE campaigns SET execution_mode='local_live_test' WHERE id='live'")
            c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html)
                VALUES(%s,%s,'closed',%s,1,'Recibo','Recibo','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>')""",(draft,org_a,p_shared))
            delivery = uuid4()
            c.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,
                scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                VALUES(%s,%s,'closed',%s,%s,1,((CURRENT_DATE-2)+TIME '10:01:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
                CURRENT_DATE-2,'10:01:00',601,'sent',NOW()-INTERVAL '2 days')""",(delivery,org_a,p_shared,draft))
            for event in ('sent','open','click'):
                c.execute("INSERT INTO events(campaign_id,user_id,event_type,delivery_id) VALUES('closed',%s,%s,%s)",(p_shared,event,delivery))
            from app.campaign_emails import bridge_legacy_drafts
            from app.campaign_revisions import capture_legacy_revisions
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            with c.cursor(row_factory=dict_row) as cur:
                bridge_legacy_drafts(cur,'closed')
                capture_legacy_revisions(cur,'closed')
            c.execute('RESET ROLE')
            tables = old_tables(c)
            before = snapshot(c,tables)
            c.execute(migration)
            c.execute(migration)
            assert capture(c)==1
            after = snapshot(c,TABLES)
            assert capture(c)==0 and snapshot(c,TABLES)==after
            assert snapshot(c,tables)==before
            schema(c)
            c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        checks += ['DDL_twice_preserves_original_rows','legacy_one_draft_one_recipient_repeatable','two_orphans_untouched','FORCE_RLS_NOBYPASSRLS_NO_UPDATE_DELETE']
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_AI_PROVIDER='none',HOOKLIGHT_MODE='local_safe')
        from app.main import app
        from fastapi.testclient import TestClient
        from app.auth import AuthPrincipal,issue_access_token
        from app.auth_repository import Membership
        from app.rate_limit import _REQUESTS
        from app.operator_repository import load_campaign_monitoring
        from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf
        client = TestClient(app)
        actor = AuthPrincipal(str(users['campaign_manager']),'campaign_manager@example.com',str(org_a),'Synthetic','campaign_manager',False)
        monitor = load_campaign_monitoring(actor,'closed')
        report = asdict(load_campaign_final_report('closed',actor)); report.pop('generated_at')
        with psycopg.connect(target) as c:
            history = snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))
        def headers(role='campaign_manager',org=org_a):
            return {'Authorization':'Bearer '+issue_access_token(Membership(str(users[role]),role+'@example.com',str(org),'Synthetic',role,False))}
        def call(method,path,status=200,body=None,role='campaign_manager',org=org_a):
            _REQUESTS.clear()
            response = client.request(method,path,json=body,headers=headers(role,org))
            assert response.status_code==status,(method,path,status,response.status_code,response.text)
            return response.json()
        def email(campaign='a',name='Recibo disponible'):
            return call('POST',f'/v1/operator/campaigns/{campaign}/emails',201,{'name':name,'scenario':name,'idempotency_key':str(uuid4())})['email']['email_id']
        e1,e2,eall,eother = email(),email(name='Documento pendiente'),email(name='Aviso general'),email('other')
        root = '/v1/operator/campaigns/a/emails/'
        path,path2,pathall = [root+e+'/recipients' for e in (e1,e2,eall)]
        def select(path,ids,version=1,**extra):
            return call('PUT',path,body={'participant_ids':list(map(str,ids)),'expected_version':version,'idempotency_key':str(uuid4()),**extra})
        assert call('GET',path)['recipient_set'] is None
        call('POST',root+e1+'/revisions/generate',409,{'expected_version':1,'idempotency_key':str(uuid4())})
        preview = call('GET',path+'/preview')
        assert len(preview['items'])==2 and all(item['name'] for item in preview['items'])
        s1 = select(path,[p_a])
        s2 = select(path2,[p_shared])
        sall = select(pathall,[],basis='all_authorized_snapshot')
        assert sall['counts']['assigned_recipients']==2 and sall['counts']['shared_mailboxes']==1
        p_new = uuid4()
        with psycopg.connect(target) as c:
            c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,first_name,email,consent) VALUES(%s,%s,%s,'Juan','juan@example.com',true)",(p_new,org_a,auth_a))
        assert call('GET',pathall)['counts']['assigned_recipients']==2
        assert len(call('GET',pathall+'/preview')['items'])==3
        assert call('GET',path2)['recipient_set']['document']['recipients'][0]['participant_id']==str(p_shared)
        smulti = select(path,[p_a,p_shared],s1['email_version'])
        sreduced = select(path,[p_a],smulti['email_version'])
        assert sreduced['recipient_set']['document']['version']==3
        assert call('GET',path+'?version=2')['counts']['assigned_recipients']==2
        fifty = [uuid4() for _ in range(50)]
        with psycopg.connect(target) as c:
            for pid in fifty:
                c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,first_name,email,consent) VALUES(%s,%s,%s,'Persona sintética',%s,true)",(pid,org_a,auth_a,str(pid)+'@example.com'))
        e50 = email(name='Grupo de cincuenta')
        assert select(root+e50+'/recipients',fifty)['counts']['assigned_recipients']==50
        assert call('GET',pathall)['counts']['assigned_recipients']==2
        checks += ['one_many_fifty_and_independent_emails','all_snapshot_does_not_expand_after_roster_insert','replace_add_remove_preserve_versions','preview_names_shared_population_units']
        request = {'participant_ids':[str(p_a)],'expected_version':sreduced['email_version'],'idempotency_key':str(uuid4())}
        first = call('PUT',path,body=request)
        retry = call('PUT',path,body=request)
        assert retry['replayed'] and retry['recipient_set']==first['recipient_set']
        call('PUT',path,409,{**request,'participant_ids':[str(p_shared)]})
        call('PUT',path2,409,request)
        call('PUT',path,409,request,role='platform_admin')
        for pid in (p_b,p_other,p_no,uuid4()):
            call('PUT',path,409,{'participant_ids':[str(pid)],'expected_version':first['email_version'],'idempotency_key':str(uuid4())})
        call('PUT',path,422,{'participant_ids':[str(p_a),str(p_a)],'expected_version':first['email_version'],'idempotency_key':str(uuid4())})
        call('GET',root+str(uuid4())+'/recipients',404)
        call('GET','/v1/operator/campaigns/other/emails/'+e1+'/recipients',404)
        call('GET',path,404,org=org_b,role='platform_admin')
        call('PUT',path,404,request,org=org_b,role='platform_admin')
        for role in roles:
            internal = role in {'platform_admin','campaign_manager','approver'}
            call('GET',path,200 if internal else 403,role=role)
            if role not in {'platform_admin','campaign_manager'}:
                call('PUT',path,403,request,role=role)
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['campaign_manager'],))
        call('GET',path,401)
        call('PUT',path,401,request)
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['campaign_manager'],))
        checks += ['idempotent_request_actor_resource_hash','invalid_cross_org_cross_roster_no_consent_rejected_atomically','eight_roles_and_revoked_session']
        shared = {**request,'expected_version':first['email_version'],'idempotency_key':str(uuid4())}
        _REQUESTS.clear()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _:client.put(path,json=shared,headers=headers()),range(2)))
        assert [r.status_code for r in responses]==[200,200] and sum(r.json()['replayed'] for r in responses)==1
        current = responses[0].json()
        competing = [{**shared,'expected_version':current['email_version'],'idempotency_key':str(uuid4())} for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda b:client.put(path,json=b,headers=headers()),competing))
        assert sorted(r.status_code for r in responses)==[200,409]
        current = next(r.json() for r in responses if r.status_code==200)
        checks += ['concurrent_same_key_one_snapshot','concurrent_different_keys_stale_version_one_winner']
        revision_path = root+e1+'/revisions'
        scope = current['recipient_set']
        revision_request = {'expected_version':current['email_version'],'idempotency_key':str(uuid4()),
            'recipient_set_id':scope['document']['recipient_set_id'],'recipient_set_version':scope['document']['version'],'recipient_set_hash':scope['content_hash']}
        with patch('app.campaign_generator.get_ai_provider',return_value=None):
            r1 = call('POST',revision_path+'/generate',201,revision_request)
            r2 = call('POST',revision_path+'/generate',201,{**revision_request,'expected_version':r1['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r1['revision_id'],'parent_revision_hash':r1['content_hash']})
            assert len(r2['document']['artifacts'])==1
            assert call('GET',path)['recipient_set']['document']==scope['document']
            assert r1['recipient_set']['document']==r2['recipient_set']['document']==scope['document']
            edit = json.loads(json.dumps(r2['document']['artifacts']))
            edit[0]['content']['subject']='Recibo corregido'
            r3 = call('POST',revision_path+'/edit',201,{'expected_version':r2['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r2['revision_id'],'parent_revision_hash':r2['content_hash'],'replacement_artifacts':edit})
            assert r3['recipient_set']['document']==scope['document'] and r3['review']=='unreviewed'
            changed = select(path,[p_shared],r3['email_version'])
            call('POST',revision_path+'/generate',409,{**revision_request,'expected_version':changed['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r3['revision_id'],'parent_revision_hash':r3['content_hash']})
            call('POST',revision_path+'/edit',409,{'expected_version':changed['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r3['revision_id'],'parent_revision_hash':r3['content_hash'],'replacement_artifacts':edit})
            r4 = call('POST',revision_path+'/generate',201,{'expected_version':changed['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r3['revision_id'],'parent_revision_hash':r3['content_hash']})
            assert r4['document']['artifacts'][0]['recipient']['recipient_type']=='shared_mailbox'
            assert call('GET',revision_path+'/'+r1['revision_id'])['document']==r1['document']
            with psycopg.connect(target) as c:
                c.execute('UPDATE participants SET consent=false WHERE id=%s',(p_shared,))
            call('POST',revision_path+'/generate',409,{'expected_version':r4['email_version'],'idempotency_key':str(uuid4()),
                'parent_revision_id':r4['revision_id'],'parent_revision_hash':r4['content_hash']})
            with psycopg.connect(target) as c:
                c.execute('UPDATE participants SET consent=true WHERE id=%s',(p_shared,))
            all_revision = call('POST',root+eall+'/revisions/generate',201,{'expected_version':sall['email_version'],'idempotency_key':str(uuid4())})
            assert len(all_revision['document']['artifacts'])==2
        # Revocation between loading authority and committing must roll back all state.
        from app.campaign_recipients import authorized_rows
        def revoke_after_authority(cursor,campaign_id):
            rows = authorized_rows(cursor,campaign_id)
            with psycopg.connect(target) as c:
                c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['campaign_manager'],))
            return rows
        before_revocation = call('GET',path)
        with patch('app.campaign_recipients.authorized_rows',side_effect=revoke_after_authority):
            call('PUT',path,401,{'expected_version':r4['email_version'],'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]})
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['campaign_manager'],))
        assert call('GET',path)==before_revocation
        with psycopg.connect(target) as c:
            c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()-INTERVAL '1 second' WHERE id=%s",(auth_a,))
        call('PUT',path,409,{'expected_version':r4['email_version'],'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]})
        with psycopg.connect(target) as c:
            c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()+INTERVAL '30 days' WHERE id=%s",(auth_a,))
        checks += ['B05_regenerate_and_edit_keep_set_no_duplicates','immutable_revision_bound_to_exact_set_and_artifacts',
                   'stale_set_reference_and_old_scope_edit_denied','shared_mailbox_artifact_preserved','consent_revocation_blocks_generation',
                   'all_generation_uses_frozen_two_not_expanded_roster','revocation_during_command_rolls_back','expired_window_rejects_whole_selection']
        # Database assertions bypass API to prove integrity cannot rely on frontend.
        from app.domain_contracts import RecipientSet,document_hash
        from app.campaign_recipients import insert_set
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            for table in TABLES:
                assert c.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]==0
            denied(c,'UPDATE campaign_email_recipient_sets SET basis=%s WHERE email_id=%s',('explicit',e1),'42501')
            denied(c,'DELETE FROM campaign_email_recipient_members WHERE email_id=%s',(e1,),'42501')
            candidate = RecipientSet.model_validate({**changed['recipient_set']['document'],'version':changed['recipient_set']['document']['version']+1})
            insert = '''INSERT INTO campaign_email_recipient_sets(id,version,organization_id,campaign_id,email_id,basis,content_hash,document,provenance)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,'explicit_selection')'''
            def params(doc):
                return (doc.recipient_set_id,doc.version,doc.organization_id,doc.campaign_id,doc.email_id,doc.basis,document_hash('recipient_set',doc),doc.model_dump_json())
            denied(c,insert,params(candidate),'42501')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            denied(c,'''INSERT INTO campaign_email_recipient_members SELECT * FROM campaign_email_recipient_members
                WHERE set_id=%s AND set_version=%s LIMIT 1''',
                (changed['recipient_set']['document']['recipient_set_id'],changed['recipient_set']['document']['version']),'23505')
            # Exact recipients can coincide across Emails; full FKs still forbid stealing references.
            from app.campaign_revisions import _insert_revision
            from app.domain_contracts import Revision
            unbound_values = json.loads(json.dumps(r4['document']))
            unbound_values.update(revision_id=str(uuid4()),number=r4['document']['number']+1)
            unbound_values['artifacts'][0]['artifact_id'] = str(uuid4())
            unbound = Revision.model_validate(unbound_values)
            c.execute('SAVEPOINT unbound_revision')
            with c.cursor(row_factory=dict_row) as cur:
                _insert_revision(cur,unbound,info={},project=False)
            denied(c,'SET CONSTRAINTS revision_recipient_complete IMMEDIATE',(),'23514')
            denied(c,'''INSERT INTO campaign_revision_recipient_sets(organization_id,campaign_id,email_id,revision_id,set_id,set_version)
                VALUES(%s,'other',%s,%s,%s,%s)''',
                (org_a,eother,unbound.revision_id,s2['recipient_set']['document']['recipient_set_id'],1),'23503')
            c.execute('ROLLBACK TO SAVEPOINT unbound_revision')
            c.execute('SAVEPOINT incomplete')
            c.execute(insert,params(candidate))
            denied(c,'SET CONSTRAINTS recipient_complete IMMEDIATE',(),'23514')
            c.execute('ROLLBACK TO SAVEPOINT incomplete')
            for pid in (p_other,p_no,p_b,uuid4()):
                recipient = {'participant_id':str(pid),'address':str(pid)+'@example.com','recipient_type':'individual','shared_mailbox_label':None}
                doc = RecipientSet.model_validate({**candidate.model_dump(mode='json'),'recipients':[recipient]})
                c.execute('SAVEPOINT invalid_member')
                with c.cursor(row_factory=dict_row) as cur:
                    try:
                        insert_set(cur,doc)
                    except psycopg.Error as exc:
                        assert exc.sqlstate=='23514',str(exc)
                    else:
                        raise AssertionError('invalid roster allowed')
                c.execute('ROLLBACK TO SAVEPOINT invalid_member')
            missing_email = RecipientSet.model_validate({**candidate.model_dump(mode='json'),'email_id':str(uuid4()),'recipient_set_id':str(uuid4()),'version':1})
            denied(c,insert,params(missing_email),'23503')
            c.execute('RESET ROLE')
            denied(c,'UPDATE campaign_email_recipient_sets SET basis=%s WHERE email_id=%s',('explicit',e1),'23514')
            denied(c,'DELETE FROM campaign_email_recipient_members WHERE email_id=%s',(e1,),'23514')
            # local_live_test cardinality enforced independently of editable-state gate.
            live_email = uuid4()
            c.execute("INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin) VALUES(%s,%s,'live','Prueba','Prueba','explicit')",(live_email,org_a))
            live_doc = RecipientSet.model_validate({**sall['recipient_set']['document'],'campaign_id':'live','email_id':str(live_email),'recipient_set_id':str(uuid4())})
            denied(c,insert,params(live_doc),'23514')
            schema(c)
            assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
        checks += ['DB_cross_org_read_insert_update_delete_denied','DB_wrong_campaign_participant_nonconsent_orphan_denied',
                   'DB_snapshot_completeness_and_immutability','DB_live_cardinality_one_independent_of_API_state',
                   'DB_duplicate_member_and_cross_campaign_artifact_binding_rejected','DB_new_revision_requires_recipient_binding']
        os.environ['HOOKLIGHT_EMAIL_RECIPIENT_WRITES_ENABLED']='false'
        call('PUT',path,404,request)
        call('GET',path)
        os.environ['HOOKLIGHT_EMAIL_RECIPIENT_WRITES_ENABLED']='true'
        assert load_campaign_monitoring(actor,'closed')==monitor
        after_report = asdict(load_campaign_final_report('closed',actor)); after_report.pop('generated_at')
        assert after_report==report and build_campaign_final_report_pdf(load_campaign_final_report('closed',actor)).startswith(b'%PDF-')
        checks += ['logical_rollback_keeps_versions_readable','historical_delivery_events_guards_monitoring_report_PDF_unchanged']
        with psycopg.connect(source) as c:
            real_after = snapshot(c,real_tables)
            changed_tables = [t for t in real_tables if real_after[t]!=real_before[t]]
            assert not changed_tables,changed_tables
            periodic_after = snapshot(c,['simulation_workbook_sync'])
        print(json.dumps({'database':dbname,'checks':checks,'passed':len(checks),'real_local_tables_preserved':len(real_tables),
            'periodic_table_before':periodic_before,'periodic_table_after':periodic_after,'external_calls':0,'deliveries_created':0},ensure_ascii=False))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('temporary_database_removed=ok')


if __name__=='__main__':
    main()
