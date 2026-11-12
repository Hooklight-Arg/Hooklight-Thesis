"""B13.2/B14 REAL PostgreSQL + HTTP in a disposable DB; no live/provider actions.

Extends the unchanged B10/B11/B12/B13 security fixture. Never invokes ASGI lifespan.
"""
import sys
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import psycopg
from psycopg.rows import dict_row
import validate_navigation_pg as base
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as checks_module

previous=checks_module.run_b11


def run(ctx):
    previous(ctx)
    client,call,target,checks=[ctx[k] for k in ('client','call','target','checks')]
    migration=Path(sys.argv[sys.argv.index('--root')+1])/'sql/schema/044_create_manual_organization_command.sql'
    with psycopg.connect(target) as c:
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")]
        before=fixture.snapshot(c,tables)
        c.execute(migration.read_text(encoding='utf-8'));c.execute(migration.read_text(encoding='utf-8'))
        assert fixture.snapshot(c,tables)==before
        assert c.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname='manual_organization_requests'").fetchone()==(True,True)
        assert c.execute("SELECT has_function_privilege('public','hooklight_create_manual_organization(uuid,uuid,text,text,text)','EXECUTE')").fetchone()==(False,)
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    from app.rate_limit import _REQUESTS
    def global_call(method,path,body=None,status=200):
        _REQUESTS.clear()
        token=issue_access_token(Membership(str(ctx['users']['platform_admin']),'platform_admin@example.com',None,None,'platform_admin',False))
        r=client.request(method,path,json=body,headers={'Authorization':'Bearer '+token})
        assert r.status_code==status,(method,path,r.status_code,r.text)
        return r.json()
    with patch('urllib.request.urlopen',side_effect=AssertionError('External calls forbidden')):
        payload={'name':'Empresa elegida','idempotency_key':str(uuid4())}
        created=global_call('POST','/v1/operator/organizations',payload,201)
        replay=global_call('POST','/v1/operator/organizations',payload,201)
        assert created['organization']==replay['organization'] and replay['replayed']
        global_call('POST','/v1/operator/organizations',{**payload,'name':'Otro nombre'},409)
        global_call('POST','/v1/operator/organizations',{'name':' empresa ELEGIDA ','idempotency_key':str(uuid4())},409)
        for role in ('campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'):
            call('POST','/v1/operator/organizations',403,{'name':'No permitida','idempotency_key':str(uuid4())},role=role)
        with psycopg.connect(target) as c:
            assert fixture.snapshot(c,['organization_memberships','organization_authorizations','campaigns','participants'])=={t:before[t] for t in ['organization_memberships','organization_authorizations','campaigns','participants']}
        org_id=created['organization']['id']
        # New Organization has no invented consent; B03 continues to fail closed.
        call('POST',f'/v1/operator/organizations/{org_id}/campaigns',404,{'name':'Consentimiento faltante','authorization_id':str(ctx['auth_a']),'idempotency_key':str(uuid4())},role='platform_admin',org=org_id)
        checks+=['B14_manual_create_real_PG_HTTP_idempotent_no_memberships_no_consent_no_campaign_factory','B14_creation_roles_duplicate_conflict_and_missing_consent_fail_closed','B14_DDL_twice_NO_backfill_FORCE_RLS_no_PUBLIC_execute']
        eid=ctx['root'].rsplit('/',1)[1]
        with psycopg.connect(target) as c:
            tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>ALL(%s)",(['organizations','campaigns','campaign_emails','security_audit_logs','campaign_email_requests'],))]
            frozen=fixture.snapshot(c,tables)
            receipts_before=[r[0] for r in c.execute('SELECT to_jsonb(r) FROM campaign_email_requests r')]
            original_org=c.execute('SELECT to_jsonb(o) FROM organizations o WHERE id=%s',(ctx['org_a'],)).fetchone()[0]
            original_campaign=c.execute("SELECT to_jsonb(c) FROM campaigns c WHERE id='a'").fetchone()[0]
            original_email=c.execute('SELECT to_jsonb(e) FROM campaign_emails e WHERE id=%s',(eid,)).fetchone()[0]
        metrics_before=call('GET','/v1/operator/campaigns/a/monitoring',role='analyst')['metrics']
        selection_before=call('GET','/v1/operator/campaigns/a/execution-selection')
        operations=[('organization',f'/v1/operator/organizations/{ctx["org_a"]}',original_org['name'],'Empresa Demo'),
                    ('campaign','/v1/operator/campaigns/a',original_campaign['name'],'Campaña de Concientización')]
        for kind,path,old,new in operations:
            p={'name':new,'expected_name':old,'idempotency_key':str(uuid4())}
            response=call('PATCH',path,body=p,role='platform_admin');assert response['name']==new
            assert call('PATCH',path,body=p,role='platform_admin')['replayed']
            call('PATCH',path,409,{**p,'name':'Otro'},role='platform_admin')
            call('PATCH',path,409,{**p,'idempotency_key':str(uuid4())},role='platform_admin')
            for role in ('approver','analyst','member','partner_admin','partner_manager','partner_analyst'):
                call('PATCH',path,403,p,role=role)
            global_call('PATCH',path,p,403)
        # Metadata rename is allowed for a campaign with history/deliveries.
        p={'name':'Revisión de acceso','expected_version':original_email['version'],'idempotency_key':str(uuid4())}
        response=call('PATCH',ctx['root'],body=p,role='campaign_manager')
        assert response['email']['email_id']==eid
        assert call('PATCH',ctx['root'],body=p,role='campaign_manager')['replayed']
        call('PATCH',ctx['root'],409,{**p,'idempotency_key':str(uuid4())},role='campaign_manager')
        call('PATCH',ctx['root'],404,p,role='platform_admin',org=ctx['org_b'])
        call('PATCH','/v1/operator/campaigns/b',404,{'name':'Intruso','expected_name':'x','idempotency_key':str(uuid4())},role='campaign_manager')
        call('PATCH',f'/v1/operator/organizations/{ctx["org_b"]}',404,{'name':'Intruso','expected_name':'x','idempotency_key':str(uuid4())},role='platform_admin')
        with psycopg.connect(target) as c:
            after=fixture.snapshot(c,tables)
            assert after==frozen,[t for t in tables if after[t]!=frozen[t]]
            receipts_after=[r[0] for r in c.execute('SELECT to_jsonb(r) FROM campaign_email_requests r')]
            assert len(receipts_after)==len(receipts_before)+1 and all(r in receipts_after for r in receipts_before)
            org=c.execute('SELECT to_jsonb(o) FROM organizations o WHERE id=%s',(ctx['org_a'],)).fetchone()[0]
            campaign=c.execute("SELECT to_jsonb(c) FROM campaigns c WHERE id='a'").fetchone()[0]
            email=c.execute('SELECT to_jsonb(e) FROM campaign_emails e WHERE id=%s',(eid,)).fetchone()[0]
            assert {k:v for k,v in org.items() if k!='name'}=={k:v for k,v in original_org.items() if k!='name'}
            assert {k:v for k,v in campaign.items() if k!='name'}=={k:v for k,v in original_campaign.items() if k!='name'}
            assert {k:v for k,v in email.items() if k not in {'name','version','updated_at'}}=={k:v for k,v in original_email.items() if k not in {'name','version','updated_at'}}
            assert email['version']==original_email['version']+1
            assert c.execute('SELECT count(*) FROM campaign_emails WHERE id=%s',(eid,)).fetchone()[0]==1
        metrics_after=call('GET','/v1/operator/campaigns/a/monitoring',role='analyst')['metrics']
        assert metrics_before['total']==metrics_after['total'] and metrics_before['legacy_unattributed']==metrics_after['legacy_unattributed']
        assert [(x['email_id'],x['metrics']) for x in metrics_before['emails']]==[(x['email_id'],x['metrics']) for x in metrics_after['emails']]
        selection_after=call('GET','/v1/operator/campaigns/a/execution-selection')
        assert selection_before['selection']==selection_after['selection'] and selection_before['usable']==selection_after['usable']
        for name,kind,identity in [('Empresa Demo','organization',str(ctx['org_a'])),('Campaña de Concientización','campaign','a'),('Revisión de acceso','email',eid)]:
            results=global_call('GET','/v1/operator/resources/search?scope=global&search='+__import__('urllib.parse',fromlist=['quote']).quote(name))
            assert any(r['kind']==kind and r['id']==identity for r in results['items'])
        detail=global_call('GET',f'/v1/operator/resources/emails/{eid}?scope=global')
        with psycopg.connect(target) as c:count=c.execute('SELECT count(*) FROM campaign_email_revisions WHERE email_id=%s',(eid,)).fetchone()[0]
        assert detail['metadata']['revision_count']==count
        # Exact historical preview is not a collective inbox; wrong parents stay 404.
        revision=ctx['r1']['revision_id']
        preview=call('GET',ctx['root']+'/revisions/'+revision+'/preview')
        assert preview['email']['email_id']==eid and preview['revision']['revision_id']==revision
        call('GET',ctx['root_b']+'/revisions/'+revision+'/preview',404)
        summary=global_call('GET','/v1/operator/resources/summary?scope=global')
        active=global_call('GET','/v1/operator/resources/campaigns?scope=global&state=active')
        assert summary['campaign_states']['active']==active['total']
        intakes=global_call('GET','/v1/operator/resources/pending?scope=global&kind=intake&limit=1')
        assert all(i['kind']=='intake' for i in intakes['items'])
        checks+=['B13_2_names_only_UUID_parents_classification_provenance_all_immutable_tables_preserved',
          'B13_2_rename_PG_HTTP_RLS_role_revocation_scope_conflicts_and_idempotency',
          'B13_2_approvals_recipients_revisions_hashes_schedules_deliveries_events_metrics_selection_preserved',
          'B13_2_real_B05_counts_exact_review_parent_mismatch_404_and_renamed_canonical_search',
          'B14_real_summary_click_filters_and_paged_intake_totals_match']


checks_module.run_b11=run
if __name__=='__main__':fixture.main()
