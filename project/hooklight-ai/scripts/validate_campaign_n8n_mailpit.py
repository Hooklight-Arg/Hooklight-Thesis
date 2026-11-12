"""Real HTTP/n8n/SMTP proof in a separate internal Docker network, no mocks."""
import argparse
from datetime import datetime,timedelta,timezone,time as daytime
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import urllib.request
import urllib.error
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from psycopg.conninfo import conninfo_to_dict

ROOT=Path('/candidate');OUT=Path('/evidence');TZ=ZoneInfo('America/Argentina/Buenos_Aires')


def http(url,body=None,headers=None,expected=200,method=None):
    request=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json',**(headers or {})},method=method or ('POST' if body is not None else 'GET'))
    try:
        with urllib.request.urlopen(request,timeout=90) as response:
            raw=response.read();status=response.status
    except urllib.error.HTTPError as exc:
        raw=exc.read();status=exc.code
    assert status==expected,(url,status,raw[:1500].decode(errors='replace'))
    return json.loads(raw) if raw else {}


def guard():
    config=conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])
    assert config['host']=='db' and config['dbname']=='hooklight_qa_n8n' and config['user']=='qa'
    assert os.environ['HOOKLIGHT_MODE']=='local_safe' and os.environ['HOOKLIGHT_EMAIL_TRANSPORT']=='mailpit'
    assert os.environ['HOOKLIGHT_AI_PROVIDER']=='none'
    assert not os.getenv('HOOKLIGHT_PUBLIC_BASE_URL') and not os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID')


def initialize():
    guard();OUT.mkdir(exist_ok=True)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],autocommit=True) as conn:
        if conn.execute("SELECT to_regclass('public.organizations')").fetchone()[0] is None:
            conn.execute('CREATE ROLE hooklight_rls_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS')
            schema='\n'.join(line for line in (ROOT/'base-schema.sql').read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema)
        conn.execute('SET search_path=public')
        assert conn.execute('SELECT count(*) FROM app_users').fetchone()[0]==0,'Use an empty QA database'
        conn.execute((ROOT/'schema/062_create_campaign_automation.sql').read_text(encoding='utf-8'))
        conn.execute((ROOT/'schema/063_align_execution_workplace_snapshots.sql').read_text(encoding='utf-8'))
        internal,user=uuid4(),uuid4()
        conn.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Administración QA n8n aislada','Educación')",(internal,))
        conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','operator@example.org','Operador QA n8n')",(user,))
        conn.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(uuid4(),user,internal))
    OUT.joinpath('operator.json').write_text(json.dumps({'internal':str(internal),'user':str(user)}))
    setup_n8n()


def setup_n8n():
    guard()
    for _ in range(45):
        try:
            settings=http('http://n8n:5678/rest/settings')
            if 'data' in settings:break
        except (OSError,AssertionError,json.JSONDecodeError):time.sleep(1)
    else:raise RuntimeError('Isolated n8n did not start')
    if settings['data']['userManagement'].get('showSetupOnFirstLoad'):
        http('http://n8n:5678/rest/owner/setup',dict(email='qa@example.org',firstName='QA',lastName='Local',password='SyntheticQAOnly123!'))
    print(json.dumps({'initialized':True,'isolated_database':'hooklight_qa_n8n','n8n_owner':'synthetic_only'}),flush=True)


def apply_execution_fix():
    guard()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
        migration=(ROOT/'schema/063_align_execution_workplace_snapshots.sql').read_text(encoding='utf-8')
        conn.execute(migration);conn.execute(migration)
    print(json.dumps({'migration_063':'applied_twice_only_in_disposable_qa'}))


def verify_workplaces():
    guard()
    from copy import deepcopy
    state=json.loads(OUT.joinpath('run-state.json').read_text());cid=state['campaign_id'];oid=state['organization_id']
    from validate_campaign_automation import snapshot
    dsn=os.environ['HOOKLIGHT_DATABASE_URL'];before=snapshot(dsn)
    with psycopg.connect(dsn) as conn:
        migration=(ROOT/'schema/063_align_execution_workplace_snapshots.sql').read_text(encoding='utf-8')
        conn.execute(migration);conn.execute(migration)
        pid,document=conn.execute('SELECT participant_id,document FROM campaign_email_recipient_members WHERE campaign_id=%s LIMIT 1',(cid,)).fetchone()
        def matches(document,org=oid,participant=pid):
            return conn.execute('SELECT hooklight_recipient_snapshot_matches(%s,%s,%s::jsonb)',(org,participant,json.dumps(document))).fetchone()[0]
        assert matches(document)
        changed=deepcopy(document);changed['site']['name']='Sede alterada';assert not matches(changed)
        changed=deepcopy(document);changed['address']='not-authorized@example.org';assert not matches(changed)
        changed=deepcopy(document);changed['unexpected']='not permitted';assert not matches(changed)
        assert not matches(document,participant=uuid4())
        legacy={k:v for k,v in document.items() if k!='site'};assert matches(legacy)
        for signature in ['hooklight_execution_selection_scope()','hooklight_manifest_schedule_scope()',
                'hooklight_validate_manifest_execution(text,uuid,integer,boolean)']:
            definition=conn.execute('SELECT pg_get_functiondef(%s::regprocedure)',(signature,)).fetchone()[0]
            assert 'hooklight_recipient_snapshot_matches' in definition and 'p.consent' in definition
        conn.execute('SET LOCAL ROLE hooklight_rls_runtime')
        conn.execute("SELECT set_config('hooklight.organization_id',%s,true)",(oid,))
        assert matches(document)
        assert not matches(document,org=uuid4())
    assert snapshot(dsn)==before
    report={'checks_passed':9,'migration_repeatable_preserves_qa_rows':True,'correct_snapshot_accepted':True,
        'changed_site_rejected':True,'changed_address_rejected':True,'unknown_field_rejected':True,
        'missing_recipient_rejected':True,'legacy_snapshot_supported':True,'tenant_rls_preserved':True,
        'selection_schedule_execution_validate_site_and_consent':True}
    OUT.joinpath('workplace-validation.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report))


def run():
    guard();sys.path.insert(0,str(ROOT))
    from app.auth import AuthPrincipal,issue_access_token
    from app.auth_repository import Membership
    from app.models import IntakeSubmissionRequest
    from app.institutional_requests import receive_request
    from app.authority_notifications import process_one
    from app.campaign_execution import claim_manifest_execution
    from app.n8n_orchestrator import orchestrate_manifest_unit,_post_json
    from app.orchestration_security import issue_orchestration
    from app.campaign_scheduler import LOCAL_TIMEZONE
    operator=json.loads(OUT.joinpath('operator.json').read_text());internal=operator['internal'];user=operator['user']
    dsn=os.environ['HOOKLIGHT_DATABASE_URL'];checks=[];run_id=uuid4().hex[:8]
    def api(method,path,body=None,org=internal,expected=200):
        bearer=issue_access_token(Membership(user,'operator@example.org',str(org),'Empresa QA n8n','platform_admin',False))
        return http('http://127.0.0.1:8010'+path,body,{'Authorization':'Bearer '+bearer},expected,method)
    start=(datetime.now(TZ)+timedelta(days=2)).date();end=start+timedelta(days=7)
    body=dict(organization_name='Empresa QA n8n '+run_id,organization_sector='tecnologia',organization_domain='example.org',
        organization_country='Argentina',organization_province='Mendoza',organization_department='Capital',
        email_setup_type='corporate_domain',recipient_mode='individual',contact_name='Responsable Sintético',contact_role='Dirección',
        contact_email='responsable.'+run_id+'@example.org',participant_source='manual',allowed_start_date=str(start),allowed_end_date=str(end),
        participants=[dict(first_name='Ana',last_name='Ejemplo',email='ana.'+run_id+'@example.org',area='Administración',role='Analista',age='26-35')],
        shared_mailboxes=[],campaign_goal='Verificar el circuito LOCAL completo con n8n activo y Mailpit.',campaign_difficulty='media',
        authorization_confirmed=True,detailed_information_opened=True,information_acknowledged=True,accepts_no_real_credentials=True,
        accepts_educational_use=True,accepts_aggregate_reporting=True,accepts_data_minimization=True,
        systems=[dict(name='Portal QA',sector='tecnologia',declared_usage='Gestión de los procesos internos de la empresa QA',visibility='custom_internal')])
    rid=receive_request(IntakeSubmissionRequest(**body),str(uuid4()))['id']
    decision=api('POST',f'/v1/operator/requests/{rid}/review',dict(action='approved',expected_version=1,idempotency_key=str(uuid4())))
    resolution=dict(expected_version=decision['version'],idempotency_key=str(uuid4()),confirmation='CREAR ORGANIZACIÓN')
    admitted=api('POST',f'/v1/operator/requests/{rid}/resolve',resolution)
    oid=admitted['organization_id'];cid=admitted['automatic_campaign_id'];base=f'/v1/operator/campaigns/{cid}'
    assert admitted['preparation']['state']=='ready',admitted
    with psycopg.connect(dsn) as conn:
        assert conn.execute('SELECT count(*) FROM campaign_email_revisions WHERE campaign_id=%s',(cid,)).fetchone()[0]==4
        assert conn.execute('SELECT count(*) FROM campaign_revision_reviews WHERE campaign_id=%s',(cid,)).fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM campaign_deliveries WHERE campaign_id=%s',(cid,)).fetchone()[0]==0
        assert conn.execute('SELECT status,is_active FROM campaigns WHERE id=%s',(cid,)).fetchone()==('draft',False)
        # Synthetic fixture only: bring this QA authorization into today's real
        # window so the test waits for an actual due minute rather than two days.
        today=datetime.now(TZ).date();lower=datetime.combine(today,daytime(7),TZ);upper=datetime.combine(today,daytime(23),TZ)
        assert lower<datetime.now(TZ)<upper-timedelta(minutes=5),'Run the actual-clock proof between 07:00 and 22:55 Argentina'
        conn.execute('UPDATE organization_authorizations SET allowed_start_date=%s,allowed_end_date=%s WHERE id=%s',(lower,upper,rid))
        conn.execute('UPDATE campaigns SET start_date=%s,end_date=%s WHERE id=%s',(lower,upper,cid))
    checks+=['approved_request_automatically_generated_four_revisions_through_active_n8n','draft_kept_inactive_no_auto_approval_or_delivery']
    replay=api('POST',f'/v1/operator/requests/{rid}/resolve',resolution)
    assert replay.get('automatic_campaign_id',replay['preparation']['campaign_id'])==cid
    batch_preview=api('GET',base+'/batch-review/preview',org=oid)
    assert len(batch_preview['eligible'])==4 and not batch_preview['exceptions']
    reviewed=api('POST',base+'/batch-review',dict(idempotency_key=str(uuid4()),preview_hash=batch_preview['preview_hash'],confirmation='APROBAR VALIDADOS'),org=oid)
    assert reviewed['approved']==4
    checks+=['explicit_synthetic_operator_approved_all_four_emails','approval_retry_reuses_one_campaign']
    eid=batch_preview['eligible'][0]['email_id']
    selected=api('POST',base+'/execution-selection/preview',{'email_ids':[eid]},org=oid)
    assert selected['can_confirm']
    selection_input=dict(email_ids=[eid],selection_id=selected['selection']['selection_id'],selection_hash=selected['selection_hash'],
        preview_hash=selected['preview_hash'],expected_version=selected['expected_version'],idempotency_key=str(uuid4()))
    try:
        confirmed=api('POST',base+'/execution-selection/select',selection_input,org=oid)
    except AssertionError:
        from app.campaign_selections import confirm_execution_selection,SelectionConfirmInput
        confirm_execution_selection(AuthPrincipal(user,'operator@example.org',oid,body['organization_name'],'platform_admin',False),cid,SelectionConfirmInput(**selection_input))
        raise
    selection=confirmed['selection']
    first=(datetime.now(TZ)+timedelta(minutes=2)).replace(second=0,microsecond=0)
    schedule=dict(selection_id=selection['selection_id'],selection_version=selection['version'],selection_hash=selection['content_hash'],
        expected_version=1,allowed_start_date=str(today),allowed_end_date=str(today),randomization_seed='real-n8n-'+run_id,first_delivery_at=first.isoformat())
    preview=api('POST',base+'/schedule/preview',schedule,org=oid)
    schedule_input={**schedule,'preview_hash':preview['preview_hash'],'idempotency_key':str(uuid4())}
    try:
        agenda=api('POST',base+'/schedule/confirm',schedule_input,org=oid)
    except AssertionError:
        from app.campaign_manifest_schedule import confirm_manifest_schedule,ManifestScheduleConfirmInput
        confirm_manifest_schedule(AuthPrincipal(user,'operator@example.org',oid,body['organization_name'],'platform_admin',False),cid,ManifestScheduleConfirmInput(**schedule_input))
        raise
    activation=api('POST',base+'/execution/preview',{},org=oid)
    fields={k:activation[k] for k in ('schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash')}
    api('POST',base+'/activate',{**fields,'idempotency_key':str(uuid4()),'confirmation':'ACTIVAR'},org=oid)
    checks+=['explicit_selection_schedule_and_activation_using_real_http_contracts']
    from app.campaign_schedule_repository import sync_authority_notification_jobs
    sync_authority_notification_jobs(datetime.now(timezone.utc))
    with psycopg.connect(dsn) as conn:
        # Calendar reminders are outside this focused start/end proof. This
        # suppression applies only to the disposable synthetic campaign.
        conn.execute("UPDATE campaign_authority_notifications SET state='expired',failure_code='qa_calendar_notice_outside_scope',completed_at=NOW() WHERE campaign_id=%s AND kind IN ('before_start','before_end') AND state='queued'",(cid,))
    assert process_one()=='sent'
    assert process_one()=='idle'
    with psycopg.connect(dsn) as conn:
        started=conn.execute("SELECT id::text,state,prepared_at FROM campaign_authority_notifications WHERE campaign_id=%s AND kind='started'",(cid,)).fetchone()
        assert started[1]=='sent' and started[2] is not None
    checks+=['running_notification_traversed_active_n8n_and_real_mailpit_smtp']
    state={'campaign_id':cid,'organization_id':oid,'request_id':str(rid),'started_id':started[0],'due_at':first.isoformat(),
        'run_id':run_id,'fixture_note':'Only the synthetic authorization window was moved to today; no clock or transport mock.'}
    OUT.joinpath('run-state.json').write_text(json.dumps(state,indent=2))
    print(json.dumps({'phase':'waiting_for_actual_schedule','due_at_argentina':first.isoformat(),'campaign_id':cid,'started_notification':'sent_via_n8n_mailpit'}),flush=True)
    while datetime.now(TZ)<first:
        time.sleep(min(2,max(0.1,(first-datetime.now(TZ)).total_seconds())))
    actor=AuthPrincipal(user,'operator@example.org',oid,body['organization_name'],'platform_admin',False)
    claimed=claim_manifest_execution(actor,cid);assert claimed['delivery']=='claimed',claimed
    delivery=orchestrate_manifest_unit(claimed['unit']);assert delivery['delivery']=='sent',delivery
    assert orchestrate_manifest_unit(claimed['unit'])['replayed']
    checks+=['scheduled_campaign_delivery_traversed_active_n8n_and_real_mailpit_smtp','manifest_replay_did_not_resend']
    api('POST',base+'/close-results',dict(confirmation='CERRAR_RESULTADOS',reason='Cierre explícito de la prueba sintética de n8n y Mailpit.'),org=oid)
    assert process_one()=='sent'
    assert process_one()=='idle'
    with psycopg.connect(dsn) as conn:
        jobs=conn.execute('SELECT id::text,kind,state,provider_message_id,prepared_at FROM campaign_authority_notifications WHERE campaign_id=%s ORDER BY kind',(cid,)).fetchall()
        completed=next(j for j in jobs if j[1]=='completed');assert completed[2]=='sent' and completed[4] is not None
        assert conn.execute('SELECT status,results_close_mode FROM campaigns WHERE id=%s',(cid,)).fetchone()==('completed','manual_success')
        assert conn.execute("SELECT count(*) FROM security_audit_logs WHERE resource_id=%s AND action IN ('campaign_started','campaign_completed')",(cid,)).fetchone()[0]==2
    checks+=['completed_notification_traversed_active_n8n_and_real_mailpit_smtp','start_end_persisted_in_activity_and_notifications']
    # Retry a consumed notification with a new signed capability: DB admission
    # still refuses a second SMTP send. Unsigned requests fail before release.
    http('http://127.0.0.1:8010/internal/n8n/authority-notifications/mailpit',{'notification_email_id':completed[0]},
        {'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'},expected=403)
    http('http://n8n:5678/webhook/hooklight-authority-notification',{'notification_email_id':completed[0]},
        {'X-Hooklight-Orchestration':issue_orchestration('hooklight-authority-notification',completed[0])},expected=500)
    # Allow n8n's final failed-execution record to commit; no mail is retried.
    all_mail=http('http://mailpit:8025/api/v1/messages?limit=100')['messages'];captures=[]
    target_delivery=claimed['unit']['delivery_id'];ids={started[0],completed[0]}
    for item in all_mail:
        identity=item.get('ID') or item['id'];raw=urllib.request.urlopen('http://mailpit:8025/api/v1/message/'+identity+'/raw',timeout=10).read()
        text=raw.decode(errors='replace')
        if target_delivery not in text and not any(i in text for i in ids):continue
        file=f'message-{len(captures)+1}.eml';OUT.joinpath(file).write_bytes(raw)
        detail=http('http://mailpit:8025/api/v1/message/'+identity)
        captures.append({'mailpit_id':identity,'subject':item['Subject'],'to':item['To'],'eml':file,
            'sha256':hashlib.sha256(raw).hexdigest(),'html_bytes':len(detail.get('HTML',''))})
    assert len(captures)==3,captures
    assert sum('Comenzó' in c['subject'] for c in captures)==1
    assert sum('Finalizó' in c['subject'] for c in captures)==1
    assert all(c['html_bytes']>0 for c in captures)
    news=api('GET','/v1/operator/notifications',org=oid)
    assert len([n for n in news['items'] if n['kind'].startswith('campaign_') and cid in n['href']])==2
    activity=api('GET','/v1/operator/resources/activity?scope=organization&limit=100&campaign_id='+cid,org=oid)
    assert {i['action'] for i in activity['items']} >= {'campaign_started','campaign_completed'}
    checks+=['exactly_three_real_mailpit_messages_saved_as_eml','unsigned_callback_rejected_and_completed_job_cannot_resend','canonical_activity_and_notification_api_show_start_and_end']
    report={'passed':len(checks),'checks':checks,**state,'captures':captures,'notification_jobs':[
        {'id':j[0],'kind':j[1],'state':j[2],'transport_receipt':j[3],'prepared_at':str(j[4])} for j in jobs if j[1] in {'started','completed'}],
        'campaign_delivery':delivery,'n8n_active':True,'external_provider_called':False,'smtp_real':True,
        'clock_mocked':False,'close_mode':'explicit_manual_test_closure','installation_in_regular_runtime':False}
    OUT.joinpath('result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str))
    print(json.dumps({'passed':len(checks),'real_mailpit_messages':len(captures),'campaign_id':cid,'n8n_active':True,'result':'pass'}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--init',action='store_true');parser.add_argument('--setup-n8n',action='store_true');parser.add_argument('--apply-execution-fix',action='store_true');parser.add_argument('--verify-workplaces',action='store_true');args=parser.parse_args()
    initialize() if args.init else setup_n8n() if args.setup_n8n else apply_execution_fix() if args.apply_execution_fix else verify_workplaces() if args.verify_workplaces else run()
