"""Real PG/HTTP acceptance on a disposable DB; provider/transport are simulated."""
import os
import sys
from pathlib import Path
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from unittest.mock import patch
import psycopg
import validate_post_manual_ux as prior
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics

previous=metrics.run_b11


def run(ctx):
    root=Path(sys.argv[sys.argv.index('--root')+1])
    with psycopg.connect(ctx['target']) as c:
        c.execute((root/'sql/schema/043_create_canonical_reads.sql').read_text())
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")]
        before=fixture.snapshot(c,tables)
        source=(root/'sql/schema/045_create_institutional_request_inbox.sql').read_text()
        c.execute(source);c.execute(source)
        assert fixture.snapshot(c,tables)==before
    previous(ctx)
    with psycopg.connect(ctx['target']) as c:
        c.execute("CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS $$SELECT NOW()$$")
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    from app.rate_limit import _REQUESTS
    from app.campaign_generator import generate_revision_content
    from app.campaign_scheduler import LOCAL_TIMEZONE
    client,checks,target=ctx['client'],ctx['checks'],ctx['target']
    from app import institutional_requests as request_module
    from contextlib import contextmanager
    original_command=request_module._command
    @contextmanager
    def diagnostic_command(principal=None):
        try:
            with original_command(principal) as c:yield c
        except Exception as exc:
            if exc.__cause__:print('DISPOSABLE request diagnostic:',repr(exc.__cause__))
            raise
    request_module._command=diagnostic_command
    from app import main as api_module
    original_result=api_module._operator_result
    def diagnostic_result(action):
        def checked():
            try:return action()
            except Exception as exc:
                if exc.__cause__:print('DISPOSABLE API diagnostic:',repr(exc.__cause__))
                raise
        return original_result(checked)
    api_module._operator_result=diagnostic_result
    def call(method,path,body=None,status=200,role='platform_admin',org=None):
        _REQUESTS.clear()
        token=issue_access_token(Membership(str(ctx['users'][role]),role+'@example.com',org,'Fixture' if org else None,role,False))
        r=client.request(method,path,json=body,headers={'Authorization':'Bearer '+token})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json() if r.headers.get('content-type','').startswith('application/json') else r
    today=datetime.now(LOCAL_TIMEZONE).date()
    body={'submission_key':str(uuid4()),'organization_name':'Institución ficticia Faro','organization_sector':'Education',
        'organization_domain':'faro.example.org','organization_country':'Argentina','organization_province':'Mendoza','organization_department':'Capital',
        'contact_name':'Ana Ficticia','contact_role':'Responsable','contact_email':'ana@faro.example.org',
        'recipient_mode':'mixed','participants':[{'first_name':'Eva','last_name':'Ejemplo','email':'eva@faro.example.org','area':'Administración','role':'Analista','age':32}],
        'shared_mailboxes':[{'label':'Mesa ficticia','email':'mesa@faro.example.org','area':'Soporte','usage_scope':'multiple_areas','estimated_users':8}],
        'allowed_start_date':today.isoformat(),'allowed_end_date':(today+timedelta(days=10)).isoformat(),'campaign_goal':'Concientización ficticia de acceso al portal',
        'campaign_difficulty':'alta','authorization_confirmed':True,'detailed_information_opened':True,'information_acknowledged':True,
        'systems':[{'name':'Portal Faro ficticio','sector':'Education','declared_usage':'Portal interno ficticio de tareas','visibility':'custom_internal'}]}
    with psycopg.connect(target) as c:
        protected=fixture.snapshot(c,['organizations','campaigns','participants','live_test_send_guard','organization_entitlements','email_ai_analyses'])
    received=call('POST','/intake/submissions',body);rid=received['submission_id']
    assert call('POST','/intake/submissions',body)['submission_id']==rid
    call('POST','/intake/submissions',{**body,'campaign_goal':'Cambiado'},409)
    call('POST','/intake/submissions',{**body,'contact_email':'real@gmail.com'},422)
    with psycopg.connect(target) as c:assert fixture.snapshot(c,protected)==protected
    for role in ['campaign_manager','approver','analyst','member','partner_admin']:
        call('GET','/v1/operator/requests',status=403,role=role,org=str(ctx['org_a']))
    request=call('GET','/v1/operator/requests/'+rid)
    assert all(request['payload']['participants'][0][key]==value for key,value in body['participants'][0].items())
    assert call('GET','/v1/operator/requests')['total']==1
    resolution={'expected_version':1,'idempotency_key':str(uuid4()),'confirmation':'CREAR ORGANIZACIÓN FICTICIA'}
    call('POST',f'/v1/operator/requests/{rid}/resolve',resolution,409)
    decision={'expected_version':1,'idempotency_key':str(uuid4()),'action':'approved','notes':'Solicitud y sistemas ficticios revisados'}
    reviewed=call('POST',f'/v1/operator/requests/{rid}/review',decision)
    assert call('POST',f'/v1/operator/requests/{rid}/review',decision)==reviewed
    resolution['expected_version']=reviewed['version'];linked=call('POST',f'/v1/operator/requests/{rid}/resolve',resolution);oid=linked['organization_id']
    assert call('POST',f'/v1/operator/requests/{rid}/resolve',resolution)['replayed']
    with psycopg.connect(target) as c:
        assert c.execute('SELECT name,industry,corporate_domain FROM organizations WHERE id=%s',(oid,)).fetchone()==('Institución ficticia Faro','Education','faro.example.org')
        assert c.execute('SELECT count(*) FROM participants WHERE intake_submission_id=%s',(rid,)).fetchone()==(2,)
        assert c.execute('SELECT count(*) FROM company_systems WHERE organization_id=%s AND approval_status=\'approved\'',(oid,)).fetchone()==(1,)
        assert c.execute('SELECT count(*) FROM campaigns WHERE organization_id=%s',(oid,)).fetchone()==(0,)
        assert c.execute('SELECT count(*) FROM organization_memberships WHERE organization_id=%s',(oid,)).fetchone()==(0,)
    # Second approved submission links explicitly to the same organization, never overwriting its profile.
    second=call('POST','/intake/submissions',{**body,'submission_key':str(uuid4()),'organization_name':'Nombre declarado alternativo'})['submission_id']
    with psycopg.connect(target) as c:roster_before_link=fixture.snapshot(c,['participants'])
    d=call('POST',f'/v1/operator/requests/{second}/review',{**decision,'idempotency_key':str(uuid4())})
    call('POST',f'/v1/operator/requests/{second}/resolve',{'expected_version':d['version'],'organization_id':oid,'idempotency_key':str(uuid4()),'confirmation':'VINCULAR ORGANIZACIÓN'})
    with psycopg.connect(target) as c:
        assert c.execute('SELECT name FROM organizations WHERE id=%s',(oid,)).fetchone()==('Institución ficticia Faro',)
        assert fixture.snapshot(c,['participants'])==roster_before_link
        assert c.execute('SELECT count(*) FROM institutional_recipient_authorizations WHERE organization_id=%s',(oid,)).fetchone()==(4,)
    checks+=['fictional_intake_real_PG_HTTP_idempotent_pending_NO_tenant_campaign_send','request_roles_RLS_review_version_then_explicit_new_or_existing_org_NO_profile_overwrite','form_fields_authority_roster_shared_mailbox_system_context_propagated_NO_accounts_created']
    guard=None
    with psycopg.connect(target) as c:guard=fixture.snapshot(c,['live_test_send_guard','live_test_runs','organization_entitlements','email_ai_analyses'])
    cid=call('POST',f'/v1/operator/organizations/{oid}/campaigns',{'name':'Prueba integral ficticia','authorization_id':second,'idempotency_key':str(uuid4())},201,org=oid)['campaign']['id']
    with psycopg.connect(target) as c:assert c.execute('SELECT difficulty,campaign_goal FROM campaigns WHERE id=%s',(cid,)).fetchone()==('alta',body['campaign_goal'])
    eid=call('POST',f'/v1/operator/campaigns/{cid}/emails',{'name':'Acceso al portal ficticio','scenario':'Acceso al portal Faro ficticio','idempotency_key':str(uuid4())},201,org=oid)['email']['email_id'];base=f'/v1/operator/campaigns/{cid}/emails/{eid}'
    set_result=call('PUT',base+'/recipients',{'basis':'all_authorized_snapshot','expected_version':1,'idempotency_key':str(uuid4())},org=oid)
    assert set_result['counts']['assigned_recipients']==2
    generate={'required_provider':'groq','expected_version':call('GET',base+'/recipients',org=oid)['email']['version'],'idempotency_key':str(uuid4())}
    call('POST',base+'/revisions/generate',generate,409,org=oid)  # provider=none is not Groq.
    def fake_groq(request):
        with patch('app.campaign_generator.get_ai_provider',return_value=None):
            return generate_revision_content(request).model_copy(update={'generation_mode':'ai_provider'})
    with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq',HOOKLIGHT_AI_MODEL='synthetic-provider'),patch('app.campaign_revisions.generate_campaign',side_effect=fake_groq):
        generated=call('POST',base+'/revisions/generate',generate,201,org=oid)
        assert call('POST',base+'/revisions/generate',generate,201,org=oid)['replayed']
    revision=generated;version=call('GET',base+'/reviews',org=oid)['email']['version']
    call('POST',base+'/revisions/'+revision['revision_id']+'/review',{'decision':'approved','expected_version':version,'revision_hash':revision['content_hash'],'idempotency_key':str(uuid4())},org=oid)
    selection=call('POST',f'/v1/operator/campaigns/{cid}/execution-selection/preview',{'email_ids':[eid]},org=oid)
    call('POST',f'/v1/operator/campaigns/{cid}/execution-selection/select',{'email_ids':[eid],'selection_id':selection['selection']['selection_id'],'selection_hash':selection['selection_hash'],'preview_hash':selection['preview_hash'],'expected_version':selection['expected_version'],'idempotency_key':str(uuid4())},org=oid)
    first=datetime.combine(today,datetime.min.time(),tzinfo=LOCAL_TIMEZONE).replace(hour=12)
    if first<=datetime.now(LOCAL_TIMEZONE):first=datetime.now(LOCAL_TIMEZONE).replace(second=0,microsecond=0)+timedelta(minutes=3)
    if first.hour>=23:first=first.replace(hour=8)+timedelta(days=1)
    schedule_body={'selection_id':selection['selection']['selection_id'],'selection_version':selection['selection']['version'],'selection_hash':selection['selection_hash'],'expected_version':1,
        'allowed_start_date':first.date().isoformat(),'allowed_end_date':first.date().isoformat(),'randomization_seed':'fictitious-flow','first_delivery_at':first.isoformat()}
    preview=call('POST',f'/v1/operator/campaigns/{cid}/schedule/preview',schedule_body,org=oid)
    assert len(preview['schedule']['items'])==2
    schedule=call('POST',f'/v1/operator/campaigns/{cid}/schedule/confirm',{**schedule_body,'preview_hash':preview['preview_hash'],'idempotency_key':str(uuid4())},org=oid)
    activation=call('POST',f'/v1/operator/campaigns/{cid}/execution/preview',{},org=oid)
    active={k:activation[k] for k in ['schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash']};active.update(confirmation='ACTIVAR',idempotency_key=str(uuid4()))
    call('POST',f'/v1/operator/campaigns/{cid}/activate',active,org=oid)
    command={k:activation[k] for k in ['schedule_id','schedule_version','schedule_hash']};command.update(confirmation='ENVIAR A MAILPIT')
    with patch('app.campaign_execution.mailpit_preflight'):
        assert call('POST',f'/v1/operator/campaigns/{cid}/execution/run-mailpit',command,org=oid)['results']==[]
    from psycopg import sql
    due=datetime.fromisoformat(preview['last_email_at'])+timedelta(seconds=1)
    with psycopg.connect(target) as c:
        c.execute(sql.SQL('CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS timestamptz LANGUAGE sql STABLE AS {}').format(sql.Literal("SELECT TIMESTAMPTZ '"+due.isoformat()+"'")))
    # Clock override is exclusively disposable; never alter a running campaign to make it due.
    with patch('app.campaign_execution.mailpit_preflight'),patch('app.email_transport.capture_email_in_mailpit') as transport:
        sent=call('POST',f'/v1/operator/campaigns/{cid}/execution/run-mailpit',command,org=oid)
        assert len(sent['results'])==2 and transport.call_count==2
        assert call('POST',f'/v1/operator/campaigns/{cid}/execution/run-mailpit',command,org=oid)['results']==[]
        assert transport.call_count==2
    with psycopg.connect(target) as c:assert fixture.snapshot(c,guard)==guard
    checks+=['explicit_B03_B04_B06_B05_Groq_requirement_B07_B08_B09_B10_full_HTTP_flow','execution_not_due_ZERO_transport_then_two_bound_units_repeated_click_ZERO_duplicates','historical_single_send_guard_product_Guard_Live_Test_rows_preserved']


metrics.run_b11=run
if __name__=='__main__':fixture.main()
