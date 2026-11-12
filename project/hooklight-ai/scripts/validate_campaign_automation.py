"""Disposable PostgreSQL + HTTP acceptance. No source data, worker or external transport writes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo


def snapshot(source):
    with psycopg.connect(source) as conn:
        tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('simulation_workbook_sync') ORDER BY tablename")]
        return {table:conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(row_to_json(t)::text,E'\\n' ORDER BY row_to_json(t)::text),'')) FROM {} t").format(sql.Identifier(table))).fetchone() for table in tables}


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--schema',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
    assert config['dbname']=='hooklight_app'
    before=snapshot(source)
    database='hooklight_qa_auto_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':database})
    checks=[];created=False
    try:
        with psycopg.connect(admin,autocommit=True) as conn:
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as conn:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema)
            conn.execute('SET search_path=public')
            migration=(args.root/'062_create_campaign_automation.sql').read_text(encoding='utf-8')
            conn.execute(migration);conn.execute(migration)
            assert conn.execute('SELECT count(*) FROM campaign_automatic_preparations').fetchone()[0]==0
            assert conn.execute('SELECT count(*) FROM campaign_authority_notifications').fetchone()[0]==0
            internal,user=uuid4(),uuid4()
            conn.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Administración QA aislada','Educación')",(internal,))
            conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','operator@example.org','Operador sintético')",(user,))
            conn.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(uuid4(),user,internal))
        checks+=['migration_repeatable_no_backfill']
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_MODE='local_safe',HOOKLIGHT_EMAIL_TRANSPORT='mailpit',
            HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED='true',HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='false',
            HOOKLIGHT_AUTH_SIGNING_SECRET='synthetic-auto-review-secret-minimum-32-bytes',HOOKLIGHT_AI_PROVIDER='none')
        sys.path.insert(0,str(args.root))
        from fastapi.testclient import TestClient
        from app.main import app
        from app.auth import AuthPrincipal,issue_access_token
        from app.auth_repository import Membership
        from app.models import IntakeSubmissionRequest,OperatorIntakeReviewRequest
        from app.institutional_requests import receive_request,review_request,RequestDecisionInput
        from app.campaign_automation import ensure_draft,prepare
        from app.campaign_revisions import append_email_revision,RevisionGenerateInput
        from app.campaign_batch_reviews import preview_batch,approve_batch,BatchReviewInput
        from app.campaign_reviews import review_revision,RevisionReviewInput
        from app.operator_repository import _organization_cursor,review_intake,OperatorRepositoryError
        from app.campaign_emails import create_campaign_email,EmailCreateInput
        actor=AuthPrincipal(str(user),'operator@example.org',str(internal),'Administración QA aislada','platform_admin',False)
        client=TestClient(app) # no lifespan: no workers or scheduler ticks
        def headers(org=internal,role='platform_admin'):
            return {'Authorization':'Bearer '+issue_access_token(Membership(str(user),actor.email,str(org),'QA',role,False))}
        def call(method,path,body=None,*,org=internal,status=200):
            response=client.request(method,path,json=body,headers=headers(org));assert response.status_code==status,(path,response.status_code,response.text)
            return response.json()
        start=(datetime.now(timezone.utc)+timedelta(days=3)).date();end=start+timedelta(days=10)
        body=dict(organization_name='Empresa Faro Sintética',organization_sector='tecnologia',organization_domain='example.org',
            organization_country='Argentina',organization_province='Mendoza',organization_department='Capital',
            email_setup_type='corporate_domain',recipient_mode='mixed',contact_name='Responsable Sintético',contact_role='Dirección',
            contact_email='responsable@example.org',participant_source='manual',allowed_start_date=str(start),allowed_end_date=str(end),
            participants=[dict(first_name='Ana',last_name='Ejemplo',email='ana@example.org',area='Administración',role='Analista',age='26-35'),
                dict(first_name='Bruno',last_name='Ejemplo',email='bruno@example.org',area='Operaciones',role='Coordinador',age='36-45')],
            shared_mailboxes=[dict(label='Equipo de Compras',email='compras@example.org',area='Compras',usage_scope='single_area',estimated_users=4)],
            campaign_goal='Fortalecer la detección de comunicaciones sospechosas.',campaign_difficulty='alta',authorization_confirmed=True,
            detailed_information_opened=True,information_acknowledged=True,accepts_no_real_credentials=True,accepts_educational_use=True,
            accepts_aggregate_reporting=True,accepts_data_minimization=True,
            systems=[dict(name='Portal Faro',sector='tecnologia',declared_usage='Gestión de los procesos internos autorizados',visibility='custom_internal')])
        request=receive_request(IntakeSubmissionRequest(**body),str(uuid4()));rid=request['id']
        decision=call('POST',f'/v1/operator/requests/{rid}/review',dict(action='approved',expected_version=1,idempotency_key=str(uuid4()),notes='QA aislada'))
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM campaigns').fetchone()[0]==0
        checks+=['request_approval_requires_explicit_organization_admission']
        generation_calls=[]
        def local_n8n(cid,authorization,*,email_id=None,revision_request=None):
            assert authorization.startswith('Bearer ')
            generation_calls.append((cid,email_id))
            scoped=replace(actor,organization_id=oid,organization_name=body['organization_name'])
            if len(generation_calls)==4:
                from app.campaign_generator import generate_revision_content
                def exception_content(request):
                    return generate_revision_content(request).model_copy(update={'generation_mode':'validated_fallback',
                        'validation_warnings':['Excepción sintética de validación: revisión individual obligatoria.']})
                with patch('app.campaign_revisions.generate_campaign',side_effect=exception_content):
                    return append_email_revision(scoped,cid,email_id,RevisionGenerateInput(**revision_request))
            return append_email_revision(scoped,cid,email_id,RevisionGenerateInput(**revision_request))
        # First attempt simulates an unavailable n8n. Approval and draft remain durable.
        with patch('app.n8n_orchestrator.orchestrate_generation',side_effect=RuntimeError('synthetic n8n unavailable')):
            resolution=dict(expected_version=decision['version'],idempotency_key=str(uuid4()),confirmation='CREAR ORGANIZACIÓN')
            admitted=call('POST',f'/v1/operator/requests/{rid}/resolve',resolution)
        oid=admitted['organization_id'];cid=admitted['automatic_campaign_id']
        scoped=replace(actor,organization_id=oid,organization_name=body['organization_name'])
        assert admitted['preparation']['state']=='blocked'
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT name,difficulty,status,is_active FROM campaigns WHERE id=%s',(cid,)).fetchone()==('Simulación '+body['organization_name'],'alta','draft',False)
            assert conn.execute('SELECT count(*) FROM campaign_automatic_preparations').fetchone()[0]==1
        checks+=['approved_admission_creates_draft_with_authorization_and_form_defaults','n8n_failure_preserves_draft_and_retry']
        with patch('app.n8n_orchestrator.orchestrate_generation',side_effect=local_n8n),patch('app.brand_reference.get_reference',return_value=None),patch('app.campaign_generator.get_ai_provider',return_value=None):
            result=prepare(scoped,cid)
            assert call('POST',f'/v1/operator/campaigns/{cid}/prepare-automatic',{},org=oid)['state']=='ready'
            assert result['state']=='ready'
            assert call('POST',f'/v1/operator/requests/{rid}/resolve',resolution)['preparation']['state']=='ready'
            assert len(generation_calls)==4
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM campaigns').fetchone()[0]==1
            assert conn.execute('SELECT count(*) FROM campaign_email_revisions WHERE campaign_id=%s',(cid,)).fetchone()[0]==4
            assert conn.execute('SELECT count(*) FROM campaign_email_artifacts WHERE campaign_id=%s',(cid,)).fetchone()[0]==12
            assert conn.execute('SELECT count(*) FROM campaign_revision_reviews').fetchone()[0]==0
            assert conn.execute('SELECT count(*) FROM campaign_deliveries').fetchone()[0]==0
            assert conn.execute('SELECT count(*) FROM campaign_execution_units').fetchone()[0]==0
            assert conn.execute('SELECT count(*) FROM campaign_execution_selections').fetchone()[0]==0
            # Four different contents per participant, and recipient-specific greetings.
            groups=conn.execute("SELECT document->'recipient'->>'participant_id',count(DISTINCT document->'content'->>'html_body') FROM campaign_email_artifacts GROUP BY 1").fetchall()
            assert len(groups)==3 and all(n==4 for _,n in groups)
            html='\n'.join(r[0] for r in conn.execute("SELECT document->'content'->>'html_body' FROM campaign_email_artifacts"))
            assert all(name in html for name in ['Ana','Bruno','Equipo de Compras'])
        assert result['schedule_preview']['scheduled_email_count']==12
        checks+=['idempotent_resume_four_personalized_varied_emails_for_individuals_and_shared_mailbox','schedule_preview_only_no_approval_selection_delivery_or_send']
        # Atomic ensure under concurrent attempts always returns the same campaign.
        def again(_):
            with _organization_cursor(scoped) as cursor:return ensure_draft(cursor,scoped,rid)
        with ThreadPoolExecutor(max_workers=3) as pool:assert set(pool.map(again,range(3)))=={cid}
        checks+=['concurrent_approval_retries_one_campaign']
        preview=preview_batch(scoped,cid)
        assert call('GET',f'/v1/operator/campaigns/{cid}/batch-review/preview',org=oid)['preview_hash']==preview['preview_hash']
        assert len(preview['eligible'])==3 and len(preview['samples'])==3 and len(preview['exceptions'])==1
        args.output.joinpath('ui-fixture.json').write_text(json.dumps({'campaign_id':cid,'organization_id':oid,
            'settings':call('GET',f'/v1/operator/campaigns/{cid}/settings',org=oid),'preview':preview},ensure_ascii=False,indent=2),encoding='utf-8')
        # A real manual single-review command proves the individual path stays available.
        first=preview['eligible'][0]
        call('POST',f"/v1/operator/campaigns/{cid}/emails/{first['email_id']}/revisions/{first['revision_id']}/review",
            dict(idempotency_key=str(uuid4()),expected_version=first['expected_version'],revision_hash=first['revision_hash'],decision='approved'),org=oid)
        stale=dict(idempotency_key=str(uuid4()),preview_hash=preview['preview_hash'],confirmation='APROBAR VALIDADOS')
        call('POST',f'/v1/operator/campaigns/{cid}/batch-review',stale,org=oid,status=409)
        preview=call('GET',f'/v1/operator/campaigns/{cid}/batch-review/preview',org=oid)
        batch=dict(idempotency_key=str(uuid4()),preview_hash=preview['preview_hash'],confirmation='APROBAR VALIDADOS')
        # A failure on the second item must roll back the first approval in the same batch.
        from app.campaign_batch_reviews import review_revision as real_review
        reviewed=[]
        def fail_second(*args,**kwargs):
            reviewed.append(args[2])
            if len(reviewed)==2:raise OperatorRepositoryError('Fallo sintético del segundo correo',status_code=409)
            return real_review(*args,**kwargs)
        with patch('app.campaign_batch_reviews.review_revision',side_effect=fail_second):
            try:approve_batch(scoped,cid,BatchReviewInput(**batch))
            except OperatorRepositoryError:pass
            else:raise AssertionError('Batch did not fail')
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM campaign_revision_reviews').fetchone()[0]==1
        result=call('POST',f'/v1/operator/campaigns/{cid}/batch-review',batch,org=oid)
        assert result['approved']==2 and result['needs_review']==1 and call('POST',f'/v1/operator/campaigns/{cid}/batch-review',batch,org=oid)['replayed']
        checks+=['individual_human_approval_available','stale_batch_rejected','atomic_batch_failure_rolls_back_every_item',
            'atomic_batch_approves_only_current_validated_and_replay_no_duplicates','exception_always_excluded_from_batch']
        exception=preview_batch(scoped,cid)['exceptions'][0]
        call('POST',f"/v1/operator/campaigns/{cid}/emails/{exception['email_id']}/revisions/{exception['revision_id']}/review",
            dict(idempotency_key=str(uuid4()),expected_version=exception['expected_version'],revision_hash=exception['revision_hash'],decision='approved'),org=oid)
        # Adding one unapproved email must block activation even if all selected emails are approved.
        extra=create_campaign_email(scoped,cid,EmailCreateInput(name='Correo adicional pendiente',scenario='Comunicación adicional del equipo',idempotency_key=uuid4()))
        with psycopg.connect(target) as conn:
            try:
                with conn.transaction():conn.execute("UPDATE campaigns SET status='running',is_active=true,activation_status='authorized' WHERE id=%s",(cid,))
            except psycopg.errors.CheckViolation as exc:
                assert 'Todos los correos' in str(exc)
            else:raise AssertionError('Unapproved email allowed activation')
        checks+=['database_activation_gate_blocks_any_unapproved_email_even_outside_selection']
        data=call('GET',f'/v1/operator/campaigns/{cid}/settings',org=oid)
        fields={k:data[k] for k in ('name','difficulty','start_date','end_date','campaign_goal')}
        updated={**fields,'name':'Nombre editado por admin','difficulty':'baja','expected_updated_at':data['updated_at']}
        call('PATCH',f'/v1/operator/campaigns/{cid}/settings',updated,org=oid)
        call('PATCH',f'/v1/operator/campaigns/{cid}/settings',updated,org=oid,status=409)
        assert not preview_batch(scoped,cid)['eligible']
        call('PATCH',f'/v1/operator/campaigns/{cid}/settings',{**updated,'expected_updated_at':call('GET',f'/v1/operator/campaigns/{cid}/settings',org=oid)['updated_at'],
            'end_date':(datetime.fromisoformat(data['allowed_end_date'])+timedelta(days=1)).isoformat()},org=oid,status=409)
        checks+=['admin_edits_name_difficulty_period_and_goal','stale_settings_and_out_of_authorization_period_rejected','context_change_requires_new_reviewed_versions']
        # Lifecycle test uses separate synthetic campaigns with legitimate enrollments.
        now=datetime.now(timezone.utc)
        with psycopg.connect(target) as conn:
            for label in ['lifecycle-a','lifecycle-b']:
                conn.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,activation_status,start_date,end_date,execution_mode) VALUES(%s,%s,%s,%s,'scheduled',false,'authorized',%s,%s,'local_safe')",(label,label,oid,rid,data['allowed_start_date'],data['allowed_end_date']))
                conn.execute("UPDATE campaigns SET status='running' WHERE id=%s",(label,))
                conn.execute("UPDATE campaigns SET status='running' WHERE id=%s",(label,))
                conn.execute("UPDATE campaigns SET status='completed',tracking_status='closed',results_closed_at=NOW() WHERE id=%s",(label,))
            assert conn.execute("SELECT count(*) FROM operator_notifications WHERE campaign_id IN ('lifecycle-a','lifecycle-b')").fetchone()[0]==4
            assert conn.execute("SELECT count(*) FROM security_audit_logs WHERE action IN ('campaign_started','campaign_completed')").fetchone()[0]==4
            assert conn.execute("SELECT count(*) FROM campaign_authority_notifications WHERE kind IN ('started','completed')").fetchone()[0]==4
        news=call('GET','/v1/operator/notifications',org=oid)
        assert len([n for n in news['items'] if n['kind'] in {'campaign_started','campaign_completed'}])==4
        assert all(n['href'].startswith('#/campaigns/') for n in news['items'] if n['kind'].startswith('campaign_'))
        checks+=['running_completed_create_unique_company_news_mail_jobs_and_activity','lifecycle_does_not_duplicate_same_state']
        activity=call('GET','/v1/operator/resources/activity?scope=global&include_tests=true&limit=100',org=oid)
        assert len([item for item in activity['items'] if item['action'] in {'campaign_started','campaign_completed'}])==4
        checks+=['lifecycle_events_visible_through_canonical_activity_api']
        captured=[]
        @contextmanager
        def capture_transport():
            class SMTP:
                def send_message(self,message):captured.append(message);return {}
            yield SMTP()
        from app.authority_notifications import process_one
        # Suppress calendar reminders to isolate real lifecycle events, without touching source jobs.
        with psycopg.connect(target) as conn:
            conn.execute("UPDATE campaigns SET start_date=NOW()-INTERVAL '2 hours',end_date=NOW()+INTERVAL '1 hour' WHERE id IN ('lifecycle-a','lifecycle-b')")
            conn.execute("UPDATE organization_authorizations SET allowed_start_date=NOW()-INTERVAL '1 day' WHERE id=%s",(rid,))
        with patch.dict(os.environ,HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='true'),patch('app.authority_notifications.open_local_administrative_transport',capture_transport):
            for _ in range(4):assert process_one()=='sent'
            assert process_one()=='idle'
        assert len(captured)==4 and all(str(message['To']).endswith('responsable@example.org') for message in captured)
        assert sum('Comenzó' in str(m['Subject']) for m in captured)==2
        assert sum('Finalizó' in str(m['Subject']) for m in captured)==2
        checks+=['lifecycle_mime_uses_existing_queue_claim_completion_no_real_transport','no_duplicate_email_after_processing']
        # Tenant isolation through the real role, plus forbidden human roles at API boundary.
        other=replace(actor,organization_id=str(internal))
        with _organization_cursor(other) as cur:
            cur.execute('SELECT count(*) AS n FROM campaign_automatic_preparations');assert cur.fetchone()['n']==0
        call('GET',f'/v1/operator/campaigns/{cid}/settings',org=internal,status=404)
        checks+=['tenant_rls_no_cross_company_preparation_or_settings']
        from app.authorization_renewals import issue_link,load_link,submit_renewal,RenewalInput,SECTIONS
        link=issue_link(actor,oid);renewal_header='Renewal '+link['url'].split('#renewal=')[1]
        baseline=load_link(renewal_header)['baseline']
        renewed=RenewalInput(**{**baseline,'submission_key':str(uuid4()),'allowed_start_date':str(start+timedelta(days=20)),
            'allowed_end_date':str(end+timedelta(days=25)),'campaign_difficulty':'baja',
            'confirmations':{k:'update' for k in [*SECTIONS,'recipient_count']},
            'instrument_reviewed':True,'final_signature_confirmation':True})
        renewal_id=submit_renewal(renewal_header,renewed)['submission_id']
        renewal_decision=dict(action='approved',expected_version=1,idempotency_key=str(uuid4()))
        with patch('app.n8n_orchestrator.orchestrate_generation',side_effect=RuntimeError('synthetic pending generation')):
            approved_renewal=review_request(actor,renewal_id,RequestDecisionInput(**renewal_decision))
            replay_renewal=call('POST',f'/v1/operator/requests/{renewal_id}/review',renewal_decision)
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT difficulty,status,is_active FROM campaigns WHERE id=%s',
                (approved_renewal['automatic_campaign_id'],)).fetchone()==('baja','draft',False)
            assert approved_renewal['automatic_campaign_id']==replay_renewal['automatic_campaign_id']
        checks+=['renewal_approval_creates_one_draft_with_new_difficulty_without_organization_readmission']
        # Another approved authorization in the same admitted company gets a unique name.
        for index in range(2):
            second=receive_request(IntakeSubmissionRequest(**body),str(uuid4()))['id']
            decision=call('POST',f'/v1/operator/requests/{second}/review',dict(action='approved',expected_version=1,idempotency_key=str(uuid4())))
            with patch('app.n8n_orchestrator.orchestrate_generation',side_effect=RuntimeError('synthetic pending generation')):
                linked=call('POST',f'/v1/operator/requests/{second}/resolve',dict(expected_version=decision['version'],
                    idempotency_key=str(uuid4()),confirmation='VINCULAR ORGANIZACIÓN',organization_id=oid))
            with psycopg.connect(target) as conn:
                name=conn.execute('SELECT name FROM campaigns WHERE id=%s',(linked['automatic_campaign_id'],)).fetchone()[0]
                assert name.startswith('Simulación '+body['organization_name']+' ')
                assert datetime.now().strftime('%m/%Y') in name
                assert name.endswith(f'({index+2})')
            detail=call('GET',f'/v1/operator/requests/{second}')
            assert detail['automatic_campaign_id']==linked['automatic_campaign_id']
        checks+=['repeat_company_names_use_month_year_and_collision_suffix','linked_requests_open_automatic_campaign_instead_of_manual_B03']
        legacy_auth=uuid4()
        with psycopg.connect(target) as conn:
            conn.execute('''INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                authority_role,authority_email,authorization_confirmed,authorized_scope,allowed_start_date,allowed_end_date,
                accepts_no_real_credentials,accepts_educational_use,accepts_aggregate_reporting,accepts_data_minimization)
                SELECT %s,organization_id,authority_first_name,authority_last_name,authority_role,authority_email,true,
                authorized_scope,allowed_start_date,allowed_end_date,true,true,true,true FROM organization_authorizations WHERE id=%s''',(legacy_auth,rid))
            conn.execute('''INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,operator_review_status)
                VALUES(%s,%s,'Responsable Sintético','Dirección','responsable@example.org','{}','pending')''',(legacy_auth,oid))
            conn.execute('''INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,execution_mode,start_date,end_date)
                SELECT 'existing-empty','Borrador previo que se conserva',organization_id,id,'draft',false,'local_safe',allowed_start_date,allowed_end_date
                FROM organization_authorizations WHERE id=%s''',(legacy_auth,))
            count=conn.execute('SELECT count(*) FROM campaigns').fetchone()[0]
        for _ in range(2):
            reused=review_intake(scoped,str(legacy_auth),OperatorIntakeReviewRequest(action='approved'))
            assert reused['automatic_campaign_id']=='existing-empty'
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM campaigns').fetchone()[0]==count
        checks+=['existing_empty_intake_campaign_reused_without_duplicate_or_rename']
        report={'checks':checks,'passed':len(checks),'database':database,'source_database_modified':False,
            'provider':'real_local_offline_generator','n8n_generation':'simulated boundary with real revision persistence',
            'mail_transport':'captured MIME; no SMTP or Mailgun traffic','workers_started':False,'regular_runtime_installed':False}
        args.output.joinpath('integration-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        args.output.joinpath('schedule-example.json').write_text(json.dumps(call('GET',f'/v1/operator/campaigns/{cid}/settings',org=oid),ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert database.startswith('hooklight_qa_auto_')
            with psycopg.connect(admin,autocommit=True) as conn:
                conn.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(database,))
                conn.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))
        assert snapshot(source)==before,'Source LOCAL evidence changed during validation'
        args.output.joinpath('preservation-results.json').write_text(json.dumps({'source_evidence_unchanged':True,
            'disposable_database_removed':created,'source_tables_verified':len(before)},indent=2),encoding='utf-8')
        print(json.dumps({'disposable_database_removed':created,'source_evidence_unchanged':True}))


if __name__=='__main__':main()
