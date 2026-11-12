"""B08 PostgreSQL/API acceptance; disposable DB, no lifespan or external calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request
from urllib.parse import urlsplit,urlunsplit
from uuid import uuid4
from unittest.mock import patch

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from psycopg.rows import dict_row

from validate_campaign_recipients import snapshot,denied

MIGRATION='039_create_execution_selections.sql'
TABLES=('campaign_execution_selections','campaign_execution_items','campaign_selection_requests')


def schema(c):
    rows=c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==3 and all(row==(True,True) for row in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    for table in TABLES:
        for action in ('UPDATE','DELETE'):
            assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,action)).fetchone()[0]
    assert c.execute("SELECT prosecdef FROM pg_proc WHERE proname='hooklight_execution_selection_scope'").fetchone()==(False,)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',required=True,type=Path)
    parser.add_argument('--apply-local',action='store_true')
    parser.add_argument('--read-local',action='store_true')
    parser.add_argument('--runtime-app',action='store_true')
    parser.add_argument('--baseline',type=Path)
    args=parser.parse_args()
    sys.path.insert(0,'/app' if args.runtime_app else str(args.root/'api'))
    from app.local_delivery_worker import local_delivery_worker_enabled
    assert not local_delivery_worker_enabled()
    source=os.environ['HOOKLIGHT_DATABASE_URL']
    config=conninfo_to_dict(source)
    migration=(args.root/'sql/schema'/MIGRATION).read_text(encoding='utf-8')
    checksum=hashlib.sha256(migration.encode()).hexdigest()
    if args.apply_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute("SET LOCAL lock_timeout='5s'")
            tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>ALL(%s) ORDER BY tablename",(list(TABLES)+['hooklight_schema_migrations'],)).fetchall()]
            for table in tables:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before=snapshot(c,tables)
            stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()
            if stored:
                assert stored[0]==checksum
            else:
                assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/038_create_revision_reviews.sql'
                c.execute(migration)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',('schema/'+MIGRATION,checksum))
            schema(c)
            assert snapshot(c,tables)==before
            new_tables=snapshot(c,TABLES)
        print(json.dumps({'migration':MIGRATION,'sha256':checksum,'newly_applied':not bool(stored),'backfill':0,
            'old_tables_preserved':len(tables),'before':before,'new_tables':new_tables,'rls':'ok'},ensure_ascii=False))
        return
    if args.read_local:
        from app.auth import issue_access_token
        from app.auth_repository import Membership
        with psycopg.connect(source,row_factory=dict_row) as c:
            row=c.execute('''SELECT e.organization_id::text,e.campaign_id,e.id::text AS email_id,r.id::text AS revision_id,
                u.id::text AS user_id,u.email,m.role,o.name FROM campaign_emails e
                JOIN campaign_email_revisions r ON r.email_id=e.id JOIN organizations o ON o.id=e.organization_id
                JOIN organization_memberships m ON m.is_active AND (m.organization_id=e.organization_id OR m.role='platform_admin')
                JOIN app_users u ON u.id=m.user_id AND u.is_active WHERE m.role IN ('platform_admin','approver') ORDER BY e.id LIMIT 1''').fetchone()
            assert row
            token=issue_access_token(Membership(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False))
            root='/v1/operator/campaigns/'+row['campaign_id']+'/execution-selection'
            for path in ['/health/ready',root]:
                with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=10) as response:
                    assert response.status==200
                    body=json.load(response)
                    if 'selection' in body: assert body['selection'] is None and body['execution_enabled'] is False
            assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()['sha256']==checksum
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b08_%'").fetchone()['n']==0
        preserved=None; periodic=None
        if args.baseline:
            expected=json.loads(args.baseline.read_text(encoding='utf-8-sig').splitlines()[0])
            tables={**expected['before'],**expected['new_tables']}; periodic_before=tables.pop('simulation_workbook_sync')
            with psycopg.connect(source) as c:
                actual=snapshot(c,tables)
                assert actual==tables,[t for t in tables if actual[t]!=tables[t]]
                schema(c)
                periodic={'before':periodic_before,'after':snapshot(c,['simulation_workbook_sync'])['simulation_workbook_sync']}
            preserved=len(tables)
        print(json.dumps({'running_http_reads':2,'checksum':'ok','tables_preserved':preserved,'periodic_workbook':periodic,'writes':0,'external_calls':0,'worker':False}))
        return

    dbname='hooklight_qa_b08_'+uuid4().hex[:12]
    target=urlunsplit(urlsplit(source)._replace(path='/'+dbname))
    admin=make_conninfo(**{**config,'dbname':'postgres'})
    with psycopg.connect(source) as c:
        real_tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'simulation_workbook_sync' ORDER BY tablename").fetchall()]
        real_before=snapshot(c,real_tables); periodic_before=snapshot(c,['simulation_workbook_sync'])
    created=False; checks=[]
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname))); created=True
        org_a,org_b,auth_a,auth_b,auth_other,p_a,p_shared,p_b,p_other=[uuid4() for _ in range(9)]
        roles=('platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst')
        users={r:uuid4() for r in roles}
        draft=uuid4()
        with psycopg.connect(target) as c:
            for path in sorted((args.root/'sql/schema').glob('*.sql')):
                if path.name<MIGRATION:
                    if path.name.startswith('015_'):
                        c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                        for _ in range(2):
                            c.execute("""INSERT INTO ai_campaign_drafts(id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html)
                                VALUES(%s,1,'Histórico','Sin contexto','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>')""",(uuid4(),))
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root/'sql/views').glob('*.sql')): c.execute(path.read_text(encoding='utf-8'))
            for org in (org_a,org_b): c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Institución sintética','Education')",(org,))
            for role,user in users.items():
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(user,role+'@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(uuid4(),user,org_a,role))
            for org,authorization in [(org_a,auth_a),(org_a,auth_other),(org_b,auth_b)]:
                c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                    authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,notes)
                    VALUES(%s,%s,'Ana','Pérez','Dirección','ana@example.com','simulacion_controlada_de_phishing',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days','Concientización preventiva')""",(authorization,org))
                c.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,operator_review_status)
                    VALUES(%s,%s,'Ana Pérez','Dirección','ana@example.com','{}','completed','approved')""",(authorization,org))
            for pid,org,authorization in [(p_a,org_a,auth_a),(p_shared,org_a,auth_a),(p_b,org_b,auth_b),(p_other,org_a,auth_other)]:
                c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,first_name,email,consent) VALUES(%s,%s,%s,'Ana',%s,true)",(pid,org,authorization,str(pid)+'@example.com'))
            c.execute("""UPDATE participants SET recipient_type='shared_mailbox',shared_mailbox_label='Mesa institucional',
                shared_mailbox_usage_scope='single_area',shared_mailbox_estimated_users=50 WHERE id=%s""",(p_shared,))
            for campaign,org,authorization in [('a',org_a,auth_a),('other',org_a,auth_other),('closed',org_a,auth_a),('live',org_a,auth_a),('b',org_b,auth_b)]:
                c.execute("""INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,start_date,end_date)
                    VALUES(%s,'Campaña sintética',%s,%s,'draft',false,NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days')""",(campaign,org,authorization))
            c.execute("UPDATE campaigns SET status='completed',end_date=NOW()-INTERVAL '1 day',results_closed_at=NOW()-INTERVAL '1 hour',results_close_at=NOW()-INTERVAL '1 hour',tracking_status='closed',start_date=NOW()-INTERVAL '5 days' WHERE id='closed'")
            c.execute("UPDATE campaigns SET execution_mode='local_live_test' WHERE id='live'")
            c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html,approval_status)
                VALUES(%s,%s,'closed',%s,1,'Recibo','Recibo','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>','approved')""",(draft,org_a,p_shared))
            delivery=uuid4()
            c.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,
                scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                VALUES(%s,%s,'closed',%s,%s,1,((CURRENT_DATE-2)+TIME '10:01:00') AT TIME ZONE 'America/Argentina/Buenos_Aires',
                CURRENT_DATE-2,'10:01:00',601,'sent',NOW()-INTERVAL '2 days')""",(delivery,org_a,p_shared,draft))
            for event in ('sent','open','click'): c.execute("INSERT INTO events(campaign_id,user_id,event_type,delivery_id) VALUES('closed',%s,%s,%s)",(p_shared,event,delivery))
            from app.campaign_emails import bridge_legacy_drafts
            from app.campaign_revisions import capture_legacy_revisions
            from app.campaign_recipients import capture_legacy_recipients
            c.execute('SET LOCAL ROLE hooklight_rls_runtime'); c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            with c.cursor(row_factory=dict_row) as cur:
                bridge_legacy_drafts(cur,'closed'); capture_legacy_revisions(cur,'closed'); capture_legacy_recipients(cur,'closed')
            c.execute('RESET ROLE')
            tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall()]
            c.execute('SET CONSTRAINTS ALL IMMEDIATE')
            before=snapshot(c,tables); c.execute(migration); c.execute(migration)
            assert snapshot(c,tables)==before; schema(c)
            legacy_email=c.execute('SELECT email_id FROM campaign_legacy_draft_links WHERE legacy_draft_id=%s',(draft,)).fetchone()[0]
            legacy_revision=c.execute('SELECT id FROM campaign_email_revisions WHERE email_id=%s',(legacy_email,)).fetchone()[0]
        checks+=['DDL_twice_NO_selection_backfill','FORCE_RLS_NOBYPASSRLS_invoker_append_only','legacy_approved_draft_and_two_orphans_preserved']
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_MODE='local_safe',HOOKLIGHT_AI_PROVIDER='none')
        from app.main import app
        from app.auth import AuthPrincipal,issue_access_token
        from app.auth_repository import Membership
        from app.rate_limit import _REQUESTS
        from fastapi.testclient import TestClient
        from app.operator_repository import load_campaign_monitoring
        from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf
        client=TestClient(app)
        actor=AuthPrincipal(str(users['campaign_manager']),'campaign_manager@example.com',str(org_a),'Synthetic','campaign_manager',False)
        monitor=load_campaign_monitoring(actor,'closed'); report=asdict(load_campaign_final_report('closed',actor)); report.pop('generated_at')
        with psycopg.connect(target) as c: history=snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))
        def headers(role='approver',org=org_a):
            return {'Authorization':'Bearer '+issue_access_token(Membership(str(users[role]),role+'@example.com',str(org),'Synthetic',role,False))}
        def call(method,path,status=200,body=None,role='approver',org=org_a):
            _REQUESTS.clear(); response=client.request(method,path,json=body,headers=headers(role,org))
            assert response.status_code==status,(method,path,status,response.status_code,response.text)
            return response.json()
        def email(campaign='a',pid=p_a,name='Recibo disponible'):
            identity=call('POST',f'/v1/operator/campaigns/{campaign}/emails',201,{'name':name,'scenario':name,'idempotency_key':str(uuid4())},role='campaign_manager')['email']['email_id']
            root=f'/v1/operator/campaigns/{campaign}/emails/{identity}'
            call('PUT',root+'/recipients',body={'expected_version':1,'idempotency_key':str(uuid4()),'participant_ids':[str(pid)]},role='campaign_manager')
            return root
        root=email(name='Email A'); root_b=email(name='Email B'); root_c=email(pid=p_shared,name='Email C'); outside=email('other',p_other)
        def version(path): return call('GET',path+'/reviews')['email']['version']
        def generate(path,parent=None):
            with patch('app.campaign_generator.get_ai_provider',return_value=None):
                return call('POST',path+'/revisions/generate',201,{'expected_version':version(path),'idempotency_key':str(uuid4()),
                    **({'parent_revision_id':parent['revision_id'],'parent_revision_hash':parent['content_hash']} if parent else {})},role='campaign_manager')
        def decide(revision,path,decision='approved'):
            return call('POST',path+'/revisions/'+revision['revision_id']+'/review',body={'expected_version':version(path),
                'idempotency_key':str(uuid4()),'revision_hash':revision['content_hash'],'decision':decision})
        selection_path='/v1/operator/campaigns/a/execution-selection'
        def ids(*paths): return [p.rsplit('/',1)[1] for p in paths]
        def preview(*paths): return call('POST',selection_path+'/preview',body={'email_ids':ids(*paths)},role='campaign_manager')
        def confirm_body(p,*paths): return {'email_ids':ids(*paths),'selection_id':p['selection']['selection_id'],
            'selection_hash':p['selection_hash'],'preview_hash':p['preview_hash'],'expected_version':p['expected_version'],'idempotency_key':str(uuid4())}
        def select(*paths):
            p=preview(*paths)
            return call('POST',selection_path+'/select',body=confirm_body(p,*paths),role='campaign_manager')
        def current(): return call('GET',selection_path)
        def withdrawal(state):
            s=state['selection']; return {'selection_id':s['selection_id'],'selection_hash':s['content_hash'],
                'expected_version':s['version'],'idempotency_key':str(uuid4())}
        assert current()['selection'] is None
        assert not preview(root)['can_confirm']
        r1=generate(root); rb=generate(root_b); rc=generate(root_c); ro=generate(outside)
        for r,path in [(r1,root),(rb,root_b),(rc,root_c),(ro,outside)]: decide(r,path)
        assert current()['selection'] is None  # Neither generation, recipients nor approval selects.
        with psycopg.connect(target) as c:
            frozen=snapshot(c,('campaign_email_recipient_sets','campaign_email_recipient_members','campaign_revision_reviews','campaign_email_revisions','ai_campaign_drafts','campaigns'))
            read_before=snapshot(c,TABLES+('security_audit_logs',))
        p=preview(root,root_c); assert preview(root_c,root)['preview_hash']==p['preview_hash']
        assert p['counts']['selected_emails']==2 and p['counts']['intended_deliveries']==2
        assert p['counts']['unique_recipients']==2 and p['counts']['shared_mailboxes']==1
        assert p['excluded_email_ids']==ids(root_b)
        overlapping=preview(root,root_b)
        assert overlapping['counts']['intended_deliveries']==2 and overlapping['counts']['unique_recipients']==1
        call('GET',selection_path); call('GET',root+'/effective-content')
        with psycopg.connect(target) as c: assert snapshot(c,TABLES+('security_audit_logs',))==read_before
        payload=confirm_body(p,root,root_c)
        first=call('POST',selection_path+'/select',body=payload,role='campaign_manager')
        replay=call('POST',selection_path+'/select',body=payload,role='campaign_manager')
        assert replay['replayed'] and replay['selection']==first['selection']
        call('POST',selection_path+'/select',409,{**payload,'email_ids':ids(root)},role='campaign_manager')
        call('POST',selection_path+'/select',409,payload,role='platform_admin')
        assert current()['usable'] and set(i['email_id'] for i in current()['items'])==set(ids(root,root_c))
        assert set(i['revision_id'] for i in current()['items'])=={r1['revision_id'],rc['revision_id']}
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM campaign_execution_items').fetchone()==(2,)
            assert snapshot(c,('campaign_email_recipient_sets','campaign_email_recipient_members','campaign_revision_reviews','campaign_email_revisions','ai_campaign_drafts','campaigns'))==frozen
            assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
        checks+=['A_C_exact_B_approved_excluded','reads_and_preview_NO_writes','generation_recipients_approval_NOT_selection',
            'exact_revision_recipient_artifacts_and_selected_population','durable_idempotent_replay_NO_duplicate_items',
            'selection_NO_recipient_approval_draft_campaign_delivery_event_guard_mutation']
        select(root_c)
        assert current()['usable'] and [item['email_id'] for item in current()['items']]==ids(root_c)
        assert set(current()['selection']['excluded_email_ids'])==set(ids(root,root_b))
        with psycopg.connect(target) as c:
            assert snapshot(c,('campaign_email_recipient_sets','campaign_email_recipient_members','campaign_revision_reviews','campaign_email_revisions','ai_campaign_drafts','campaigns'))==frozen
        select(root,root_c)
        checks+=['replace_A_C_with_C_deselects_A_preserves_all_content','overlapping_recipients_unique_denominator_NOT_deliveries']
        selected_before_change=current()['selection']['document']
        # Generating another revision does not silently replace an effective approved snapshot.
        r2=generate(root,parent=r1); assert current()['usable']
        assert current()['items'][0 if current()['items'][0]['email_id']==ids(root)[0] else 1]['revision_id']==r1['revision_id']
        p=preview(root,root_c); decide(r2,root)
        call('POST',selection_path+'/select',409,confirm_body(p,root,root_c),role='campaign_manager')
        assert not current()['usable'] and current()['selection']['document']==selected_before_change
        select(root,root_c); assert current()['usable']
        decide(r2,root,decision='correction_requested'); assert not current()['usable']
        assert not preview(root,root_c)['can_confirm']
        decide(r2,root); select(root,root_c)
        decide(r2,root,decision='rejected'); assert not current()['usable']
        decide(r2,root); select(root,root_c)
        checks+=['new_unreviewed_revision_keeps_selected_bytes','changed_approved_revision_stales_preview_and_blocks_existing_intent',
            'correction_and_rejection_withdraw_effective_NO_fallback']
        # Current recipient snapshot version and participant consent/address are revalidated.
        p=preview(root,root_c)
        call('PUT',root+'/recipients',body={'expected_version':version(root),'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]},role='campaign_manager')
        assert not current()['usable']
        call('POST',selection_path+'/select',409,confirm_body(p,root,root_c),role='campaign_manager')
        r3=generate(root,parent=r2); decide(r3,root); select(root,root_c)
        p=preview(root,root_c)
        with psycopg.connect(target) as c: c.execute('UPDATE participants SET consent=false WHERE id=%s',(p_a,))
        assert not current()['usable'] and not preview(root,root_c)['can_confirm']
        call('POST',selection_path+'/select',409,confirm_body(p,root,root_c),role='campaign_manager')
        # Withdrawal remains possible even after approval/consent becomes unusable.
        wd=withdrawal(current()); result=call('POST',selection_path+'/deselect',body=wd,role='campaign_manager')
        assert result['selection']['state']=='not_selected' and result['counts']['intended_deliveries']==0
        assert call('POST',selection_path+'/deselect',body=wd,role='campaign_manager')['replayed']
        call('POST',selection_path+'/deselect',409,{**withdrawal(current())},role='campaign_manager')
        with psycopg.connect(target) as c: c.execute('UPDATE participants SET consent=true WHERE id=%s',(p_a,))
        select(root,root_c)
        with psycopg.connect(target) as c: c.execute("UPDATE participants SET email='changed@example.com' WHERE id=%s",(p_a,))
        assert not current()['usable']
        with psycopg.connect(target) as c: c.execute('UPDATE participants SET email=%s WHERE id=%s',(str(p_a)+'@example.com',p_a))
        p=preview(root,root_c)
        with psycopg.connect(target) as c: c.execute("UPDATE organization_authorizations SET allowed_end_date=allowed_end_date+INTERVAL '1 day' WHERE id=%s",(auth_a,))
        assert not current()['usable']
        call('POST',selection_path+'/select',409,confirm_body(p,root,root_c),role='campaign_manager')
        select(root,root_c)
        with psycopg.connect(target) as c: c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()-INTERVAL '1 second' WHERE id=%s",(auth_a,))
        assert not current()['usable']
        with psycopg.connect(target) as c: c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()+INTERVAL '30 days' WHERE id=%s",(auth_a,))
        select(root,root_c)
        assert not call('GET',selection_path+'?version=2')['usable']
        assert call('GET',selection_path+'?version=2')['selection']['document']==first['selection']['document']
        checks+=['recipient_version_change_detected_even_same_members','consent_revocation_blocks_preview_and_use','participant_address_change_blocks_use',
            'authorization_valid_window_change_and_expiry_detected','deselect_preserves_snapshots_can_withdraw_invalid_scope','repeated_deselect_same_key_replay_new_key_conflict','history_read_NO_execution_authority']
        # All roles and manipulated parent IDs, JWT revocation and write rollback.
        for role in roles:
            internal=role in {'platform_admin','campaign_manager','approver'}
            call('GET',selection_path,200 if internal else 403,role=role)
            call('POST',selection_path+'/preview',200 if internal else 403,{'email_ids':ids(root)},role=role)
            if role not in {'platform_admin','campaign_manager'}:
                call('POST',selection_path+'/select',403,confirm_body(preview(root),root),role=role)
                call('POST',selection_path+'/deselect',403,withdrawal(current()),role=role)
        for foreign in [str(uuid4()),ids(outside)[0]]:
            call('POST',selection_path+'/preview',404,{'email_ids':[foreign]})
        call('GET',selection_path,404,org=org_b,role='platform_admin')
        call('POST',selection_path+'/preview',404,{'email_ids':ids(root)},org=org_b,role='platform_admin')
        with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['campaign_manager'],))
        call('POST',selection_path+'/select',401,payload,role='campaign_manager')
        with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['campaign_manager'],))
        from app.campaign_selections import _build_preview
        pending=confirm_body(preview(root,root_c),root,root_c)
        def revoke_after_preview(*args):
            value=_build_preview(*args)
            with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['campaign_manager'],))
            return value
        with psycopg.connect(target) as c: before=snapshot(c,TABLES)
        with patch('app.campaign_selections._build_preview',side_effect=revoke_after_preview):
            call('POST',selection_path+'/select',401,pending,role='campaign_manager')
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['campaign_manager'],)); assert snapshot(c,TABLES)==before
        checks+=['eight_roles_separate_read_select_approve','cross_org_campaign_unknown_Email_denied','revoked_membership_replay_denied','revocation_during_confirmation_atomic_rollback']
        # Concurrent identical retry, distinct replacements, select vs withdraw.
        def concurrent(requests):
            from concurrent.futures import ThreadPoolExecutor
            _REQUESTS.clear()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(lambda pair:client.post(selection_path+pair[0],json=pair[1],headers=headers('campaign_manager')),requests))
        pending=confirm_body(preview(root,root_c),root,root_c)
        results=concurrent([('/select',pending),('/select',pending)])
        assert [r.status_code for r in results]==[200,200]
        assert sum(r.json()['replayed'] for r in results)==1
        a=confirm_body(preview(root),root); b=confirm_body(preview(root_c),root_c)
        results=concurrent([('/select',a),('/select',b)])
        assert sorted(r.status_code for r in results)==[200,409]
        a=confirm_body(preview(root,root_c),root,root_c); b=withdrawal(current())
        results=concurrent([('/select',a),('/deselect',b)])
        assert sorted(r.status_code for r in results)==[200,409]
        select(root,root_c)
        # Simultaneous B07 approval / B06 recipient replacement with confirmation:
        # selection commits old exact snapshot before change OR gets stale conflict.
        def race_change(function):
            from concurrent.futures import ThreadPoolExecutor
            pending=confirm_body(preview(root,root_c),root,root_c); _REQUESTS.clear()
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1=pool.submit(lambda:client.post(selection_path+'/select',json=pending,headers=headers('campaign_manager')))
                f2=pool.submit(function); selection_response=f1.result(); changed=f2.result()
            assert selection_response.status_code in {200,409} and changed.status_code==200,(selection_response.text,changed.text)
            assert not current()['usable']
        change={'expected_version':version(root),'idempotency_key':str(uuid4()),'revision_hash':r3['content_hash'],'decision':'approved'}
        race_change(lambda:client.post(root+'/revisions/'+r3['revision_id']+'/review',json=change,headers=headers()))
        select(root,root_c)
        change={'expected_version':version(root),'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]}
        race_change(lambda:client.put(root+'/recipients',json=change,headers=headers('campaign_manager')))
        r4=generate(root,parent=r3); decide(r4,root); select(root,root_c)
        checks+=['concurrent_same_key_one_version_one_replay','concurrent_replacements_one_winner_one_409','concurrent_select_deselect_consistent',
            'concurrent_approval_change_old_exact_or_stale_never_silent_substitution','concurrent_recipient_change_old_exact_or_stale']
        # No selected legacy/active/closed/claims. The Live Test cursor double
        # tests defensive cardinality only; no run or authorized address is created.
        assert call('GET','/v1/operator/campaigns/closed/execution-selection')['selection'] is None
        call('POST','/v1/operator/campaigns/closed/execution-selection/preview',409,{'email_ids':[str(legacy_email)]})
        call('POST','/v1/operator/campaigns/live/execution-selection/preview',409,{'email_ids':ids(root)})
        from app.campaign_selections import _unitary
        from app.domain_contracts import ExecutionSelection
        manifest=ExecutionSelection.model_validate(current()['selection']['document'])
        class LiveCursor:
            def execute(self,*args): pass
            def fetchone(self): return {'live':True}
        try: _unitary(LiveCursor(),'a',manifest)
        except Exception as exc: assert getattr(exc,'status_code',None)==409
        else: raise AssertionError('Live cardinality')
        p=preview(root); assert p['counts']['intended_deliveries']==1
        _unitary(LiveCursor(),'a',ExecutionSelection.model_validate(p['selection']))
        checks+=['legacy_NO_inferred_selection_NO_backfill','closed_live_compatible_execution_locked','Live_Test_unitary_contract_NO_run_guard_creation']
        # Direct PostgreSQL checks, independent of API ownership validation.
        with psycopg.connect(target) as c:
            good=c.execute('SELECT document FROM campaign_execution_items ORDER BY selection_version DESC,position LIMIT 1').fetchone()[0]
            row=c.execute('SELECT id,version,organization_id,campaign_id FROM campaign_execution_selections ORDER BY version DESC LIMIT 1').fetchone()
            c.execute('SET LOCAL ROLE hooklight_rls_runtime'); c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            for table in TABLES: assert c.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()==(0,)
            for table in TABLES:
                denied(c,sql.SQL('DELETE FROM {}').format(sql.Identifier(table)),(),'42501')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            denied(c,'UPDATE campaign_execution_selections SET state=%s',('not_selected',),'42501')
            insert='''INSERT INTO campaign_execution_items(selection_id,selection_version,organization_id,campaign_id,email_id,position,
                revision_id,revision_hash,approval_id,set_id,set_version,set_hash,document) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)'''
            from app.domain_contracts import RecipientSet,document_hash
            def item_params(doc,email_id=None,campaign='a',org=org_a,position=99,approval=None,set_id=None):
                return (row[0],row[1],org,campaign,email_id or doc['revision']['email_id'],position,doc['revision']['revision_id'],
                    doc['approval']['revision_hash'],approval or doc['approval']['approval_id'],set_id or doc['recipients']['recipient_set_id'],
                    doc['recipients']['version'],document_hash('recipient_set',RecipientSet.model_validate(doc['recipients'])),json.dumps(doc))
            denied(c,insert,item_params(good,email_id=uuid4()),'23503')
            denied(c,insert,item_params(good,campaign='other'),'23503')
            denied(c,insert,item_params(good,org=org_b),'42501')
            denied(c,insert,item_params(good,approval=uuid4()),'23503')
            denied(c,insert,item_params(good,set_id=uuid4()),'23503')
            denied(c,insert,item_params(good),'23514')  # position outside manifest
            denied(c,insert,item_params(good,position=1 if str(good['revision']['email_id'])==current()['items'][0]['email_id'] else 2),'23505')
            c.execute('RESET ROLE')
            denied(c,'UPDATE campaign_execution_selections SET state=%s',('not_selected',),'23514')
            denied(c,'DELETE FROM campaign_execution_items',(),'23514')
            # The deferred completeness constraint rejects a parent with no items.
            with c.cursor(row_factory=dict_row) as cur:
                parent=cur.execute('SELECT * FROM campaign_execution_selections ORDER BY version DESC LIMIT 1').fetchone()
            incomplete={**parent['document'],'version':parent['version']+1}
            with c.transaction(force_rollback=True):
                c.execute('''INSERT INTO campaign_execution_selections(id,version,organization_id,campaign_id,state,content_hash,document,
                    excluded_email_ids,authority,created_by) VALUES(%s,%s,%s,%s,'selected',%s,%s::jsonb,%s::jsonb,%s::jsonb,%s)''',
                    (parent['id'],parent['version']+1,org_a,'a','a'*64,json.dumps(incomplete),json.dumps(parent['excluded_email_ids']),json.dumps(parent['authority']),users['campaign_manager']))
                denied(c,'SET CONSTRAINTS ALL IMMEDIATE',(),'23514')
            assert c.execute('SELECT count(*) FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()==(2,)
            assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
            schema(c)
        checks+=['DB_FORCE_RLS_read_write_cross_org_denied','DB_full_compound_FKs_no_orphan_cross_campaign_approval_set',
            'DB_duplicate_and_manifest_position_rejected','DB_deferred_incomplete_manifest_rejected','DB_immutable_owner_and_runtime','legacy_two_tenantless_drafts_preserved']
        os.environ['HOOKLIGHT_EXECUTION_SELECTION_WRITES_ENABLED']='false'
        call('POST',selection_path+'/select',404,confirm_body(preview(root),root),role='campaign_manager'); current()
        os.environ['HOOKLIGHT_EXECUTION_SELECTION_WRITES_ENABLED']='true'
        assert load_campaign_monitoring(actor,'closed')==monitor
        after=asdict(load_campaign_final_report('closed',actor)); after.pop('generated_at'); assert after==report
        assert build_campaign_final_report_pdf(load_campaign_final_report('closed',actor)).startswith(b'%PDF-')
        checks+=['logical_rollback_write_disabled_reads_preserved','historical_monitoring_and_PDF_semantics_preserved']
        with psycopg.connect(source) as c:
            real_after=snapshot(c,real_tables); assert real_after==real_before,[t for t in real_tables if real_after[t]!=real_before[t]]
            periodic_after=snapshot(c,['simulation_workbook_sync'])
        print(json.dumps({'database':dbname,'checks':checks,'passed':len(checks),'real_tables_preserved':len(real_tables),
            'periodic_before':periodic_before,'periodic_after':periodic_after,'external_calls':0,'deliveries_created':0},ensure_ascii=False))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            with psycopg.connect(admin,autocommit=True) as c: c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('temporary_database_removed=ok')


if __name__=='__main__': main()
