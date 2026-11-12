"""Additional B11 assertions for the complete B10 acceptance fixture, disposable only."""
import json
import os
from pathlib import Path
from dataclasses import asdict
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row


def run_b11(context):
    from app.campaign_metrics import load_metrics
    from app.operator_repository import load_campaign_monitoring
    from app.final_report import load_campaign_final_report, build_campaign_final_report_pdf
    target, actor, call, checks = [context[k] for k in ('target','actor','call','checks')]
    assert 'hooklight_qa_b11_' in target
    eid_a, eid_c, eid_b, foreign = [context[k].rsplit('/',1)[1] for k in ('root','root_c','root_b','outside')]
    path = '/v1/operator/campaigns/a/monitoring'
    d_a, d_c = context['unit'].delivery_id, context['unit2'].delivery_id
    p_a, p_c = context['p_a'], context['p_shared']
    # Synthetic events only: exercise the unchanged UNIQUE delivery/event indexes.
    with psycopg.connect(target) as c:
        for did,pid,kind in [(d_a,p_a,'open'),(d_a,p_a,'click'),(d_c,p_c,'open'),(d_c,p_c,'click')]:
            for _ in range(3):
                c.execute('''INSERT INTO events(campaign_id,user_id,delivery_id,event_type)
                    VALUES('a',%s,%s,%s) ON CONFLICT DO NOTHING''',(pid,did,kind))
        for _ in range(2):
            c.execute('''INSERT INTO mailgun_webhook_receipts(provider_event_id,signature_hash,organization_id,campaign_id,delivery_id,event_type)
                VALUES(%s,%s,%s,'a',%s,'delivered')''',(str(uuid4()),uuid4().hex,context['org_a'],d_a))
        # Existing schema permits inconsistent legacy links; attribution must fail closed.
        c.execute("INSERT INTO events(campaign_id,user_id,delivery_id,event_type) VALUES('other',%s,%s,'bounce')",(context['p_other'],d_a))
        c.execute("INSERT INTO events(campaign_id,user_id,event_type) VALUES('a',NULL,'open')")
    report = call('GET',path,role='analyst')['metrics']
    assert report['total']['delivery_count']==2
    assert report['total']['accepted_deliveries']==1  # C is durably uncertain, never presented as accepted.
    assert report['total']['delivered_deliveries']==1 and report['total']['provider_receipts']['delivered']==2
    assert report['total']['events']['open']=={'events':3,'recipients':2}
    assert report['total']['events']['click']=={'events':2,'recipients':2}
    assert report['legacy_unattributed']['events']['open']=={'events':1,'recipients':0}
    by_email={e['email_id']:e for e in report['emails']}
    assert set(by_email)=={eid_a,eid_c} and eid_b not in by_email
    assert by_email[eid_a]['revisions'][0]['number']==2 and by_email[eid_c]['revisions'][0]['number']==4
    assert by_email[eid_a]['revisions'][0]['revision_id']==context['r1']['revision_id']
    assert by_email[eid_c]['revisions'][0]['revision_id']==context['rc']['revision_id']
    assert by_email[eid_c]['metrics']['shared_mailboxes']==1
    def rate(m,metric='opened_unique',unit='deliveries',population='accepted'):
        return next(r for r in m['rates'] if (r['metric'],r['unit'],r['population'])==(metric,unit,population))
    assert rate(report['total'])['numerator']==rate(report['total'])['denominator']==1
    assert rate(by_email[eid_c]['metrics'])['percent'] is None
    assert rate(report['total'],population='delivered')['denominator']==1
    assert rate(report['total'],unit='shared_mailboxes')['denominator']==0
    for metric in ('open','click','sent'):
        assert report['total']['events'].get(metric,{}).get('events',0)==sum(e['metrics']['events'].get(metric,{}).get('events',0) for e in report['emails'])+report['legacy_unattributed']['events'].get(metric,{}).get('events',0)
    assert call('GET',path+'?email_id='+eid_a)['metrics']['focus']['email_id']==eid_a
    assert call('GET',path+'?email_id='+eid_c+'&revision_id='+context['rc']['revision_id'])['metrics']['focus']['number']==4
    assert call('GET',path+'?email_id='+eid_b)['metrics']['focus'] is None
    call('GET',path+'?email_id='+foreign,404)
    call('GET',path+'?email_id='+eid_a+'&revision_id='+context['rc']['revision_id'],404)
    call('GET',path+'?revision_id='+context['r1']['revision_id'],422)
    call('GET',path+'?email_id=bad',422)
    call('GET',path,404,org=context['org_b'],role='platform_admin')
    for role in ('platform_admin','campaign_manager','approver','analyst'):
        call('GET',path,role=role)
    for role in ('member','partner_admin','partner_manager','partner_analyst'):
        call('GET',path,403,role=role)
    with psycopg.connect(target) as c:
        c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s', (context['users']['analyst'],))
    try:
        call('GET',path,401,role='analyst')
    finally:
        with psycopg.connect(target) as c:
            c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s', (context['users']['analyst'],))
    checks+=['B11_real_membership_revocation_401']
    checks+=['B11_A_r2_C_r4_B_zero','B11_status_and_raw_events_reconcile','B11_UNIQUE_open_click','B11_receipt_not_transport_delivery_dedup',
             'B11_same_cohort_period_NULL_denominator','B11_shared_is_mailbox_not_50_people','B11_CANONICAL_filters_cross_campaign_revision_404','B11_all_roles_real_JWT_membership']
    # Snapshot projection remains stable even if presentation/configuration changes.
    # Hypothetical append/current-approval changes are rollback-only synthetic fixtures;
    # B04-B10 correctly prohibit modifying content after operational execution.
    with psycopg.connect(target,row_factory=dict_row) as c:
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(context['org_a']),))
        with c.transaction(force_rollback=True):
            c.execute("UPDATE campaign_emails SET name='Portal renombrado' WHERE id=%s",(eid_a,))
            for table in ('campaign_revision_reviews','campaign_email_revisions'):
                c.execute('ALTER TABLE '+table+' DISABLE TRIGGER USER')
            c.execute("UPDATE campaign_revision_reviews SET decision='rejected' WHERE revision_id=%s",(context['r1']['revision_id'],))
            c.execute('''INSERT INTO campaign_email_revisions(id,organization_id,campaign_id,email_id,number,content_hash,document,origin,provider,model)
                SELECT %s,organization_id,campaign_id,email_id,99,content_hash,document,origin,provider,model
                FROM campaign_email_revisions WHERE id=%s''',(uuid4(),context['r1']['revision_id']))
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            with c.cursor() as cur:
                changed=load_metrics(cur,actor,'a')
            changed_a=next(e for e in changed['emails'] if e['email_id']==eid_a)
            assert changed_a['name']=='Portal renombrado'
            assert changed_a['revisions'][0]['revision_id']==context['r1']['revision_id']
            def stable(m):
                return {**m,'rates':[{k:v for k,v in r.items() if k!='period_end'} for r in m['rates']]}
            assert stable(changed_a['metrics'])==stable(by_email[eid_a]['metrics'])
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(context['org_b']),))
        for view in ('campaign_delivery_attribution','campaign_event_attribution','campaign_receipt_attribution'):
            assert c.execute('SELECT count(*) AS n FROM '+view).fetchone()['n']==0
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(context['org_a']),))
        with c.cursor() as cur:
            other=load_metrics(cur,actor,'other')
        assert other['legacy_unattributed']['events']['bounce']['events']==1
        assert other['total']['events']['bounce']['events']==1  # Cannot appear as Email A/r2 of another campaign.
        c.execute('RESET ROLE')
        views=c.execute("SELECT relname,reloptions FROM pg_class WHERE relname IN ('campaign_delivery_attribution','campaign_event_attribution','campaign_receipt_attribution')").fetchall()
        assert len(views)==3 and all('security_invoker=true' in v['reloptions'] for v in views)
        assert c.execute("SELECT rolbypassrls FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()['rolbypassrls'] is False
        assert c.execute("SHOW TimeZone").fetchone()['TimeZone'] in ('Etc/UTC','UTC')
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        c.execute("SELECT set_config('hooklight.organization_id','',true)")
        assert c.execute('SELECT count(*) AS n FROM campaign_event_attribution').fetchone()['n']==0
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(context['org_a']),))
        timings={}
        for view in ('campaign_delivery_attribution','campaign_event_attribution','campaign_receipt_attribution'):
            plan=c.execute('EXPLAIN (ANALYZE,FORMAT JSON) SELECT * FROM '+view+' WHERE campaign_id=%s AND organization_id=%s',('a',context['org_a'])).fetchone()['QUERY PLAN'][0]
            timings[view]={'execution_ms':plan['Execution Time'],'rows':plan['Plan']['Actual Rows']}
    checks+=['B11_latest_approval_rename_NO_reattribution','B11_inconsistent_legacy_event_stays_original_campaign_bucket','B11_invoker_views_real_RLS_NOBYPASS']
    closed=call('GET','/v1/operator/campaigns/closed/monitoring',role='analyst')['metrics']
    assert closed['emails']==[] and closed['legacy_unattributed']['delivery_count']==1
    assert closed['total']=={**closed['legacy_unattributed'],'rates':closed['total']['rates']}
    private=json.dumps(report)
    for pid in (p_a,p_c):
        assert str(pid) not in private and str(pid)+'@example.com' not in private
    for prefix in ('recipient_key','participant_id','user_id','html_body','sender_email'):
        assert '"'+prefix+'"' not in private
    # Closed-report precondition and old values remain intact; no disk PDF regenerated.
    call('GET','/v1/operator/campaigns/a/report.pdf',409,role='analyst')
    folder=Path(os.environ.get('HOOKLIGHT_B11_ARTIFACT_DIR','/tmp/hooklight-b11-pdf'))
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'b11-metrics.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'b11-query-plans.json').write_text(json.dumps(timings,indent=2),encoding='utf-8')
    legacy_report=load_campaign_final_report('closed',actor)
    (folder/'b11-legacy-data.json').write_text(json.dumps(asdict(legacy_report),default=str),encoding='utf-8')
    (folder/'b11-legacy.pdf').write_bytes(build_campaign_final_report_pdf(legacy_report))
    with psycopg.connect(target) as c:
        # Synthetic campaign closure only. No callbacks or production lifecycle.
        c.execute("UPDATE campaigns SET status='completed',is_active=false,tracking_status='closed',results_closed_at=NOW(),results_close_mode='manual_success',results_close_reason='Fixture sintético B11' WHERE id='a'")
    response=context['client'].get('/v1/operator/campaigns/a/report.pdf',headers=context['headers']('analyst'))
    assert response.status_code==200 and response.content.startswith(b'%PDF')
    (folder/'b11-campaign.pdf').write_bytes(response.content)
    (folder/'b11-campaign-data.json').write_text(json.dumps(asdict(load_campaign_final_report('a',actor)),default=str),encoding='utf-8')
    checks+=['B11_no_PII_or_individual_detail','B11_legacy_snapshot_NOT_sent_revision','B11_closed_precondition_old_figures_preserved','B11_EXPLAIN_invoker_and_missing_context_empty']

