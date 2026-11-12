"""B09 PostgreSQL/API acceptance; disposable DB, no lifespan or external calls."""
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

MIGRATION='040_create_manifest_schedules.sql'
TABLES=('campaign_manifest_schedules','campaign_schedule_intentions','campaign_schedule_requests')


def schema(c):
    rows=c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==3 and all(row==(True,True) for row in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    for table in TABLES:
        for action in ('UPDATE','DELETE'):
            assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,action)).fetchone()[0]
    assert c.execute("SELECT prosecdef FROM pg_proc WHERE proname='hooklight_manifest_schedule_scope'").fetchone()==(False,)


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
                assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/039_create_execution_selections.sql'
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
            root='/v1/operator/campaigns/'+row['campaign_id']+'/schedule'
            for path in ['/health/ready',root]:
                with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=10) as response:
                    assert response.status==200
                    body=json.load(response)
                    if 'schedule' in body: assert body['schedule'] is None and body['execution_enabled'] is False
            assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()['sha256']==checksum
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b09_%'").fetchone()['n']==0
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

    dbname='hooklight_qa_b09_'+uuid4().hex[:12]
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
        checks+=['DDL_twice_NO_agenda_backfill','FORCE_RLS_NOBYPASSRLS_invoker_append_only','legacy_approved_draft_and_two_orphans_preserved']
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
        from datetime import datetime,timedelta,timezone
        from app.campaign_scheduler import LOCAL_TIMEZONE
        from app.campaign_manifest_schedule import schedule_hash
        schedule_path='/v1/operator/campaigns/a/schedule'
        future=(datetime.now(LOCAL_TIMEZONE)+timedelta(days=2)).date()
        def schedule_preview(**changes):
            chosen=current()['selection']; agenda=call('GET',schedule_path)
            b={'selection_id':chosen['selection_id'],'selection_version':chosen['version'],'selection_hash':chosen['content_hash'],
                'expected_version':agenda['expected_version'],'allowed_start_date':future.isoformat(),
                'allowed_end_date':(future+timedelta(days=5)).isoformat(),'randomization_seed':'acceptance-b09',**changes}
            return b,call('POST',schedule_path+'/preview',body=b,role='campaign_manager')
        def schedule_confirm(b,p,**changes):
            return {**b,'preview_hash':p['preview_hash'],'idempotency_key':str(uuid4()),**changes}
        def planned():return call('GET',schedule_path)
        assert planned()['schedule'] is None
        with psycopg.connect(target) as c: baseline=snapshot(c,TABLES+('campaigns','security_audit_logs','campaign_deliveries'))
        b,p=schedule_preview()
        assert schedule_preview()[1]==p
        assert set(i['email_id'] for i in p['schedule']['items'])==set(ids(root,root_c)) and ids(root_b)[0] not in json.dumps(p)
        assert p['counts']['scheduled_deliveries']==2 and p['counts']['deliveries_created']==0 and not p['deliveries']
        selected=current()['selection']['document']['items']
        for row in p['schedule']['items']:
            item=next(i for i in selected if i['revision']['email_id']==row['email_id'])
            assert row['revision_id']==item['revision']['revision_id'] and row['approval_id']==item['approval']['approval_id']
            assert row['recipient_set_id']==item['recipients']['recipient_set_id'] and row['recipient_set_version']==item['recipients']['version']
            at=datetime.fromisoformat(row['scheduled_at']); assert at.utcoffset()==timedelta(hours=-3) and 7<=at.hour<23
        with psycopg.connect(target) as c:assert snapshot(c,TABLES+('campaigns','security_audit_logs','campaign_deliveries'))==baseline
        payload=schedule_confirm(b,p)
        first=call('POST',schedule_path+'/confirm',body=payload,role='campaign_manager')
        replay=call('POST',schedule_path+'/confirm',body=payload,role='campaign_manager')
        assert replay['replayed'] and replay['schedule']==first['schedule'] and replay['persisted_delivery_count']==0
        assert planned()['usable']
        call('POST',schedule_path+'/confirm',409,{**payload,'randomization_seed':'different'},role='campaign_manager')
        call('POST',schedule_path+'/confirm',409,payload,role='platform_admin')
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM campaign_manifest_schedules').fetchone()==(1,)
            assert c.execute('SELECT count(*) FROM campaign_schedule_intentions').fetchone()==(2,)
            assert c.execute("SELECT status,is_active,activation_status FROM campaigns WHERE id='a'").fetchone()==('draft',False,'pending')
            assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
        checks+=['A_C_exact_B_excluded_in_agenda','time_zone_window_seed_determinism','immutable_revision_approval_set_artifact_draft_references',
            'preview_and_read_zero_effects','durable_replay_after_lost_response','no_delivery_activation_guard_event_effects']
        old_version=planned()['schedule']['version']
        b,p=schedule_preview(randomization_seed='replacement')
        payload=schedule_confirm(b,p)
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda _:client.post(schedule_path+'/confirm',json=payload,headers=headers('campaign_manager')),range(2)))
        assert [r.status_code for r in results]==[200,200] and sorted(r.json()['replayed'] for r in results)==[False,True]
        assert planned()['schedule']['version']==old_version+1
        old=call('GET',schedule_path+'?version='+str(old_version)); assert not old['usable'] and old['schedule']==first['schedule']
        b,p=schedule_preview(randomization_seed='competing')
        proposals=[schedule_confirm(b,p),schedule_confirm(b,p)]
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda body:client.post(schedule_path+'/confirm',json=body,headers=headers('campaign_manager')),proposals))
        assert sorted(r.status_code for r in results)==[200,409]
        checks+=['same_key_concurrent_replacement_one_version','different_keys_expected_version_one_winner','historical_schedule_read_preserved']
        b,p=schedule_preview(); stale=schedule_confirm(b,p)
        newer=generate(root,r1)
        assert planned()['usable'] and planned()['schedule']['items'][next(i for i,r in enumerate(planned()['schedule']['items']) if r['email_id']==ids(root)[0])]['revision_id']==r1['revision_id']
        call('POST',schedule_path+'/confirm',409,stale,role='campaign_manager')
        decide(newer,root); assert not planned()['usable']
        call('POST',schedule_path+'/preview',409,b,role='campaign_manager')
        select(root,root_c); b,p=schedule_preview(); call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        decide(newer,root,'correction_requested'); assert not planned()['usable']
        decide(newer,root);select(root,root_c)
        b,p=schedule_preview();call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        decide(newer,root,'rejected');assert not planned()['usable']
        decide(newer,root);select(root,root_c)
        b,p=schedule_preview();call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        checks+=['new_unapproved_revision_no_latest_substitution_preview_stale','new_approval_requires_selection_reconfirmation','correction_and_rejection_block_old_agenda']
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=false WHERE id=%s',(p_a,))
        assert not planned()['usable']
        b0=b;call('POST',schedule_path+'/preview',409,b0,role='campaign_manager')
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=true WHERE id=%s',(p_a,))
        assert planned()['usable']
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET email=%s WHERE id=%s',('changed@example.com',p_a))
        assert not planned()['usable']
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET email=%s WHERE id=%s',(str(p_a)+'@example.com',p_a))
        assert planned()['usable']
        call('PUT',root+'/recipients',body={'expected_version':version(root),'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]},role='campaign_manager')
        assert not planned()['usable']
        newer=generate(root,newer);decide(newer,root);select(root,root_c)
        b,p=schedule_preview();call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        select(root_c);assert not planned()['usable']
        b,p=schedule_preview();assert [r['email_id'] for r in p['schedule']['items']]==ids(root_c)
        call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        call('POST',selection_path+'/deselect',body=withdrawal(current()),role='campaign_manager');assert not planned()['usable']
        select(root,root_c);b,p=schedule_preview();call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        checks+=['consent_revocation_blocks_until_current_authority_valid','recipient_address_change_detected','new_set_never_resolves_roster_or_substitutes',
            'selection_replacement_and_deselection_block_agenda','reconfirmation_replans_exact_new_selection']
        # Approval, recipients, consent and B08 races: locks keep confirmation atomic.
        for change in ('selection','approval','recipients','consent'):
            b,p=schedule_preview(randomization_seed='race-'+change); proposal=schedule_confirm(b,p)
            if change=='selection':
                pick=preview(root_c); mutation=lambda:client.post(selection_path+'/select',json=confirm_body(pick,root_c),headers=headers('campaign_manager'))
            elif change=='approval':
                mutation=lambda:client.post(root+'/revisions/'+newer['revision_id']+'/review',json={'expected_version':version(root),'idempotency_key':str(uuid4()),'revision_hash':newer['content_hash'],'decision':'approved'},headers=headers())
            elif change=='recipients':
                v=version(root);mutation=lambda:client.put(root+'/recipients',json={'expected_version':v,'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]},headers=headers('campaign_manager'))
            else:
                def mutation():
                    with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=false WHERE id=%s',(p_a,))
            with ThreadPoolExecutor(2) as pool:
                f1=pool.submit(lambda:client.post(schedule_path+'/confirm',json=proposal,headers=headers('campaign_manager')));f2=pool.submit(mutation)
                result=f1.result();m=f2.result()
            assert result.status_code in (200,409),result.text
            assert m is None or m.status_code==200,m.text if m is not None else ''
            assert not planned()['usable']
            if change=='consent':
                with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=true WHERE id=%s',(p_a,))
            if change=='recipients':newer=generate(root,newer)
            if change in ('approval','recipients'):decide(newer,root)
            select(root,root_c);b,p=schedule_preview();call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        checks+=['race_selection_vs_schedule_consistent','race_approval_vs_schedule_consistent','race_recipient_set_vs_schedule_consistent','race_consent_vs_schedule_consistent']
        b,p=schedule_preview()
        for role in roles:
            internal=role in ('platform_admin','campaign_manager','approver');manager=role in ('platform_admin','campaign_manager')
            call('GET',schedule_path,200 if internal else 403,role=role)
            call('POST',schedule_path+'/preview',200 if manager else 403,b,role=role)
            if not manager:call('POST',schedule_path+'/confirm',403,schedule_confirm(b,p),role=role)
        assert client.get(schedule_path).status_code==401
        call('GET',schedule_path,404,org=org_b,role='platform_admin')
        call('POST',schedule_path+'/confirm',404,schedule_confirm(b,p),role='platform_admin',org=org_b)
        call('POST','/v1/operator/campaigns/other/schedule/preview',409,b,role='campaign_manager')
        with patch('app.auth.resolve_session_membership',return_value=None):
            assert client.post(schedule_path+'/confirm',json=schedule_confirm(b,p),headers=headers('campaign_manager')).status_code==401
        from app.campaign_manifest_schedule import confirm_manifest_schedule,ManifestScheduleConfirmInput
        with patch('app.campaign_manifest_schedule.auth.resolve_session_membership',return_value=None):
            try:confirm_manifest_schedule(actor,'a',ManifestScheduleConfirmInput(**schedule_confirm(b,p)));assert False
            except Exception as e:assert getattr(e,'status_code',0)==401
        checks+=['eight_roles_read_schedule_distinct','JWT_revocation_before_and_during_operation','cross_org_and_cross_campaign_denied']
        for changes in ({'allowed_start_date':(future-timedelta(days=4)).isoformat()},{'allowed_end_date':(future+timedelta(days=60)).isoformat()},
            {'selection_hash':'a'*64},{'selection_version':2},{'selection_id':str(uuid4())}):
            call('POST',schedule_path+'/preview',409,{**b,**changes},role='campaign_manager')
        call('POST',schedule_path+'/confirm',422,{**schedule_confirm(b,p),'activate':True},role='campaign_manager')
        call('POST',schedule_path+'/preview',422,{**b,'timezone':'UTC'},role='campaign_manager')
        call('POST',schedule_path+'/confirm',409,{**schedule_confirm(b,p),'preview_hash':'a'*64},role='campaign_manager')
        with psycopg.connect(target) as c:c.execute("UPDATE campaigns SET end_date=NOW()+INTERVAL '1 hour' WHERE id='a'")
        assert not planned()['usable']
        with psycopg.connect(target) as c:c.execute("UPDATE campaigns SET end_date=NOW()+INTERVAL '30 days' WHERE id='a'")
        with psycopg.connect(target) as c:c.execute("UPDATE organization_authorizations SET notes='changed policy' WHERE id=%s",(auth_a,))
        # Notes are non-authoritative. Exact window and consent policy are authoritative.
        assert planned()['usable']
        with psycopg.connect(target) as c:c.execute("UPDATE organization_authorizations SET allowed_end_date=allowed_end_date-INTERVAL '1 day' WHERE id=%s",(auth_a,))
        assert not planned()['usable']
        with psycopg.connect(target) as c:c.execute("UPDATE organization_authorizations SET allowed_end_date=allowed_end_date+INTERVAL '1 day' WHERE id=%s",(auth_a,))
        checks+=['past_outside_window_false_selection_wrong_hash_timezone_rejected','campaign_and_authorization_window_revalidated']
        # Existing institution-wide minute uniqueness is respected by new plans.
        other_selection_path='/v1/operator/campaigns/other/execution-selection'
        op=call('POST',other_selection_path+'/preview',body={'email_ids':ids(outside)},role='campaign_manager')
        obody={'email_ids':ids(outside),'selection_id':op['selection']['selection_id'],'selection_hash':op['selection_hash'],
            'preview_hash':op['preview_hash'],'expected_version':op['expected_version'],'idempotency_key':str(uuid4())}
        call('POST',other_selection_path+'/select',body=obody,role='campaign_manager')
        other_body={**b,'selection_id':op['selection']['selection_id'],'selection_version':op['selection']['version'],
            'selection_hash':op['selection_hash'],'expected_version':1}
        from app.campaign_scheduler import build_manifest_schedule
        occupied_at=planned()['schedule']['items'][0]['scheduled_at']
        def force_collision(*args):
            rows=build_manifest_schedule(*args)
            for row in rows:
                row['scheduled_at']=occupied_at;row['local_date']=datetime.fromisoformat(occupied_at).date().isoformat()
                row['is_working_hours']=9<=datetime.fromisoformat(occupied_at).hour<18
            return rows
        with patch('app.campaign_manifest_schedule.build_manifest_schedule',side_effect=force_collision):
            call('POST','/v1/operator/campaigns/other/schedule/preview',409,other_body,role='campaign_manager')
        other_plan=call('POST','/v1/operator/campaigns/other/schedule/preview',body=other_body,role='campaign_manager')
        call('POST','/v1/operator/campaigns/other/schedule/confirm',body=schedule_confirm(other_body,other_plan),role='campaign_manager')
        checks+=['cross_campaign_minute_capacity_no_overlap_with_latest_agenda_or_legacy_delivery']
        call('POST',schedule_path+'/preview',409,{'emails_per_participant':1},role='campaign_manager')
        call('POST',schedule_path+'/confirm',409,{'emails_per_participant':1},role='campaign_manager')
        legacy_body={'campaign_id':'a','participants':[{'participant_id':str(p_a),'email':str(p_a)+'@example.com'}],
            'allowed_start_date':future.isoformat(),'allowed_end_date':(future+timedelta(days=5)).isoformat(),'emails_per_participant':1}
        call('POST','/v1/campaigns/schedule/commit',409,legacy_body,role='campaign_manager')
        call('POST','/v1/operator/campaigns/a/activate',409,{'confirmation':'ACTIVAR'},role='approver')
        legacy_preview=call('POST','/v1/operator/campaigns/closed/schedule/preview',body={'emails_per_participant':1},role='campaign_manager')
        assert legacy_preview['execution_enabled'] is False
        checks+=['legacy_operator_and_generic_writes_no_bypass','activation_new_model_denied','legacy_preview_and_history_preserved']
        # Direct SQL integrity: runtime RLS, immutable evidence, exhaustive coverage.
        with psycopg.connect(target,row_factory=dict_row) as c:
            s=c.execute("SELECT * FROM campaign_manifest_schedules WHERE campaign_id='a' ORDER BY version DESC LIMIT 1").fetchone()
            i=c.execute('SELECT * FROM campaign_schedule_intentions WHERE schedule_id=%s AND schedule_version=%s ORDER BY position LIMIT 1',(s['id'],s['version'])).fetchone()
            c.execute('SET LOCAL ROLE hooklight_rls_runtime');c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            assert c.execute('SELECT count(*) AS n FROM campaign_manifest_schedules').fetchone()['n']==0
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            c.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(str(users['campaign_manager']),))
            columns=list(i); values=[i[k] if k!='document' else json.dumps(i[k]) for k in columns]
            insert='INSERT INTO campaign_schedule_intentions('+','.join(columns)+') VALUES('+','.join('%s::jsonb' if k=='document' else '%s' for k in columns)+')'
            denied(c,insert,tuple(values),'23505')
            denied(c,'UPDATE campaign_manifest_schedules SET content_hash=%s',('a'*64,),'42501')
            denied(c,'DELETE FROM campaign_schedule_intentions',(),'42501')
            c.execute('RESET ROLE')
            denied(c,'DELETE FROM campaign_schedule_intentions',(),'23514')
            denied(c,"UPDATE campaigns SET activation_status='authorized' WHERE id='a'",(),'23514')
            def parent(doc):
                return c.execute('''INSERT INTO campaign_manifest_schedules(id,version,organization_id,campaign_id,selection_id,selection_version,
                  selection_hash,content_hash,document,created_by) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)''',
                  (s['id'],s['version']+1,org_a,'a',s['selection_id'],s['selection_version'],s['selection_hash'],schedule_hash('schedule',doc),json.dumps(doc),users['campaign_manager']))
            for change in ('missing','other_email','wrong_revision','wrong_approval','wrong_set','wrong_artifact','wrong_draft','wrong_org','duplicate','past','timezone','out_of_order'):
                with c.transaction(force_rollback=True):
                    doc=json.loads(json.dumps(s['document']));doc['version']=s['version']+1
                    if change=='timezone':doc['timezone']='UTC'
                    if change=='missing':doc['items']=doc['items'][:-1]
                    if change=='other_email':doc['items'][0]['email_id']=ids(root_b)[0]
                    if change=='wrong_revision':doc['items'][0]['revision_id']=str(uuid4())
                    if change=='wrong_approval':doc['items'][0]['approval_id']=str(uuid4())
                    if change=='wrong_set':doc['items'][0]['recipient_set_version']+=1
                    if change=='wrong_artifact':doc['items'][0]['artifact_id']=str(uuid4())
                    if change=='wrong_draft':doc['items'][0]['draft_id']=str(uuid4())
                    if change=='past':doc['items'][0]['scheduled_at']=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
                    if change=='duplicate':doc['items'].append(doc['items'][0])
                    if change=='out_of_order':doc['items'][0]['sequence_number']=9
                    try:
                        parent(doc)
                        for position,row in enumerate(doc['items'],1):
                            c.execute('''INSERT INTO campaign_schedule_intentions(schedule_id,schedule_version,organization_id,campaign_id,
                              selection_id,selection_version,email_id,intention_id,position,revision_id,artifact_id,participant_id,draft_id,
                              sequence_number,scheduled_for,document) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)''',
                              (s['id'],s['version']+1,org_b if change=='wrong_org' else org_a,'a',s['selection_id'],s['selection_version'],
                               row['email_id'],row['intention_id'],position,row['revision_id'],row['artifact_id'],row['participant_id'],
                               row['draft_id'],row['sequence_number'],row['scheduled_at'],json.dumps(row)))
                        c.execute('SET CONSTRAINTS ALL IMMEDIATE');raise AssertionError(change+' accepted')
                    except psycopg.Error as e:assert e.sqlstate in ('23503','23505','23514','42501'),(change,e)
            assert c.execute('SELECT count(*) AS n FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()['n']==2
            c.execute('RESET ROLE')
        with psycopg.connect(target) as c:schema(c)
        checks+=['SQL_FORCE_RLS_NOBYPASSRLS_append_only','SQL_missing_B_unselected_wrong_approval_set_artifact_draft_org_rejected',
            'SQL_unique_intention_duplicate_past_timezone_order_rejected','SQL_activation_guard_block_B10','two_tenantless_drafts_untouched']
        os.environ['HOOKLIGHT_MANIFEST_SCHEDULE_WRITES_ENABLED']='false'
        call('POST',schedule_path+'/confirm',404,schedule_confirm(*schedule_preview()),role='campaign_manager')
        assert planned()['schedule']
        os.environ['HOOKLIGHT_MANIFEST_SCHEDULE_WRITES_ENABLED']='true'
        checks+=['logical_rollback_disables_confirm_preserves_reads']
        assert load_campaign_monitoring(actor,'closed')==monitor
        final=asdict(load_campaign_final_report('closed',actor));final.pop('generated_at');assert final==report
        pdf=build_campaign_final_report_pdf(load_campaign_final_report('closed',actor));assert pdf.startswith(b'%PDF')
        with psycopg.connect(target) as c:assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
        checks+=['legacy_monitoring_and_PDF_population_identical','planned_intentions_never_count_as_sent','no_claim_transport_real_recipient_usage']

        os.environ['HOOKLIGHT_DATABASE_URL']=source
        with psycopg.connect(source) as c:
            real_after=snapshot(c,real_tables); periodic_after=snapshot(c,['simulation_workbook_sync'])
        assert real_after==real_before,[t for t in real_tables if real_after[t]!=real_before[t]]
        print(json.dumps({'checks':checks,'count':len(checks),'result':'PASS','real_tables_preserved':len(real_tables),
            'periodic_workbook':{'before':periodic_before,'after':periodic_after},'external_calls':0,'worker':False},ensure_ascii=False))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('Disposable database removed: '+dbname)


if __name__=='__main__': main()
