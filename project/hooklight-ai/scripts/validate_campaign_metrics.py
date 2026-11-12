"""B11 + full B10 PostgreSQL/API acceptance; disposable DB, no lifespan or external calls."""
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

MIGRATION='042_create_email_revision_metrics.sql'
TABLES=('campaign_execution_activations','campaign_execution_units')


def schema(c):
    rows=c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==2 and all(row==(True,True) for row in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    assert c.execute("SELECT prosecdef FROM pg_proc WHERE proname='hooklight_validate_manifest_execution'").fetchone()==(False,)
    for table in TABLES:
        assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,'DELETE')).fetchone()[0]


def snapshot(c,tables):
    # Adding a nullable execution FK does not change historical Delivery values.
    result={}
    for table in tables:
        expression="(to_jsonb(t)-'execution_unit_id')::text" if table=='campaign_deliveries' else 'to_jsonb(t)::text'
        rows=c.execute(sql.SQL('SELECT '+expression+' FROM {} t ORDER BY 1').format(sql.Identifier(table))).fetchall()
        result[table]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
    return result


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
                assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/041_create_manifest_execution.sql'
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
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b11_%'").fetchone()['n']==0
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

    dbname='hooklight_qa_b11_'+uuid4().hex[:12]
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
            for event in ('sent','open','click'): c.execute("INSERT INTO events(campaign_id,user_id,event_type,delivery_id,event_time) VALUES('closed',%s,%s,%s,NOW()-INTERVAL '2 days')",(p_shared,event,delivery))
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
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_MODE='local_safe',HOOKLIGHT_AI_PROVIDER='none',HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED='false')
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
        r1=generate(root); r1=generate(root,r1); rb=generate(root_b); rc=generate(root_c); rc=generate(root_c,rc); rc=generate(root_c,rc); rc=generate(root_c,rc); ro=generate(outside)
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

        from app.campaign_execution import (claim_manifest_execution,dispatch_manifest_execution,complete_manifest_execution,
            ExecutionDispatchInput,ExecutionCompletionInput,ExecutionActivationInput,technical_principal)
        from uuid import UUID
        from app.orchestration_security import issue_orchestration,execution_resource
        from app.operator_repository import OperatorRepositoryError
        os.environ.update(HOOKLIGHT_EMAIL_TRANSPORT='mailpit',HOOKLIGHT_MAILPIT_HOST='mailpit',HOOKLIGHT_MAILPIT_PORT='1025')
        ap='/v1/operator/campaigns/a/activate'
        ep='/v1/operator/campaigns/a/execution'
        preview_activation=call('POST',ep+'/preview')
        activation={k:v for k,v in preview_activation.items() if k in ('schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash')}
        activation.update(confirmation='ACTIVAR',idempotency_key=str(uuid4()))
        for role in ('campaign_manager','analyst','member','partner_admin','partner_manager','partner_analyst'):
            call('POST',ap,403,activation,role=role)
        call('POST',ap,409,{**activation,'schedule_hash':'a'*64})
        call('POST',ap,422,{**activation,'subject':'forged'})
        call('POST',ap,404,activation,org=org_b,role='platform_admin')
        # Pre-admission races and mutation blockers, in rollback-only synthetic transactions.
        sid=first['schedule']['schedule_id'];sv=first['schedule']['version']
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime');c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            assert c.execute('SELECT count(*) FROM campaign_manifest_schedules').fetchone()==(0,)
            denied(c,'SELECT hooklight_validate_manifest_execution(%s,%s,%s,false)',('a',sid,sv),'42501')
            c.execute('RESET ROLE');c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            mutations=[('consent',"UPDATE participants SET consent=false WHERE id=%s",(p_a,)),
                ('address',"UPDATE participants SET email='changed@example.com' WHERE id=%s",(p_a,)),
                ('authority',"UPDATE organization_authorizations SET authorization_confirmed=false WHERE id=%s",(auth_a,)),
                ('intake',"UPDATE intake_submissions SET operator_review_status='pending' WHERE id=%s",(auth_a,)),
                ('campaign',"UPDATE campaigns SET status='cancelled' WHERE id='a'",())]
            for name,statement,args2 in mutations:
                with c.transaction(force_rollback=True):
                    c.execute(statement,args2)
                    denied(c,'SELECT hooklight_validate_manifest_execution(%s,%s,%s,false)',('a',sid,sv),'23514')
                checks.append('preactivation_'+name+'_fail_closed')
        # Replacing selection is real and explicit; old agenda cannot be silently adapted.
        select(root_c)
        call('POST',ap,409,activation)
        select(root,root_c)
        for attempt in range(40):
            b,p=schedule_preview(randomization_seed='b10-final-'+str(attempt))
            if p['schedule']['items'][0]['email_id']==ids(root)[0]:break
        else:raise AssertionError('synthetic A-before-C agenda seed not found')
        first=call('POST',schedule_path+'/confirm',body=schedule_confirm(b,p),role='campaign_manager')
        call('POST',ap,409,activation)
        new_preview=call('POST',ep+'/preview')
        activation={k:v for k,v in new_preview.items() if k in ('schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash')}
        activation.update(confirmation='ACTIVAR',idempotency_key=str(uuid4()))
        # Approval and set changes are append-only events; roll back whole admission experiment.
        with psycopg.connect(target,row_factory=dict_row) as c:
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            original=c.execute('SELECT * FROM campaign_revision_reviews WHERE revision_id=%s',(r1['revision_id'],)).fetchone()
            with c.transaction(force_rollback=True):
                c.execute('ALTER TABLE campaign_revision_reviews DISABLE TRIGGER USER')
                c.execute("UPDATE campaign_revision_reviews SET decision='rejected' WHERE id=%s",(original['id'],))
                denied(c,'SELECT hooklight_validate_manifest_execution(%s,%s,%s,false)',('a',first['schedule']['schedule_id'],first['schedule']['version']),'23514')
            with c.transaction(force_rollback=True):
                c.execute('ALTER TABLE campaign_email_recipient_sets DISABLE TRIGGER USER')
                c.execute('''INSERT INTO campaign_email_recipient_sets(id,version,organization_id,campaign_id,email_id,basis,content_hash,document,created_by,provenance)
                    SELECT id,version+1,organization_id,campaign_id,email_id,basis,content_hash,document,created_by,provenance
                    FROM campaign_email_recipient_sets WHERE email_id=%s''',(ids(root)[0],))
                denied(c,'SELECT hooklight_validate_manifest_execution(%s,%s,%s,false)',('a',first['schedule']['schedule_id'],first['schedule']['version']),'23514')
        checks+=['selection_replaced_old_agenda_blocked','agenda_replaced_old_activation_blocked','approval_and_set_hash_revalidated']
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:client.post(ap,json=activation,headers=headers()),range(2)))
        assert [r.status_code for r in results]==[200,200],[(r.status_code,r.text) for r in results]
        assert sorted(r.json()['replayed'] for r in results)==[False,True]
        call('POST',ap,409,{**activation,'idempotency_key':str(uuid4())})
        call('POST',ap,409,{'confirmation':'ACTIVAR'})
        technical=technical_principal(org_a)
        assert claim_manifest_execution(technical,'a')=={'delivery':'idle'}
        with psycopg.connect(target) as c:
            assert c.execute("SELECT count(*) FROM campaign_deliveries WHERE campaign_id='a'").fetchone()==(0,)
        checks+=['activation_authority_idempotency_concurrent','activation_NO_delivery_NO_transport','legacy_activation_no_bypass','future_never_materialized']
        intentions=sorted(first['schedule']['items'],key=lambda x:x['scheduled_at'])
        assert [i['email_id'] for i in intentions]==ids(root,root_c)
        def clock(at):
            # Disposable DB ONLY. Production definition always clock_timestamp().
            with psycopg.connect(target) as c:
                c.execute(sql.SQL("CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS TIMESTAMPTZ LANGUAGE sql VOLATILE SECURITY INVOKER AS {}" ).format(sql.Literal("SELECT '"+at+"'::timestamptz")))
        clock(intentions[0]['scheduled_at'])
        # Revoke consent while claim waits on the same authority row: no unit can slip through.
        with psycopg.connect(target) as revocation:
            revocation.execute('UPDATE participants SET consent=false WHERE id=%s',(UUID(intentions[0]['participant_id']),))
            with ThreadPoolExecutor(1) as pool:
                pending_claim=pool.submit(claim_manifest_execution,technical,'a')
                revocation.commit()
                try:pending_claim.result();raise AssertionError('revoked consent admitted')
                except OperatorRepositoryError as e:assert e.status_code==409
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=true WHERE id=%s',(UUID(intentions[0]['participant_id']),))
        with ThreadPoolExecutor(3) as pool:
            pending=[pool.submit(claim_manifest_execution,technical,'a') for _ in range(2)]
            schedule_race=pool.submit(client.post,schedule_path+'/confirm',json=schedule_confirm(b,p),headers=headers('campaign_manager'))
            claims=[f.result() for f in pending]
            assert schedule_race.result().status_code==409
        assert claims[0]['unit']==claims[1]['unit']
        checks+=['concurrent_consent_revocation_vs_claim_fail_closed','concurrent_schedule_replacement_vs_claim_rejected']
        unit=ExecutionDispatchInput(**claims[0]['unit'])
        with psycopg.connect(target,row_factory=dict_row) as c:
            assert c.execute("SELECT count(*) AS n FROM campaign_deliveries WHERE campaign_id='a'").fetchone()['n']==1
            actual=c.execute('SELECT payload FROM campaign_execution_units WHERE id=%s',(unit.execution_id,)).fetchone()['payload']
            assert actual['artifact_id']==intentions[0]['artifact_id'] and actual['email_id']==intentions[0]['email_id']
            chosen=next(x for x in current()['selection']['document']['items'] if x['revision']['email_id']==actual['email_id'])
            artifact=next(x for x in chosen['revision']['artifacts'] if x['artifact_id']==actual['artifact_id'])
            assert actual['content']==artifact['content'] and actual['recipient']==artifact['recipient']
            assert actual['email_id']!=ids(root_b)[0]
        calls=[]
        def fake(message,token):calls.append(message.model_dump(mode='json'))
        # Callback binding: no JWT or single-use nonce is needed; capability binds every identity/hash.
        capability=issue_orchestration('hooklight-manifest-execute',execution_resource(unit))
        ch={'X-Hooklight-Orchestration':capability,'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'}
        path='/internal/n8n/manifest-execute'
        assert client.post(path,json=unit.model_dump(mode='json')).status_code==403
        for key,value in [('campaign_id','other'),('organization_id',str(org_b)),('delivery_id',str(uuid4())),('payload_hash','0'*64),('schedule_version',99)]:
            assert client.post(path,json={**unit.model_dump(mode='json'),key:value},headers=ch).status_code==403
        assert client.post(path,json={**unit.model_dump(mode='json'),'to_email':'evil@example.com'},headers=ch).status_code==422
        # Consent changes after claim stop transport. Restore only test fixture, never snapshots.
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=false WHERE id=%s',(UUID(actual['participant_id']),))
        response=client.post(path,json=unit.model_dump(mode='json'),headers=ch);assert response.status_code==409,response.text
        with psycopg.connect(target) as c:c.execute('UPDATE participants SET consent=true WHERE id=%s',(UUID(actual['participant_id']),))
        with patch('app.email_transport.capture_email_in_mailpit',side_effect=fake):
            with ThreadPoolExecutor(2) as pool:responses=list(pool.map(lambda _:client.post(path,json=unit.model_dump(mode='json'),headers=ch),range(2)))
            assert all(r.status_code==200 for r in responses),[(r.status_code,r.text) for r in responses]
            assert len(calls)==1
            # Lost response / n8n retry must return the persisted result without SMTP.
            replay_result=client.post(path,json=unit.model_dump(mode='json'),headers=ch).json()
            assert replay_result['delivery']=='sent' and replay_result['replayed']
            assert len(calls)==1
        # Real worker routing and new n8n request adapter, all network replaced by TestClient.
        from app import local_delivery_worker
        def fake_n8n(path2,payload2,**kwargs):
            assert path2=='hooklight-manifest-execute'
            token2=issue_orchestration(path2,kwargs['resource'])
            response2=client.post(path,json=payload2,headers={'X-Hooklight-Orchestration':token2,
                'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'})
            assert response2.status_code==200,response2.text
            return response2.json()
        assert calls[0]['to_email']==actual['recipient']['address'] and calls[0]['subject']==actual['content']['subject']
        with psycopg.connect(target) as c:
            assert c.execute("SELECT count(*) FROM events WHERE delivery_id=%s AND event_type='sent'",(unit.delivery_id,)).fetchone()==(1,)
            assert c.execute("SELECT count(*) FROM campaign_deliveries WHERE campaign_id='a'").fetchone()==(1,)
        checks+=['due_exact_snapshot_A_only_B_never','two_workers_one_durable_unit_delivery','two_n8n_callbacks_one_transport',
            'lost_response_same_result_no_resend','forged_identity_content_recipient_rejected','postclaim_consent_revalidated']
        assert claim_manifest_execution(technical,'a')=={'delivery':'idle'}
        clock(intentions[1]['scheduled_at'])
        second=claim_manifest_execution(technical,'a');unit2=ExecutionDispatchInput(**second['unit'])
        with patch('app.email_transport.capture_email_in_mailpit',side_effect=TimeoutError('response lost')), \
             patch('app.local_delivery_worker.local_delivery_worker_enabled',return_value=True), \
             patch('app.local_delivery_worker._safe_campaigns_due',return_value=[('a',str(org_a))]), \
             patch('app.n8n_orchestrator._post_json',side_effect=fake_n8n):
            assert local_delivery_worker.process_one_due_local_delivery()=='uncertain'
        with patch('app.email_transport.capture_email_in_mailpit',side_effect=AssertionError('must never retry')):
            assert dispatch_manifest_execution(technical,unit2)['delivery']=='uncertain'
        assert claim_manifest_execution(technical,'a')=={'delivery':'idle'}
        with psycopg.connect(target,row_factory=dict_row) as c:
            selected_payloads=c.execute("SELECT payload FROM campaign_execution_units WHERE campaign_id='a'").fetchall()
            assert set(r['payload']['email_id'] for r in selected_payloads)==set(ids(root,root_c))
            assert c.execute("SELECT count(*) AS n FROM campaign_deliveries WHERE campaign_id='a'").fetchone()['n']==2
            c.execute('SET LOCAL ROLE hooklight_rls_runtime');c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            assert c.execute('SELECT count(*) AS n FROM campaign_execution_units').fetchone()['n']==0
            assert c.execute('SELECT count(*) AS n FROM campaign_execution_activations').fetchone()['n']==0
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            denied(c,'UPDATE campaign_execution_units SET payload=%s::jsonb WHERE id=%s',('{}',unit.execution_id),'23514')
            denied(c,'DELETE FROM campaign_execution_units',(),'42501')
            denied(c,"INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute) SELECT %s,organization_id,campaign_id,participant_id,draft_id,3,scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute FROM campaign_deliveries WHERE id=%s",(uuid4(),unit.delivery_id),'23514')
        # Terminal completion conflict is durable even if two callback outcomes race.
        def callback(outcome):
            try:return complete_manifest_execution(technical,ExecutionCompletionInput(**unit.model_dump(),outcome=outcome))['delivery']
            except OperatorRepositoryError as e:return e.status_code
        with ThreadPoolExecutor(2) as pool:states=list(pool.map(callback,['sent','failed']))
        assert sorted(map(str,states))==['409','sent']
        # Competing FIRST terminal outcomes on a third, independently authorized synthetic unit.
        other_selection='/v1/operator/campaigns/other/execution-selection'
        op=call('POST',other_selection+'/preview',body={'email_ids':ids(outside)},role='campaign_manager')
        chosen_other=call('POST',other_selection+'/select',body=confirm_body(op,outside),role='campaign_manager')['selection']
        other_schedule='/v1/operator/campaigns/other/schedule'
        ob={'selection_id':chosen_other['selection_id'],'selection_version':chosen_other['version'],
            'selection_hash':chosen_other['content_hash'],'expected_version':1,'allowed_start_date':future.isoformat(),
            'allowed_end_date':(future+timedelta(days=5)).isoformat(),'randomization_seed':'terminal-race'}
        op=call('POST',other_schedule+'/preview',body=ob,role='campaign_manager')
        oschedule=call('POST',other_schedule+'/confirm',body=schedule_confirm(ob,op),role='campaign_manager')['schedule']
        oa=call('POST','/v1/operator/campaigns/other/execution/preview')
        oa={k:v for k,v in oa.items() if k in ExecutionActivationInput.model_fields}
        oa.update(confirmation='ACTIVAR',idempotency_key=str(uuid4()))
        call('POST','/v1/operator/campaigns/other/activate',body=oa)
        clock(oschedule['items'][0]['scheduled_at'])
        third=ExecutionDispatchInput(**claim_manifest_execution(technical,'other')['unit'])
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime');c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            c.execute("UPDATE campaign_execution_units SET state='dispatching' WHERE id=%s",(third.execution_id,))
        def terminal_race(outcome):
            try:return complete_manifest_execution(technical,ExecutionCompletionInput(**third.model_dump(),outcome=outcome))['delivery']
            except OperatorRepositoryError as e:return e.status_code
        with ThreadPoolExecutor(2) as pool:outcomes=list(pool.map(terminal_race,['sent','failed']))
        assert len([x for x in outcomes if x==409])==1 and len([x for x in outcomes if x in ('sent','failed')])==1
        with psycopg.connect(target) as c:
            assert c.execute('SELECT jsonb_array_length(transition_log) FROM campaign_execution_units WHERE id=%s',(third.execution_id,)).fetchone()==(3,)
        checks+=['first_complete_vs_fail_concurrent_one_terminal_audited']
        checks+=['C_only_at_C_due','worker_logic_n8n_versioned_contract_fake','timeout_durable_uncertain_no_retry','A_C_two_units_B_zero','completion_vs_failure_one_terminal',
            'FORCE_RLS_cross_org','immutable_payload_direct_DB','delivery_direct_DB_no_bypass']
        with psycopg.connect(target) as c:
            assert snapshot(c,('live_test_runs','live_test_send_guard'))=={k:v for k,v in history.items() if k in ('live_test_runs','live_test_send_guard')}
            assert c.execute("SELECT count(*) FROM campaign_deliveries WHERE campaign_id='closed'").fetchone()==(1,)
        after_report=asdict(load_campaign_final_report('closed',actor));after_report.pop('generated_at')
        assert after_report==report
        assert load_campaign_monitoring(actor,'closed')==monitor
        assert build_campaign_final_report_pdf(load_campaign_final_report('closed',actor)).startswith(b'%PDF')
        assert not local_delivery_worker_enabled()
        checks+=['legacy_monitor_report_PDF_unchanged','guards_untouched','worker_DISABLED_external_transport_ZERO']

        from validate_campaign_metrics_checks import run_b11
        run_b11(locals())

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
