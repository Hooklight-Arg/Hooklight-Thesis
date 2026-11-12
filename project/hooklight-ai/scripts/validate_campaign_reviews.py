"""B07 PostgreSQL/API acceptance; disposable DB, no lifespan or external calls."""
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

MIGRATION='038_create_revision_reviews.sql'
TABLES=('campaign_revision_reviews','campaign_review_requests')


def schema(c):
    rows=c.execute('SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==2 and all(row==(True,True) for row in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    for table in TABLES:
        for action in ('UPDATE','DELETE'):
            assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,action)).fetchone()[0]
    assert c.execute("SELECT prosecdef FROM pg_proc WHERE proname='hooklight_review_scope'").fetchone()==(False,)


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
                assert c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]=='schema/037_create_email_recipient_sets.sql'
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
            root='/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+row['email_id']
            for path in ['/health/ready',root+'/reviews',root+'/effective-content',root+'/revisions/'+row['revision_id']+'/preview']:
                with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8010'+path,headers={'Authorization':'Bearer '+token}),timeout=10) as response:
                    assert response.status==200
                    body=json.load(response)
                    if 'effective' in body:
                        assert body['effective']['approval'] is None and body['effective']['execution_enabled'] is False
            assert c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()['sha256']==checksum
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b07_%'").fetchone()['n']==0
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
        print(json.dumps({'running_http_reads':4,'checksum':'ok','tables_preserved':preserved,'periodic_workbook':periodic,'writes':0,'external_calls':0,'worker':False}))
        return

    dbname='hooklight_qa_b07_'+uuid4().hex[:12]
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
        checks+=['DDL_twice_NO_legacy_approval_backfill','FORCE_RLS_NOBYPASSRLS_invoker_append_only','legacy_approved_draft_and_two_orphans_preserved']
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
        root=email(); other=email(name='Documento pendiente'); outside=email('other',p_other)
        def version(path=root): return call('GET',path+'/reviews')['email']['version']
        def generate(path=root,parent=None):
            with patch('app.campaign_generator.get_ai_provider',return_value=None):
                return call('POST',path+'/revisions/generate',201,{'expected_version':version(path),'idempotency_key':str(uuid4()),
                    **({'parent_revision_id':parent['revision_id'],'parent_revision_hash':parent['content_hash']} if parent else {})},role='campaign_manager')
        def request(revision,path=root,decision='approved'):
            return {'expected_version':version(path),'idempotency_key':str(uuid4()),'revision_hash':revision['content_hash'],'decision':decision,'notes':'Revisión humana sintética'}
        def decide(revision,path=root,decision='approved'):
            return call('POST',path+'/revisions/'+revision['revision_id']+'/review',body=request(revision,path,decision))
        r1=generate(); r2=generate(parent=r1); other_r=generate(other); outside_r=generate(outside)
        with psycopg.connect(target) as c:
            recipients_before=snapshot(c,('campaign_email_recipient_sets','campaign_email_recipient_members'))
            reads_before=snapshot(c,('campaign_revision_reviews','campaign_review_requests','security_audit_logs'))
        preview=call('GET',root+'/revisions/'+r2['revision_id']+'/preview')
        assert preview['can_approve'] and preview['effective']['approval'] is None
        call('GET',root+'/effective-content'); call('GET',root+'/reviews')
        with psycopg.connect(target) as c: assert snapshot(c,('campaign_revision_reviews','campaign_review_requests','security_audit_logs'))==reads_before
        payload=request(r2); review_path=root+'/revisions/'+r2['revision_id']+'/review'
        approved=call('POST',review_path,body=payload)
        retry=call('POST',review_path,body=payload)
        assert retry['replayed'] and retry['approval']==approved['approval']
        call('POST',review_path,409,{**payload,'notes':'Otro contenido'})
        call('POST',review_path,409,payload,role='platform_admin')
        call('POST',root+'/revisions/'+r1['revision_id']+'/review',409,payload)
        effective=call('GET',root+'/effective-content')['effective']
        assert effective['revision_id']==r2['revision_id'] and effective['usable'] and not effective['execution_enabled']
        r3=generate(parent=r2)
        assert r3['review']=='unreviewed' and call('GET',root+'/effective-content')['effective']['revision_id']==r2['revision_id']
        assert call('GET',root+'/revisions/'+r3['revision_id']+'/preview')['decision'] is None
        decide(r1); assert call('GET',root+'/effective-content')['effective']['revision_id']==r1['revision_id']
        decide(r3); decide(r2,decision='rejected')
        assert call('GET',root+'/effective-content')['effective']['revision_id']==r3['revision_id']
        decide(r3,decision='correction_requested')
        assert call('GET',root+'/effective-content')['effective']['approval'] is None
        assert call('GET',root+'/revisions/'+r2['revision_id'])['document']==r2['document']
        decide(other_r,other)
        assert call('GET',other+'/effective-content')['effective']['revision_id']==other_r['revision_id']
        with psycopg.connect(target) as c: assert snapshot(c,('campaign_email_recipient_sets','campaign_email_recipient_members'))==recipients_before
        checks+=['reads_NO_approval_or_audit_write','approve_specific_revision_hash_and_durable_replay','latest_NOT_approved_r3_does_not_replace_r2',
            'explicit_switch_to_older_or_newer_revision','reject_other_revision_keeps_effective','correction_withdraws_NO_silent_fallback',
            'previous_bytes_immutable_and_independent_Emails']
        for role in roles:
            internal=role in {'platform_admin','campaign_manager','approver'}
            call('GET',root+'/reviews',200 if internal else 403,role=role)
            if role not in {'platform_admin','approver'}: call('POST',review_path,403,request(r2),role=role)
        for path in [root+'/revisions/'+str(uuid4())+'/review',root+'/revisions/'+other_r['revision_id']+'/review',root+'/revisions/'+outside_r['revision_id']+'/review']:
            call('POST',path,404,request(r2))
        call('POST',review_path,404,request(r2),org=org_b,role='platform_admin')
        call('POST',review_path,409,{**request(r2),'revision_hash':'a'*64})
        with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['approver'],))
        call('POST',review_path,401,{'expected_version':1,'idempotency_key':str(uuid4()),'revision_hash':r2['content_hash'],'decision':'approved'})
        with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['approver'],))
        checks+=['eight_roles_manager_denied_approver_allowed','invalid_revision_cross_Email_campaign_org_hash_denied','revoked_session_denied']
        # Same operation records exactly one decision; different revisions race on Email version.
        shared=request(r1); _REQUESTS.clear()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(lambda _:client.post(root+'/revisions/'+r1['revision_id']+'/review',json=shared,headers=headers()),range(2)))
        assert [r.status_code for r in responses]==[200,200] and sum(r.json()['replayed'] for r in responses)==1
        v=version(); pairs=[(r1,{**request(r1),'expected_version':v}),(r3,{**request(r3),'expected_version':v})]
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses=list(pool.map(lambda pair:client.post(root+'/revisions/'+pair[0]['revision_id']+'/review',json=pair[1],headers=headers()),pairs))
        assert sorted(r.status_code for r in responses)==[200,409]
        winner=next(r.json() for r in responses if r.status_code==200)
        assert call('GET',root+'/effective-content')['effective']['approval']['review_id']==winner['approval']['approval_id']
        v=version(); review_request={**request(r3),'expected_version':v}
        generation={'expected_version':v,'idempotency_key':str(uuid4()),'parent_revision_id':r3['revision_id'],'parent_revision_hash':r3['content_hash']}
        with patch('app.campaign_generator.get_ai_provider',return_value=None),ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(client.post,root+'/revisions/'+r3['revision_id']+'/review',json=review_request,headers=headers())
            f2=pool.submit(client.post,root+'/revisions/generate',json=generation,headers=headers('campaign_manager'))
            results=[f1.result(),f2.result()]
        assert sum(r.status_code==409 for r in results)==1 and sum(r.status_code in (200,201) for r in results)==1
        parent=r3 if results[1].status_code==409 else results[1].json()
        checks+=['concurrent_same_key_one_decision','concurrent_two_revisions_one_winner','generate_review_race_stale_version_rejected']
        # Approval reuses real content validation and consent; no provider calls.
        with psycopg.connect(target) as c: c.execute('UPDATE participants SET consent=false WHERE id=%s',(p_a,))
        call('POST',review_path,409,request(r2))
        blocked=call('GET',root+'/effective-content')['effective']
        assert blocked['approval'] is not None and not blocked['usable'] and not blocked['execution_enabled']
        with psycopg.connect(target) as c: c.execute('UPDATE participants SET consent=true WHERE id=%s',(p_a,))
        with psycopg.connect(target) as c: c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()-INTERVAL '1 second' WHERE id=%s",(auth_a,))
        call('POST',review_path,409,request(r2))
        with psycopg.connect(target) as c: c.execute("UPDATE organization_authorizations SET allowed_end_date=NOW()+INTERVAL '30 days' WHERE id=%s",(auth_a,))
        recipients=call('GET',root+'/recipients')['recipient_set']
        call('PUT',root+'/recipients',body={'expected_version':version(),'idempotency_key':str(uuid4()),'participant_ids':[str(p_shared)]},role='campaign_manager')
        call('POST',review_path,409,request(r2))
        blocked=call('GET',root+'/effective-content')['effective']
        assert blocked['approval'] is not None and not blocked['usable'] and not blocked['execution_enabled']
        current=generate(parent=parent); decide(current)
        assert call('GET',root+'/effective-content')['effective']['usable']
        # Revocation during validation rolls back the complete decision.
        from app.campaign_reviews import _validated_manifest
        def revoke_after_validation(*a):
            result=_validated_manifest(*a)
            with psycopg.connect(target) as c: c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['approver'],))
            return result
        with psycopg.connect(target) as c: decisions_before=snapshot(c,TABLES)
        pending=request(current)
        with patch('app.campaign_reviews._validated_manifest',side_effect=revoke_after_validation):
            call('POST',root+'/revisions/'+current['revision_id']+'/review',401,pending)
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['approver'],)); assert snapshot(c,TABLES)==decisions_before
        checks+=['consent_and_window_revalidated','changed_recipient_version_NO_inherited_approval','shared_mailbox_effective_manifest','revocation_during_command_atomic_rollback']
        # Synthetic invalid manifest inserted below the generator proves review cannot bypass validator.
        from app.domain_contracts import Revision,document_hash
        from app.campaign_revisions import _insert_revision
        from app.campaign_recipients import bind_revision
        bad_values=json.loads(json.dumps(current['document'])); bad_values.update(revision_id=str(uuid4()),number=current['document']['number']+1)
        bad_values['artifacts'][0]['artifact_id']=str(uuid4()); bad_values['artifacts'][0]['content']['subject']='Ingrese su password'
        bad=Revision.model_validate(bad_values)
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime'); c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            with c.cursor(row_factory=dict_row) as cur:
                _insert_revision(cur,bad,info={'artifacts':{str(bad.artifacts[0].artifact_id):{'risk_signals':['Dominio extraño'],'ethical_notes':['No ingresar credenciales']} }},project=False)
                bind_revision(cur,bad,current['recipient_set'])
        bad_row={'revision_id':str(bad.revision_id),'content_hash':document_hash('revision',bad)}
        call('POST',root+'/revisions/'+str(bad.revision_id)+'/review',422,request(bad_row))
        bad_preview=call('GET',root+'/revisions/'+str(bad.revision_id)+'/preview')
        assert not bad_preview['can_approve'] and bad_preview['can_review']
        decide(bad_row,decision='rejected')
        legacy_root=f'/v1/operator/campaigns/closed/emails/{legacy_email}'
        assert call('GET',legacy_root+'/effective-content')['effective']['approval'] is None
        call('POST',legacy_root+'/revisions/'+str(legacy_revision)+'/review',409,{'expected_version':1,'idempotency_key':str(uuid4()),'revision_hash':'a'*64,'decision':'approved'})
        checks+=['unsafe_content_CANNOT_be_approved_but_can_be_rejected','legacy_read_NO_fabricated_B07_authority']
        # DB integrity, RLS, actor binding and immutable approvals.
        with psycopg.connect(target) as c:
            with c.cursor(row_factory=dict_row) as cur: good=cur.execute('SELECT * FROM campaign_revision_reviews WHERE revision_id=%s AND decision=%s ORDER BY number DESC LIMIT 1',(current['revision_id'],'approved')).fetchone()
            c.execute('SET LOCAL ROLE hooklight_rls_runtime'); c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            for table in TABLES: assert c.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()[0]==0
            denied(c,'UPDATE campaign_revision_reviews SET notes=%s',('changed',),'42501')
            denied(c,'DELETE FROM campaign_review_requests',(),'42501')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            c.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(str(users['approver']),))
            candidate=dict(good); candidate.update(id=uuid4(),number=c.execute('SELECT max(number)+1 FROM campaign_revision_reviews WHERE email_id=%s',(good['email_id'],)).fetchone()[0],email_version_before=version())
            candidate['document']={**candidate['document'],'approval_id':str(candidate['id'])}
            insert='''INSERT INTO campaign_revision_reviews(id,organization_id,campaign_id,email_id,revision_id,revision_hash,set_id,set_version,set_hash,number,email_version_before,decision,reviewed_by,reviewed_at,notes,document)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)'''
            columns=('id','organization_id','campaign_id','email_id','revision_id','revision_hash','set_id','set_version','set_hash','number','email_version_before','decision','reviewed_by','reviewed_at','notes')
            def params(row): return tuple(row[k] for k in columns)+(json.dumps(row['document']),)
            for changes in ({'revision_id':uuid4()},{'revision_id':other_r['revision_id']},{'revision_id':outside_r['revision_id']},{'revision_hash':'a'*64},{'set_hash':'a'*64}):
                value={**candidate,**changes}; value['document']={**candidate['document'],'revision_id':str(value['revision_id']),'revision_hash':value['revision_hash']}
                denied(c,insert,params(value),'23503')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            denied(c,insert,params(candidate),'42501')
            c.execute('RESET ROLE'); denied(c,'UPDATE campaign_revision_reviews SET notes=%s WHERE id=%s',('changed',good['id']),'23514')
            assert snapshot(c,('campaign_deliveries','events','live_test_runs','live_test_send_guard'))==history
            assert c.execute('SELECT approval_status FROM ai_campaign_drafts WHERE id=%s',(draft,)).fetchone()==('approved',)
            assert c.execute('SELECT count(*) FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()==(2,)
            schema(c)
        checks+=['DB_cross_org_read_insert_update_delete_denied','DB_full_revision_set_hash_FKs_NO_orphans','DB_review_immutability_original_legacy_approval_intact']
        os.environ['HOOKLIGHT_REVISION_REVIEW_WRITES_ENABLED']='false'; call('POST',review_path,404,request(r2)); call('GET',root+'/reviews'); os.environ['HOOKLIGHT_REVISION_REVIEW_WRITES_ENABLED']='true'
        assert load_campaign_monitoring(actor,'closed')==monitor
        after=asdict(load_campaign_final_report('closed',actor)); after.pop('generated_at'); assert after==report
        assert build_campaign_final_report_pdf(load_campaign_final_report('closed',actor)).startswith(b'%PDF-')
        checks+=['logical_rollback_keeps_history','NO_delivery_event_guard_or_report_PDF_changes']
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
