"""LOCAL PG + HTTP acceptance. All provider/network/transport actions are mocked.

Reuses and preserves existing B03-B14 QA, and adds the real-address registry and
canonical B10 Mailgun path in a disposable database only. Never enters lifespan.
"""
import json
import os
import sys
from contextlib import ExitStack
from datetime import datetime,timedelta
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import psycopg
from psycopg import sql
import validate_fictitious_flow as prior
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics

previous=metrics.run_b11


def run(ctx):
    root=Path(sys.argv[sys.argv.index('--root')+1])
    with psycopg.connect(ctx['target']) as c:
        for number in ['043','044','045','046','047']:
            source=next((root/'sql/schema').glob(number+'_*.sql')).read_text(encoding='utf-8')
            c.execute(source)
    previous(ctx)
    target,client,checks=ctx['target'],ctx['client'],ctx['checks']
    with psycopg.connect(target) as c:
        protected=fixture.snapshot(c,['live_test_send_guard','live_test_runs','organization_entitlements','email_ai_analyses'])
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")]
        before=fixture.snapshot(c,tables)
        for number in ['046','047']:
            source=next((root/'sql/schema').glob(number+'_*.sql')).read_text(encoding='utf-8')
            c.execute(source);c.execute(source)
        assert fixture.snapshot(c,tables)==before
        assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN ('local_test_email_authorizations','local_test_email_authorization_events','local_test_execution_runs','local_test_send_intents') AND relrowsecurity AND relforcerowsecurity").fetchone()==(4,)
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    from app.rate_limit import _REQUESTS
    from app.campaign_scheduler import LOCAL_TIMEZONE
    from app.campaign_generator import generate_revision_content
    from app.local_test_execution import prepare_live_manifest_payload
    from app.campaign_execution import technical_principal,ExecutionDispatchInput
    from app.orchestration_security import issue_orchestration,execution_resource
    from app.operator_repository import OperatorRepositoryError
    def call(method,path,body=None,status=200,role='platform_admin',org=None):
        _REQUESTS.clear()
        token=issue_access_token(Membership(str(ctx['users'][role]),role+'@example.com',org,'Fixture' if org else None,role,False))
        response=client.request(method,path,json=body,headers={'Authorization':'Bearer '+token})
        assert response.status_code==status,(method,path,response.status_code,response.text)
        return response.json() if response.headers.get('content-type','').startswith('application/json') else response
    registry='/v1/operator/local/authorized-tests'
    # .com fixtures are synthetic and will never be handed to a real transport.
    emails=['authorized-one@hooklight-qa-fixture.com','authorized-two@hooklight-qa-fixture.com']
    commands=[]
    with patch('urllib.request.urlopen',side_effect=AssertionError('No real HTTP transport allowed')):
        for email in emails:
            command={'email':email,'active':True,'expected_version':0,'idempotency_key':str(uuid4()),'notes':'Synthetic permission in disposable database'}
            commands.append(command)
            assert call('PUT',registry,command)['version']==1
            assert call('PUT',registry,command)['replayed']
            call('PUT',registry,{**command,'notes':'Altered'},409)
        assert call('GET',registry)['total']==2
        for role in ['approver','campaign_manager','analyst','member','partner_admin','partner_manager','partner_analyst']:
            call('GET',registry,status=403,role=role,org=str(ctx['org_a']))
            call('PUT',registry,commands[0],403,role=role,org=str(ctx['org_a']))
        checks+=['registry_human_admin_only_global_and_tenant_JWT_roles','registry_two_addresses_idempotency_version_conflict_audit_FORCE_RLS']
        today=datetime.now(LOCAL_TIMEZONE).date()
        body={'submission_key':str(uuid4()),'organization_name':'Authorized LOCAL fixture','organization_sector':'Education',
            'organization_domain':'hooklight-qa-fixture.com','organization_country':'Argentina','organization_province':'Mendoza','organization_department':'Capital',
            'contact_name':'Ana Fixture','contact_role':'Responsable','contact_email':emails[0],
            'recipient_mode':'individual','participants':[{'first_name':'Ana','last_name':'Fixture','email':emails[0],'area':'Administración','role':'Analista','age':32},
                {'first_name':'Eva','last_name':'Fixture','email':emails[1],'area':'Administración','role':'Analista','age':30}],
            'shared_mailboxes':[],'allowed_start_date':today.isoformat(),'allowed_end_date':(today+timedelta(days=10)).isoformat(),
            'campaign_goal':'Concientización sobre acceso al portal','campaign_difficulty':'media','authorization_confirmed':True,
            'detailed_information_opened':True,'information_acknowledged':True,
            'systems':[{'name':'Portal de prueba','sector':'Education','declared_usage':'Acceso interno de tareas','visibility':'custom_internal'}]}
        received=call('POST','/intake/submissions',body);rid=received['submission_id']
        call('POST','/intake/submissions',{**body,'submission_key':str(uuid4()),'contact_email':'not-authorized@hooklight-qa-fixture.com'},422)
        call('POST','/intake/submissions',{**body,'submission_key':str(uuid4()),'participants':[{**body['participants'][0],'email':'not-authorized@hooklight-qa-fixture.com'}]},422)
        reviewed=call('POST',f'/v1/operator/requests/{rid}/review',{'expected_version':1,'idempotency_key':str(uuid4()),'action':'approved','notes':'Synthetic request and systems reviewed'})
        linked=call('POST',f'/v1/operator/requests/{rid}/resolve',{'expected_version':reviewed['version'],'idempotency_key':str(uuid4()),'confirmation':'CREAR ORGANIZACIÓN FICTICIA'})
        oid=linked['organization_id']
        checks+=['real_address_form_contact_and_recipients_exact_permission_then_request_review_organization_NO_email']
        public_url='https://authorized-qa.trycloudflare.com'
        with patch.dict(os.environ,HOOKLIGHT_MODE='local_live_test',HOOKLIGHT_EMAIL_TRANSPORT='mailgun',HOOKLIGHT_LIVE_TEST_SEND_ENABLED='true',
                HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='true',HOOKLIGHT_PUBLIC_BASE_URL=public_url,HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID='synthetic-credential',
                MAILGUN_WEBHOOK_SIGNING_KEY='synthetic-test-key-only',MAILGUN_WEBHOOK_SIGNING_KEY_FILE=''):
            first=datetime.combine(today,datetime.min.time(),tzinfo=LOCAL_TIMEZONE).replace(hour=12)
            if first<=datetime.now(LOCAL_TIMEZONE):first=datetime.now(LOCAL_TIMEZONE).replace(second=0,microsecond=0)+timedelta(minutes=5)
            if first.hour>=23:first=first.replace(hour=8)+timedelta(days=1)
            def campaign(number):
                with psycopg.connect(target) as c:
                    c.execute("CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$SELECT NOW()$$")
                cid=call('POST',f'/v1/operator/organizations/{oid}/campaigns',{'name':'Prueba autorizada '+str(number),'authorization_id':rid,'idempotency_key':str(uuid4())},201,org=oid)['campaign']['id']
                eid=call('POST',f'/v1/operator/campaigns/{cid}/emails',{'name':'Acceso al portal','scenario':'Acceso al portal de prueba','idempotency_key':str(uuid4())},201,org=oid)['email']['email_id']
                base=f'/v1/operator/campaigns/{cid}/emails/{eid}'
                recipients=call('PUT',base+'/recipients',{'basis':'all_authorized_snapshot','expected_version':1,'idempotency_key':str(uuid4())},org=oid)
                assert recipients['counts']['assigned_recipients']==2
                def fake_groq(request):
                    with patch('app.campaign_generator.get_ai_provider',return_value=None):
                        return generate_revision_content(request).model_copy(update={'generation_mode':'ai_provider'})
                with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq',HOOKLIGHT_AI_MODEL='synthetic-provider'),patch('app.campaign_revisions.generate_campaign',side_effect=fake_groq):
                    generated=call('POST',base+'/revisions/generate',{'required_provider':'groq','expected_version':recipients['email_version'],
                        'recipient_set_id':recipients['recipient_set']['document']['recipient_set_id'],'recipient_set_version':recipients['recipient_set']['document']['version'],
                        'recipient_set_hash':recipients['recipient_set']['content_hash'],'idempotency_key':str(uuid4())},201,org=oid)
                version=call('GET',base+'/reviews',org=oid)['email']['version']
                call('POST',base+'/revisions/'+generated['revision_id']+'/review',{'decision':'approved','expected_version':version,'revision_hash':generated['content_hash'],'idempotency_key':str(uuid4())},org=oid)
                selected=call('POST',f'/v1/operator/campaigns/{cid}/execution-selection/preview',{'email_ids':[eid]},org=oid)
                call('POST',f'/v1/operator/campaigns/{cid}/execution-selection/select',{'email_ids':[eid],'selection_id':selected['selection']['selection_id'],
                    'selection_hash':selected['selection_hash'],'preview_hash':selected['preview_hash'],'expected_version':selected['expected_version'],'idempotency_key':str(uuid4())},org=oid)
                start=first+timedelta(minutes=number*10)
                schedule={'selection_id':selected['selection']['selection_id'],'selection_version':selected['selection']['version'],'selection_hash':selected['selection_hash'],
                    'expected_version':1,'allowed_start_date':start.date().isoformat(),'allowed_end_date':start.date().isoformat(),'randomization_seed':'authorized-'+str(number),'first_delivery_at':start.isoformat()}
                preview=call('POST',f'/v1/operator/campaigns/{cid}/schedule/preview',schedule,org=oid)
                call('POST',f'/v1/operator/campaigns/{cid}/schedule/confirm',{**schedule,'preview_hash':preview['preview_hash'],'idempotency_key':str(uuid4())},org=oid)
                activation=call('POST',f'/v1/operator/campaigns/{cid}/execution/preview',{},org=oid)
                command={k:activation[k] for k in ['schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash']}
                call('POST',f'/v1/operator/campaigns/{cid}/activate',{**command,'confirmation':'ACTIVAR','idempotency_key':str(uuid4())},org=oid)
                due=datetime.fromisoformat(preview['last_email_at'])+timedelta(seconds=1)
                with psycopg.connect(target) as c:
                    c.execute(sql.SQL('CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS {}').format(sql.Literal("SELECT TIMESTAMPTZ '"+due.isoformat()+"'")))
                return cid,{k:activation[k] for k in ['schedule_id','schedule_version','schedule_hash']}
            deliveries=[]
            def fake_n8n(path,reference,**kwargs):
                assert path=='hooklight-manifest-live'
                ref=ExecutionDispatchInput(**reference)
                header={'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1','X-Hooklight-Orchestration':issue_orchestration(path,execution_resource(ref)),
                    'X-Hooklight-Mailgun-Credential-ID':'synthetic-credential'}
                r=client.post('/internal/n8n/manifest-live/prepare',json=reference,headers=header)
                if r.status_code!=200:print('Synthetic prepare diagnostic:',r.status_code,r.text)
                assert r.status_code==200,r.text
                prepared=r.json();assert prepared['to_email'] in emails
                deliveries.append(prepared)
                # Both fresh and replayed callbacks cannot release this payload again.
                header['X-Hooklight-Orchestration']=issue_orchestration(path,execution_resource(ref))
                assert client.post('/internal/n8n/manifest-live/prepare',json=reference,headers=header).status_code==409
                header['X-Hooklight-Orchestration']=prepared['completion_capability']
                completion={**reference,'outcome':'sent','provider_message_id':'synthetic-'+str(ref.delivery_id)}
                r=client.post('/internal/n8n/manifest-live/complete',json=completion,headers=header)
                if r.status_code!=200:print('Synthetic completion diagnostic:',r.status_code,r.text)
                assert r.status_code==200,r.text
                return r.json()
            with patch('app.live_test.verify_public_tracking_origin'),patch('app.n8n_orchestrator._post_json',side_effect=fake_n8n):
                cid,agenda=campaign(1)
                send={**agenda,'idempotency_key':str(uuid4()),'confirmation':'ENVIAR CORREOS REALES AUTORIZADOS','max_units':1}
                result=call('POST',f'/v1/operator/campaigns/{cid}/execution/run-live',send,org=oid)
                assert len(deliveries)==1 and result['results'][0]['delivery']=='sent'
                assert call('POST',f'/v1/operator/campaigns/{cid}/execution/run-live',send,org=oid)['replayed']
                assert len(deliveries)==1
                assert call('POST',f'/v1/operator/campaigns/{cid}/execution/run-live',{**send,'idempotency_key':str(uuid4())},org=oid)['results'][0]['delivery']=='sent'
                assert len(deliveries)==2
                for item in deliveries:
                    from app.local_tracking import _signature
                    delivery=UUID(item['reference']['delivery_id'])
                    assert client.get(f'/track/local/{delivery}/open.gif?sig='+_signature(delivery,'open')).status_code==200
                    assert client.get(f'/track/local/{delivery}/click?sig='+_signature(delivery,'click')).status_code==200
                monitoring=call('GET',f'/v1/operator/campaigns/{cid}/monitoring',org=oid)
                counts={item['event_type']:item['events'] for item in monitoring['events']}
                assert all(counts.get(kind)==2 for kind in ['sent','open','click']),counts
                from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf
                from app.auth import AuthPrincipal
                actor=AuthPrincipal(str(ctx['users']['platform_admin']),'platform_admin@example.com',oid,'Fixture','platform_admin',False)
                from app.operator_repository import close_campaign_results
                close_campaign_results(actor,cid,'Cierre QA sintético')
                assert build_campaign_final_report_pdf(load_campaign_final_report(cid,actor)).startswith(b'%PDF')
                checks+=['two_authorized_addresses_full_B03_B04_B06_B05_fake_Groq_B07_B08_B09_B10','two_explicit_runs_same_campaign_repeat_key_ZERO_duplicates','one_shot_n8n_exact_payload_repeat_release_409','real_tracking_open_click_landing_metrics_close_PDF_simulated_delivery']
                second,agenda2=campaign(2)
                call('PUT',registry,{**commands[1],'active':False,'expected_version':1,'idempotency_key':str(uuid4()),'notes':'Synthetic revocation'})
                call('POST',f'/v1/operator/campaigns/{second}/execution/run-live',{**agenda2,'idempotency_key':str(uuid4()),'confirmation':'ENVIAR CORREOS REALES AUTORIZADOS'},409,org=oid)
                assert len(deliveries)==2
                call('PUT',registry,{**commands[1],'active':True,'expected_version':2,'idempotency_key':str(uuid4()),'notes':'Synthetic reactivation'})
                with patch('app.n8n_orchestrator._post_json',side_effect=TimeoutError('Synthetic lost response')):
                    uncertain=call('POST',f'/v1/operator/campaigns/{second}/execution/run-live',{**agenda2,'idempotency_key':str(uuid4()),'confirmation':'ENVIAR CORREOS REALES AUTORIZADOS'},org=oid)
                    assert uncertain['results'][0]['delivery']=='uncertain'
                    call('POST',f'/v1/operator/campaigns/{second}/execution/run-live',{**agenda2,'idempotency_key':str(uuid4()),'confirmation':'ENVIAR CORREOS REALES AUTORIZADOS'},409,org=oid)
                checks+=['multiple_campaigns_same_addresses_NO_singleton_limit','revocation_after_activation_blocks_all_new_dispatch_ZERO_provider','lost_response_uncertain_new_key_blocked_NO_retry']
    with psycopg.connect(target) as c:assert fixture.snapshot(c,protected)==protected


from uuid import UUID
metrics.run_b11=run
if __name__=='__main__':
    # Retain a reviewable machine-readable result, in addition to console output.
    import builtins
    original_print=builtins.print
    def evidence_print(value='',*args,**kwargs):
        if isinstance(value,str) and value.startswith('{"checks":'):
            root=Path(sys.argv[sys.argv.index('--root')+1])
            (root/'qa-evidence.json').write_text(json.dumps(json.loads(value),indent=2),encoding='utf-8')
        original_print(value,*args,**kwargs)
    with patch('builtins.print',side_effect=evidence_print):fixture.main()
