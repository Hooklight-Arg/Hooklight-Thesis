"""Extend previous QA on a disposable PG DB. No real email or provider calls."""
from contextlib import ExitStack
from datetime import datetime,timedelta
import json
import os
from pathlib import Path
import sys
from uuid import uuid4
from unittest.mock import patch
import psycopg
import validate_authorized_local_tests as prior
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics

previous=metrics.run_b11


def run(ctx):
    previous(ctx)
    root=Path(sys.argv[sys.argv.index('--root')+1]);target=ctx['target'];client=ctx['client'];checks=ctx['checks']
    with psycopg.connect(target) as c:
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")]
        before=fixture.snapshot(c,tables)
        ddl=(root/'sql/schema/048_create_operator_notifications.sql').read_text()
        c.execute(ddl);c.execute(ddl)
        assert fixture.snapshot(c,tables)==before
        assert c.execute('SELECT count(*) FROM administrative_email_notifications').fetchone()==(0,)
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    from app.rate_limit import _REQUESTS
    def call(method,path,body=None,status=200,role='platform_admin'):
        _REQUESTS.clear()
        token=issue_access_token(Membership(str(ctx['users'][role]),role+'@example.com',None if role=='platform_admin' else str(ctx['org_a']),None,role,False))
        r=client.request(method,path,json=body,headers={'Authorization':'Bearer '+token})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json()
    from app.campaign_scheduler import LOCAL_TIMEZONE
    today=datetime.now(LOCAL_TIMEZONE).date()
    body={'submission_key':str(uuid4()),'organization_name':'Institución de regresión notificaciones','organization_sector':'Education',
        'organization_domain':'notifications.example.org','organization_country':'Argentina','organization_province':'Mendoza','organization_department':'Capital',
        'contact_name':'Ana Fixture','contact_role':'Responsable','contact_email':'ana@notifications.example.org','recipient_mode':'individual',
        'participants':[{'first_name':'Eva','last_name':'Ejemplo','email':'eva@notifications.example.org','area':'Administración','role':'Analista','age':32}],
        'shared_mailboxes':[],'allowed_start_date':today.isoformat(),'allowed_end_date':(today+timedelta(days=10)).isoformat(),
        'campaign_goal':'Concientización institucional','campaign_difficulty':'media','authorization_confirmed':True,'detailed_information_opened':True,'information_acknowledged':True,
        'systems':[{'name':'Portal sintético','sector':'Education','declared_usage':'Portal interno de tareas','visibility':'custom_internal'}]}
    news=call('GET','/v1/operator/notifications?limit=100');original=news['unread_count']
    with patch('urllib.request.urlopen',side_effect=AssertionError('Real network forbidden')):
        received=call('POST','/intake/submissions',body);rid=received['submission_id']
        assert call('POST','/intake/submissions',body)['submission_id']==rid
        news=call('GET','/v1/operator/notifications?limit=100');assert news['unread_count']==original+1
        item=next(n for n in news['items'] if n['request_id']==rid)
        assert item['title']=='Nueva solicitud recibida' and item['href']=='#/requests/'+rid
        assert call('POST','/v1/operator/notifications/'+item['id']+'/read')['unread_count']==original
        assert call('POST','/v1/operator/notifications/'+item['id']+'/read')['unread_count']==original
        assert next(n for n in call('GET','/v1/operator/notifications?limit=100')['items'] if n['id']==item['id'])['read_at']
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM administrative_email_notifications WHERE notification_id=%s',(item['id'],)).fetchone()==(1,)
            assert c.execute('SELECT state FROM administrative_email_notifications WHERE notification_id=%s',(item['id'],)).fetchone()==('queued',)
        decision={'expected_version':1,'idempotency_key':str(uuid4()),'action':'approved','notes':'Regresión de aprobación'}
        approved=call('POST',f'/v1/operator/requests/{rid}/review',decision)
        assert call('POST',f'/v1/operator/requests/{rid}/review',decision)==approved
        call('POST',f'/v1/operator/requests/{rid}/review',{**decision,'expected_version':2,'idempotency_key':str(uuid4())},409)
        assert rid not in {r['id'] for r in call('GET','/v1/operator/requests')['items']}
        assert call('GET',f'/v1/operator/requests/{rid}')['state']=='approved'
        resolution={'expected_version':2,'idempotency_key':str(uuid4()),'confirmation':'CREAR ORGANIZACIÓN'}
        linked=call('POST',f'/v1/operator/requests/{rid}/resolve',resolution)
        oid=linked['organization_id']
        assert call('POST',f'/v1/operator/requests/{rid}/resolve',resolution)['replayed']
        call('POST',f'/v1/operator/requests/{rid}/resolve',{**resolution,'idempotency_key':str(uuid4())},409)
        detail=call('GET',f'/v1/operator/requests/{rid}');assert detail['finalized'] and detail['organization_name']==body['organization_name']
        visible=call('GET','/v1/operator/resources/organizations?scope=global&limit=100')['items']
        assert any(o['id']==oid for o in visible)
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM organizations WHERE name=%s',(body['organization_name'],)).fetchone()==(1,)
            assert c.execute('SELECT count(*) FROM institutional_request_decisions WHERE request_id=%s',(rid,)).fetchone()==(1,)
        checks+=['request_news_and_email_outbox_atomic_idempotent_duplicate_submission','per_user_unread_count_read_receipt_idempotent','approval_removed_from_pending_reapproval_409','resolution_linked_finalized_visible_default_directory_no_demo_inference','resolution_repeat_same_key_one_org_new_key_409']
        # Admission and transport are tested only with a fake n8n endpoint.
        from app.administrative_notifications import dispatch_new_request_notifications,prepare,complete
        admin_email='platform_admin@example.com'
        call('PUT','/v1/operator/local/authorized-tests',{'email':admin_email,'active':True,'expected_version':0,'idempotency_key':str(uuid4()),'notes':'Synthetic administrator notification permission'})
        sent=[]
        def fake_send(path,payload,**kwargs):
            assert path=='hooklight-admin-notification'
            m=prepare(payload['notification_email_id']);sent.append(m)
            assert m['to_email']==admin_email and '{{OPEN_PIXEL}}' not in m['html_body']
            assert '/operator/#/requests/'+rid in m['html_body']
            assert complete(payload['notification_email_id'],True,'synthetic-provider-id')['state']=='sent'
            return {'state':'sent'}
        env={'HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED':'true','HOOKLIGHT_MODE':'local_live_test','HOOKLIGHT_EMAIL_TRANSPORT':'mailgun','HOOKLIGHT_LIVE_TEST_SEND_ENABLED':'true',
            'HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY':'true','HOOKLIGHT_PUBLIC_BASE_URL':'https://notifications-qa.trycloudflare.com','HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID':'synthetic',
            'MAILGUN_WEBHOOK_SIGNING_KEY':'synthetic-key-for-test','MAILGUN_WEBHOOK_SIGNING_KEY_FILE':''}
        with patch.dict(os.environ,env),patch('app.n8n_orchestrator._post_json',side_effect=fake_send):
            dispatch_new_request_notifications(rid);dispatch_new_request_notifications(rid);assert len(sent)==1
        # Signed provider confirmations stay in the administrative namespace.
        from app.mailgun_webhooks import process_mailgun_webhook
        import hashlib,hmac,time
        event={'signature':{'timestamp':str(int(time.time())),'token':'synthetic-receipt'},
            'event-data':{'id':'synthetic-administrative-delivered','event':'delivered','recipient':admin_email,
                'message':{'headers':{'message-id':'synthetic-provider-id'}}}}
        event['signature']['signature']=hmac.new(env['MAILGUN_WEBHOOK_SIGNING_KEY'].encode(),
            (event['signature']['timestamp']+event['signature']['token']).encode(),hashlib.sha256).hexdigest()
        with patch.dict(os.environ,env):
            receipt=process_mailgun_webhook(event);assert receipt['administrative_notification'] and receipt['recorded']
            assert not process_mailgun_webhook(event)['recorded']
        assert call('GET',f'/v1/operator/requests/{rid}')['email_notifications'][0]['mailgun_delivered']
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM campaign_deliveries WHERE campaign_id=%s',(rid,)).fetchone()==(0,)
        checks+=['administrative_email_fake_Mailgun_no_campaign_no_tracking_at_most_once']
        checks+=['administrative_signed_delivery_receipt_isolated_from_campaign_and_deduplicated']
        # A new request without an authorized admin address is blocked, never handed to transport.
        blocked_id=call('POST','/intake/submissions',{**body,'submission_key':str(uuid4()),'organization_name':'Segunda solicitud regresión'})['submission_id']
        call('PUT','/v1/operator/local/authorized-tests',{'email':admin_email,'active':False,'expected_version':1,'idempotency_key':str(uuid4()),'notes':'Synthetic revocation'})
        with patch.dict(os.environ,env),patch('app.n8n_orchestrator._post_json',side_effect=AssertionError('Unauthorized admin email must not send')):
            dispatch_new_request_notifications(blocked_id)
        with psycopg.connect(target) as c:
            row=c.execute('SELECT state,failure_code FROM administrative_email_notifications e JOIN operator_notifications n ON n.id=e.notification_id WHERE n.request_id=%s',(blocked_id,)).fetchone()
            assert row==('blocked','recipient_not_authorized_local'),row
        checks+=['administrative_email_revocation_fail_closed_no_provider_call']
        call('PUT','/v1/operator/local/authorized-tests',{'email':admin_email,'active':True,'expected_version':2,'idempotency_key':str(uuid4()),'notes':'Synthetic reactivation'})
        uncertain_id=call('POST','/intake/submissions',{**body,'submission_key':str(uuid4()),'organization_name':'Notificación incierta'})['submission_id']
        with patch.dict(os.environ,env),patch('app.n8n_orchestrator._post_json',side_effect=TimeoutError('Synthetic lost response')) as transport:
            dispatch_new_request_notifications(uncertain_id);dispatch_new_request_notifications(uncertain_id)
            assert transport.call_count==1
        with psycopg.connect(target) as c:
            assert c.execute('SELECT state FROM administrative_email_notifications e JOIN operator_notifications n ON n.id=e.notification_id WHERE n.request_id=%s',(uncertain_id,)).fetchone()==('uncertain',)
        checks+=['administrative_notification_timeout_uncertain_never_auto_retried']
        # Another administrator has independent read receipts for the same news.
        other=uuid4()
        with psycopg.connect(target) as c:
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','other-admin@example.com','Other admin')",(other,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(uuid4(),other,ctx['org_a']))
        from app.auth import AuthPrincipal
        from app.operator_notifications import list_notifications,mark_read
        other_actor=AuthPrincipal(str(other),'other-admin@example.com',None,None,'platform_admin',False)
        initial=list_notifications(other_actor,100)['unread_count']
        assert next(n for n in list_notifications(other_actor,100)['items'] if n['id']==item['id'])['read_at'] is None
        mark_read(other_actor,item['id']);assert list_notifications(other_actor,100)['unread_count']==initial-1
        checks+=['read_receipts_are_independent_per_admin_and_not_navigation_pending_state']


metrics.run_b11=run
if __name__=='__main__':
    import builtins
    output=builtins.print
    def evidence(value='',*args,**kwargs):
        if isinstance(value,str) and value.startswith('{"checks":'):
            root=Path(sys.argv[sys.argv.index('--root')+1]);(root/'notifications-qa.json').write_text(json.dumps(json.loads(value),indent=2))
        output(value,*args,**kwargs)
    with patch('builtins.print',side_effect=evidence):fixture.main()
