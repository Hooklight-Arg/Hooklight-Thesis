"""Fresh disposable PostgreSQL proof. No external provider, n8n, SMTP or Mailgun.

Uses synthetic content labelled ai_provider solely as a DB fixture. Does not
claim real AI/provider validation. Run with the updated app and SQL in /tmp.
"""
import os
import sys
from pathlib import Path
from uuid import uuid4
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0,'/tmp/live-test-qa/api')
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from fastapi import HTTPException
from app.auth import AuthPrincipal
from app import live_test, local_delivery_worker as worker
from app.operator_service import generate_operator_campaign_drafts
from app import operator_service
from app.campaign_generator import generate_campaign_variants_from_row
from app.operator_repository import activate_campaign, OperatorRepositoryError, close_campaign_results
from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf


def main():
    cfg=conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL'])
    name='hooklight_qa_live_'+uuid4().hex[:12]
    admin=make_conninfo(**{**cfg,'dbname':'postgres'})
    target=make_conninfo(**{**cfg,'dbname':name})
    created=False
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)));created=True
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_ENVIRONMENT='local',HOOKLIGHT_MODE='local_safe',
            HOOKLIGHT_EMAIL_TRANSPORT='mailpit',HOOKLIGHT_LIVE_TEST_ALLOWLIST='authorized@example.com',HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED='false')
        with psycopg.connect(target) as c:
            for kind in ['schema','views']:
                for p in sorted((Path('/tmp/live-test-qa/sql')/kind).glob('*.sql')): c.execute(p.read_text(encoding='utf-8'))
            org,uid=str(uuid4()),str(uuid4())
            c.execute("INSERT INTO organizations(id,name,industry) VALUES (%s,'QA admin','QA')",(org,))
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES (%s,'hooklight-local','admin@example.com','QA')",(uid,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,'platform_admin')",(str(uuid4()),uid,org))
            c.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,tracking_status,results_closed_at,created_at) VALUES ('historical-qa','History',%s,'completed',false,'closed',NOW(),NOW()-INTERVAL '1 day')",(org,))
            c.execute("UPDATE live_test_send_guard SET outcome='accepted',reserved_at=NOW(),completed_at=NOW()")
            legacy=c.execute('SELECT row_to_json(g)::text FROM live_test_send_guard g').fetchone()
        actor=AuthPrincipal(uid,'admin@example.com',org,'QA admin','platform_admin',False)
        def expect_error(fn,status=409):
            try:fn()
            except HTTPException as exc: assert exc.status_code==status
            else:raise AssertionError('Expected blocked operation')
        expect_error(lambda:live_test.create_test(live_test.CreateLiveTest(recipient_email='other@example.com',confirmation='PREPARAR SIN ENVIAR'),actor))
        a=live_test.create_test(live_test.CreateLiveTest(recipient_email='authorized@example.com',confirmation='PREPARAR SIN ENVIAR'),actor)
        scope=replace(actor,organization_id=str(a['organization_id']),organization_name=a['name'])
        campaign=a['campaign_id']
        # No provider calls. Generator fixture exercises actual draft persistence.
        def fake(row,**kwargs):
            result=generate_campaign_variants_from_row(row,variant_count=kwargs['variant_count'],force_offline=True)
            for item in result.variants:item.campaign.generation_mode='ai_provider'
            return result
        operator_service.generate_campaign_variants_from_row=fake
        generate_operator_campaign_drafts(scope,campaign)
        preview=live_test.preview_test(campaign,scope)
        assert not preview['send_enabled'] and preview['content']['recipient']=='authorized@example.com'
        # Independent of the wall clock: a due slot in the fictitious authorized window.
        from datetime import datetime,timedelta
        from zoneinfo import ZoneInfo
        slot=(datetime.now(ZoneInfo('America/Argentina/Buenos_Aires'))-timedelta(days=1)).replace(hour=12,minute=0,second=0,microsecond=0)
        live_test.review_schedule_time=lambda:slot
        with psycopg.connect(target) as c:c.execute("UPDATE campaigns SET start_date=NOW()-INTERVAL '2 days' WHERE id=%s",(campaign,))
        expect_error(lambda:live_test.approve_test(campaign,live_test.ReviewLiveTest(content_hash='0'*64,confirmation='APROBAR CONTENIDO'),scope))
        live_test.approve_test(campaign,live_test.ReviewLiveTest(content_hash=preview['content_hash'],confirmation='APROBAR CONTENIDO'),scope)
        preview=live_test.preview_test(campaign,scope)
        expect_error(lambda:live_test.send_test(campaign,live_test.SendLiveTest(preview_hash=preview['preview_hash'],confirmation='ENVIAR 1 CORREO REAL A authorized@example.com'),'synthetic',scope))
        expect_error(lambda:live_test.preview_test(campaign,actor),404)
        session=live_test.client_session(campaign,scope)
        assert session['role']=='analyst' and session['access_token']
        print('new_campaign_allowlist_approval_safe_mode_client_session_rls=ok',flush=True)
        os.environ.update(HOOKLIGHT_MODE='local_live_test',HOOKLIGHT_EMAIL_TRANSPORT='mailgun',HOOKLIGHT_PUBLIC_BASE_URL='https://qa.trycloudflare.com',
            HOOKLIGHT_LIVE_TEST_SEND_ENABLED='true',HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID=campaign,HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='true')
        live_test.verify_public_tracking_origin=lambda: None  # No network in the isolated DB test.
        try:activate_campaign(scope,campaign,None)
        except OperatorRepositoryError:pass
        else:raise AssertionError('Generic activation must be blocked')
        preview=live_test.preview_test(campaign,scope);assert preview['send_enabled'],preview['blocking_reasons']
        # Stub n8n boundary: reserve only, NEVER invoke a transport.
        live_test.orchestrate_delivery=lambda *_: worker.process_next_orchestrated_delivery(campaign,scope.organization_id)
        result=live_test.send_test(campaign,live_test.SendLiveTest(preview_hash=preview['preview_hash'],confirmation='ENVIAR 1 CORREO REAL A authorized@example.com'),'synthetic',scope)
        assert result['delivery']=='prepared'
        delivery=result['delivery_id']
        expect_error(lambda:live_test.send_test(campaign,live_test.SendLiveTest(preview_hash=preview['preview_hash'],confirmation='ENVIAR 1 CORREO REAL A authorized@example.com'),'synthetic',scope))
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims=list(pool.map(lambda _:worker._claim_next_live_test_delivery(target,campaign,'authorized@example.com'),range(4)))
        assert all(item is None for item in claims)
        assert worker._claim_next_live_test_delivery(target,'historical-qa','authorized@example.com') is None
        with psycopg.connect(target) as c:assert c.execute('SELECT row_to_json(g)::text FROM live_test_send_guard g').fetchone()==legacy
        print('explicit_send_reservation_no_transport_duplicate_concurrency_historical_guard=ok',flush=True)
        # A signed-event service has already validated the signature; simulate early receipt.
        from app.mailgun_webhooks import _queue_event
        from datetime import datetime,timezone
        _queue_event('qa-delivered','qa-signature','qa-message','delivered',datetime.now(timezone.utc))
        worker.finalize_orchestrated_mailgun_delivery(delivery,organization_id=scope.organization_id,accepted=True,provider_message_id='<qa-message>',failure_reason=None)
        with psycopg.connect(target) as c:
            assert c.execute("SELECT count(*) FROM mailgun_webhook_receipts WHERE delivery_id=%s AND event_type='delivered'",(delivery,)).fetchone()[0]==1
            assert c.execute('SELECT count(*) FROM live_test_pending_webhooks').fetchone()[0]==0
            assert c.execute('SELECT row_to_json(g)::text FROM live_test_send_guard g').fetchone()==legacy
        close_campaign_results(scope,campaign,'Cierre de la prueba sintética de base de datos')
        assert build_campaign_final_report_pdf(load_campaign_final_report(campaign,scope)).startswith(b'%PDF')
        # New tests do not reset older ones. Frequency limit remains global.
        os.environ['HOOKLIGHT_MODE']='local_safe'
        b=live_test.create_test(live_test.CreateLiveTest(recipient_email='authorized@example.com',confirmation='PREPARAR SIN ENVIAR'),actor)
        assert b['campaign_id']!=campaign
        with psycopg.connect(target) as c:
            assert c.execute('SELECT NOT hooklight_live_slot_available()').fetchone()[0]
            # Alter only disposable fixture timestamps to exercise the next interval.
            c.execute("UPDATE live_test_runs SET reserved_at=NOW()-INTERVAL '11 minutes' WHERE campaign_id=%s",(campaign,))
            c.execute("UPDATE campaigns SET start_date=NOW()-INTERVAL '2 days' WHERE id=%s",(b['campaign_id'],))
        scope_b=replace(actor,organization_id=str(b['organization_id']),organization_name=b['name'])
        generate_operator_campaign_drafts(scope_b,b['campaign_id'])
        pb=live_test.preview_test(b['campaign_id'],scope_b)
        live_test.approve_test(b['campaign_id'],live_test.ReviewLiveTest(content_hash=pb['content_hash'],confirmation='APROBAR CONTENIDO'),scope_b)
        os.environ.update(HOOKLIGHT_MODE='local_live_test',HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID=b['campaign_id'])
        pb=live_test.preview_test(b['campaign_id'],scope_b);assert pb['send_enabled']
        def concurrent_delivery(*_):
            os.environ['HOOKLIGHT_PUBLIC_BASE_URL']='https://changed.trycloudflare.com'
            assert worker._claim_next_live_test_delivery(target,b['campaign_id'],'authorized@example.com') is None
            os.environ['HOOKLIGHT_PUBLIC_BASE_URL']='https://qa.trycloudflare.com'
            with psycopg.connect(target) as c:
                did=c.execute('SELECT draft_id FROM campaign_deliveries WHERE campaign_id=%s',(b['campaign_id'],)).fetchone()[0]
                c.execute("UPDATE ai_campaign_drafts SET subject=subject||' changed' WHERE id=%s",(did,))
            assert worker._claim_next_live_test_delivery(target,b['campaign_id'],'authorized@example.com') is None
            with psycopg.connect(target) as c:
                c.execute('UPDATE ai_campaign_drafts SET subject=%s WHERE id=%s',(pb['content']['subject'],did))
                c.execute("UPDATE ai_campaign_drafts SET approval_status='draft' WHERE id=%s",(did,))
            assert worker._claim_next_live_test_delivery(target,b['campaign_id'],'authorized@example.com') is None
            with psycopg.connect(target) as c:c.execute("UPDATE ai_campaign_drafts SET approval_status='approved' WHERE id=%s",(did,))
            assert worker._claim_next_live_test_delivery(target,b['campaign_id'],'outside@example.com') is None
            with ThreadPoolExecutor(max_workers=4) as pool:
                items=list(pool.map(lambda _:worker._claim_next_live_test_delivery(target,b['campaign_id'],'authorized@example.com'),range(4)))
            assert sum(x is not None for x in items)==1
            return {'delivery':'prepared'}
        live_test.orchestrate_delivery=concurrent_delivery
        live_test.send_test(b['campaign_id'],live_test.SendLiveTest(preview_hash=pb['preview_hash'],confirmation='ENVIAR 1 CORREO REAL A authorized@example.com'),'synthetic',scope_b)
        with psycopg.connect(target) as c:assert c.execute('SELECT row_to_json(g)::text FROM live_test_send_guard g').fetchone()==legacy
        print('early_webhook_correlated_close_pdf_second_independent_test_rate_limit=ok',flush=True)
        print('changed_public_url_modified_content_unapproved_wrong_recipient_first_claim_concurrency=blocked',flush=True)
    finally:
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
            print('only_created_qa_database_removed=ok',flush=True)


if __name__=='__main__':main()
