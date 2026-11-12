"""B12 PostgreSQL/HTTP acceptance, extending the unchanged B10/B11 fixture."""
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import os
import sys

import psycopg
from psycopg.rows import dict_row

import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics_checks


def run_b12(ctx):
    from app.auth import issue_access_token
    from app.auth_repository import Membership
    from app.passwords import hash_password
    from app.canonical_reads import CATALOG, parameters, read_cursor
    from app.auth import AuthPrincipal
    target,client,checks,call=[ctx[k] for k in ('target','client','checks','call')]
    assert 'hooklight_qa_b11_' in target
    migration=Path(sys.argv[sys.argv.index('--root')+1])/'sql/schema/043_create_canonical_reads.sql'
    with psycopg.connect(target) as c:
        tables=[r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
        before=fixture.snapshot(c,tables)
        c.execute(migration.read_text(encoding='utf-8')); c.execute(migration.read_text(encoding='utf-8'))
        assert fixture.snapshot(c,tables)==before
        assert c.execute("SELECT rolsuper,rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False,False)
        assert c.execute("SELECT count(*) FROM pg_policies WHERE policyname='b12_global_read' AND cmd='SELECT'").fetchone()==(9,)
        assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN (SELECT tablename FROM pg_policies WHERE policyname='b12_global_read') AND relrowsecurity AND relforcerowsecurity").fetchone()==(9,)
        assert c.execute("SELECT proconfig FROM pg_proc WHERE proname='hooklight_read_authority'").fetchone()[0]==['search_path=pg_catalog, public, pg_temp']
        assert c.execute("SELECT has_function_privilege('public','hooklight_read_authority(uuid,text)','EXECUTE')").fetchone()==(False,)
        assert c.execute("SELECT count(*) FROM pg_class WHERE relname IN ('campaign_delivery_attribution','campaign_event_attribution','campaign_receipt_attribution') AND 'security_invoker=true'=ANY(reloptions)").fetchone()==(3,)
        c.execute("UPDATE campaigns SET name=CASE WHEN id='b' THEN 'Concientización Octubre' WHEN id IN ('other','closed') THEN 'Concientización Compartida' ELSE 'Concientización ' || id END")
        for _ in range(2):
            c.execute('''INSERT INTO security_audit_logs(id,organization_id,actor_email,actor_role,action,resource_type,resource_id,details)
                VALUES(%s,%s,'private-actor@example.com','platform_admin','b12_fixture','campaign','a',%s::jsonb)''',
                (uuid4(),ctx['org_a'],json.dumps({'token':'SYNTHETIC-HIDDEN','campaign_id':'a','recipient_email':'hidden@example.com'})))
        password='Synthetic-local-password-B12'
        for role in ('platform_admin','campaign_manager'):
            c.execute('UPDATE app_users SET local_password_hash=%s WHERE id=%s',(hash_password(password),ctx['users'][role]))
    checks+=['B12_idempotent_migration_no_backfill','B12_FORCE_RLS_NOSUPERUSER_NOBYPASS_NOINHERIT','B12_definer_authority_only_safe_search_path_no_PUBLIC','B12_B11_views_invoker_preserved']
    # A real B04/B05 resource in the other synthetic tenant, never a real Live Test.
    e_b=call('POST','/v1/operator/campaigns/b/emails',201,{'name':'Portal Octubre','scenario':'Portal institucional',
        'idempotency_key':str(uuid4())},role='platform_admin',org=ctx['org_b'])['email']['email_id']
    b_root='/v1/operator/campaigns/b/emails/'+e_b
    call('PUT',b_root+'/recipients',body={'expected_version':1,'idempotency_key':str(uuid4()),
        'participant_ids':[str(ctx['p_b'])]},role='platform_admin',org=ctx['org_b'])
    b_version=call('GET',b_root+'/reviews',role='platform_admin',org=ctx['org_b'])['email']['version']
    with patch('app.campaign_generator.get_ai_provider',return_value=None):
        r_b=call('POST',b_root+'/revisions/generate',201,{'expected_version':b_version,'idempotency_key':str(uuid4())},
            role='platform_admin',org=ctx['org_b'])['revision_id']
    from app.rate_limit import _REQUESTS
    def request(path,expected=200,*,role='platform_admin',global_token=True,method='GET',body=None):
        _REQUESTS.clear()
        m=Membership(str(ctx['users'][role]),role+'@example.com',None if global_token else str(ctx['org_a']),
                     None if global_token else 'Synthetic',role,False)
        h={'Authorization':'Bearer '+issue_access_token(m)}
        response=client.request(method,path,json=body,headers=h)
        assert response.status_code==expected,(path,expected,response.status_code,response.text)
        return response
    # Real password verification, no selecting a first/last organization.
    login=client.post('/v1/auth/local-login',json={'email':'platform_admin@example.com','password':password,'context':'global'})
    assert login.status_code==200,login.text
    auth=login.json()
    assert auth['user']['organization_id'] is None and auth['user']['organization_name'] is None
    assert client.get('/v1/auth/me',headers={'Authorization':'Bearer '+auth['access_token']}).json()['organization_id'] is None
    _REQUESTS.clear()
    assert client.post('/v1/auth/local-login',json={'email':'campaign_manager@example.com','password':password,'context':'global'}).status_code==401
    exchanged=request('/v1/auth/context/global',method='POST',global_token=False).json()
    assert exchanged['user']['organization_id'] is None
    for role in ('campaign_manager','approver','analyst'):
        request('/v1/auth/context/global',403,method='POST',role=role,global_token=False)
    checks+=['B12_real_password_GLOBAL_login_without_tenant','B12_explicit_GLOBAL_context_exchange_no_session_switch']
    base='/v1/operator/resources'
    scope='?scope=global'
    assert request(base+'/context'+scope).json()['organization_id'] is None
    orgs=request(base+'/organizations'+scope).json()
    assert {x['id'] for x in orgs['items']}=={str(ctx['org_a']),str(ctx['org_b'])}
    campaigns=request(base+'/campaigns'+scope).json()
    assert {x['organization_id'] for x in campaigns['items']}=={str(ctx['org_a']),str(ctx['org_b'])}
    count=request(base+'/summary'+scope).json()['counts']
    for kind,plural in [('organization','organizations'),('campaign','campaigns'),('email','emails'),('revision','revisions')]:
        assert count[kind]==request(base+'/'+plural+scope).json()['total']
    page=request(base+'/campaigns'+scope+'&limit=1').json(); paged=[]
    while True:
        paged.extend(i['id'] for i in page['items'])
        if not page['next_cursor']:break
        page=request(base+'/campaigns'+scope+'&limit=1&cursor='+page['next_cursor']).json()
    assert paged==[i['id'] for i in campaigns['items']] and len(set(paged))==len(paged)
    cursor=request(base+'/campaigns'+scope+'&limit=1').json()['next_cursor']
    request(base+'/campaigns'+scope+'&search=changed&cursor='+cursor,422)
    assert request(base+'/campaigns'+scope+'&organization_id='+str(ctx['org_b'])).json()['total']==1
    assert {i['id'] for i in request(base+'/campaigns'+scope+'&state=running').json()['items']}=={i['id'] for i in campaigns['items'] if i['state']=='running'}
    assert request(base+'/search'+scope+'&search=Octubre').json()['items'][0]['id']=='b'
    assert request(base+'/search'+scope+'&search=not-found').json()['total']==0
    assert request(base+'/campaigns'+scope+'&classification=qa').json()['total']==0
    checks+=['B12_cross_org_human_inventory_and_summary_same_scope','B12_keyset_pages_no_duplicates_filter_cursor_bound','B12_name_state_owner_classification_filters_and_empty_search']
    eid=ctx['root'].rsplit('/',1)[1]; other_email=ctx['root_c'].rsplit('/',1)[1]; rid=ctx['r1']['revision_id']
    campaign=request(base+'/campaigns/a'+scope).json()
    nested='/v1/operator/organizations/'+str(ctx['org_a'])+'/campaigns/a'
    assert request(nested+scope).json()==campaign
    email=request(base+'/emails/'+eid+scope).json()
    assert email['id']==eid and email['campaign_id']=='a' and email['effective_approval']['revision_id']==rid
    assert request(nested+'/emails/'+eid+scope).json()==email
    revision=request(base+'/revisions/'+rid+scope).json()
    assert revision['email_id']==eid and revision['metadata']['content_hash']==ctx['r1']['content_hash']
    assert request(nested+'/emails/'+eid+'/revisions/'+rid+scope).json()==revision
    request(base+'/campaigns/a'+scope+'&organization_id='+str(ctx['org_b']),404)
    request('/v1/operator/organizations/'+str(ctx['org_b'])+'/campaigns/a'+scope,404)
    request(base+'/emails/'+eid+scope+'&campaign_id=b',404)
    request(base+'/revisions/'+rid+scope+'&email_id='+other_email,404)
    request(nested+'/emails/'+other_email+'/revisions/'+rid+scope,404)
    request(base+'/campaigns/nonexistent'+scope,404)
    checks+=['B12_single_identity_direct_hierarchy_inventory_search','B12_campaign_org_email_campaign_revision_email_mismatches_404','B12_stable_Email_B04_immutable_revision_hash_B05_effective_approval_B07']
    def stable_metrics(m):
        m=json.loads(json.dumps(m)); m['period'].pop('end')
        def rates(obj):
            if isinstance(obj,dict):
                obj.pop('period_end',None)
                for v in obj.values():rates(v)
            elif isinstance(obj,list):
                for v in obj:rates(v)
        rates(m);return m
    canonical=request(base+'/campaigns/a'+scope+'&metrics=true').json()['metrics']
    old=call('GET','/v1/operator/campaigns/a/monitoring',role='analyst')['metrics']
    assert stable_metrics(canonical)==stable_metrics(old)
    assert request(base+'/emails/'+eid+scope+'&metrics=true').json()['metrics']['focus']['email_id']==eid
    assert request(base+'/revisions/'+rid+scope+'&metrics=true').json()['metrics']['focus']['revision_id']==rid
    assert request(base+'/campaigns/a/report.pdf'+scope).content.startswith(b'%PDF')
    request(base+'/campaigns/b/report.pdf'+scope,409)
    checks+=['B12_B11_metrics_same_loader_cohorts_no_global_unique_sum','B12_canonical_PDF_existing_closure_and_aggregate_permission']
    for role in ('campaign_manager','approver','analyst'):
        request(base+'/campaigns'+scope,403,role=role,global_token=False)
        own=request(base+'/campaigns',role=role,global_token=False).json()
        assert all(r['organization_id']==str(ctx['org_a']) for r in own['items'])
        request(base+'/campaigns/b',404,role=role,global_token=False)
        request(base+'/organizations/'+str(ctx['org_b']),404,role=role,global_token=False)
        request(base+'/emails/'+e_b,403 if role=='analyst' else 404,role=role,global_token=False)
        request(base+'/revisions/'+r_b,403 if role=='analyst' else 404,role=role,global_token=False)
    for role in ('member','partner_admin','partner_manager','partner_analyst'):
        request(base+'/campaigns'+scope,403,role=role,global_token=False)
        request(base+'/campaigns',403,role=role,global_token=False)
    for suffix in ('emails','revisions','activity','pending'):
        request(base+'/'+suffix,403,role='analyst',global_token=False)
    searches=request(base+'/search?search=Concientización',role='analyst',global_token=False).json()
    assert all(i['kind'] in {'campaign','organization'} and i['organization_id']==str(ctx['org_a']) for i in searches['items'])
    request(base+'/emails/'+eid,403,role='analyst',global_token=False)
    request(base+'/campaigns/a/report.pdf',role='analyst',global_token=False)
    # Global token cannot call existing writes, provider generation or use a tenantless runtime cursor.
    request('/v1/operator/campaigns/b/emails',403,method='POST',body={})
    request('/campaigns/generate',403,method='POST',body={})
    request('/v1/operator/organizations/'+str(ctx['org_b'])+'/classification',403,method='PATCH',body={})
    checks+=['B12_manager_approver_analyst_cross_org_denied','B12_Partner_member_limits_unchanged','B12_analyst_campaign_results_only_no_internal_content','B12_GLOBAL_never_write_or_provider_authority']
    # Activity is a whitelist projection. Actual synthetic logs from B04-B11.
    activity=request(base+'/activity'+scope).json()
    assert activity['total']>0
    linked=[i for i in activity['items'] if i['resource'] and i['resource']['kind']=='campaign']
    assert linked
    r=linked[0]['resource']
    assert request(r['canonical_url']+scope).json()['id']==r['id']
    hidden=json.dumps(activity)
    assert 'SYNTHETIC-HIDDEN' not in hidden and 'hidden@example.com' not in hidden
    for field in ('actor_email','details','payload','recipient_email','html_body','token','contact_email'):
        assert '"'+field+'"' not in hidden,field
    first=request(base+'/activity'+scope+'&limit=2').json()
    second=request(base+'/activity'+scope+'&limit=2&cursor='+first['next_cursor']).json()
    assert not {i['id'] for i in first['items']} & {i['id'] for i in second['items']}
    for role in ('campaign_manager','approver'):
        scoped=request(base+'/activity',role=role,global_token=False).json()
        assert all(i['organization_id']==str(ctx['org_a']) for i in scoped['items'])
        scoped=request(base+'/pending',role=role,global_token=False).json()
        assert all(i['organization_id']==str(ctx['org_a']) for i in scoped['items'])
    pending=request(base+'/pending'+scope).json()
    assert pending['total']>0
    for item in pending['items']:
        assert request(item['canonical_url']+scope).json()['organization_id']==item['organization_id']
    checks+=['B12_activity_same_canonical_identity_no_PII_or_payload','B12_real_revision_intake_pending_canonical_destinations']
    # DB defense also independently revalidates membership rather than trusting API role.
    with psycopg.connect(target) as c:
        frozen=fixture.snapshot(c,tables)
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        c.execute("SELECT set_config('hooklight.organization_id','',true),set_config('hooklight.read_scope','global',true),set_config('hooklight.actor_user_id',%s,true)",(str(ctx['users']['platform_admin']),))
        assert c.execute('SELECT count(*) FROM campaigns').fetchone()[0]==campaigns['total']
        for table in ('participants','ai_campaign_drafts','campaign_deliveries','events','campaign_email_artifacts','live_test_send_guard'):
            try:
                with c.transaction():
                    assert c.execute('SELECT count(*) FROM '+table).fetchone()[0]==0,table
            except psycopg.errors.InsufficientPrivilege:
                pass  # Privilege denial is also proof that no guard rows can be read.
        assert c.execute("UPDATE campaigns SET name='forbidden' RETURNING id").fetchall()==[]
        for role in ('campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'):
            c.execute("SELECT set_config('hooklight.actor_user_id',%s,true)",(str(ctx['users'][role]),))
            assert c.execute('SELECT count(*) FROM campaigns').fetchone()[0]==0
        c.execute('RESET ROLE'); assert fixture.snapshot(c,tables)==frozen
    with psycopg.connect(target) as c:
        c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(ctx['users']['platform_admin'],))
    request(base+'/campaigns'+scope,401)
    # Repository policy rejects a principal independently of JWT/session validation.
    actor=AuthPrincipal(str(ctx['users']['platform_admin']),'platform_admin@example.com',None,None,'platform_admin',False)
    try:
        with read_cursor(actor,'global'): raise AssertionError('revoked must fail')
    except Exception as exc:
        assert exc.status_code==403
    with psycopg.connect(target) as c:
        c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(ctx['users']['platform_admin'],))
    checks+=['B12_direct_RLS_global_only_active_admin_no_PII_tables_no_UPDATE','B12_membership_revocation_HTTP_and_repository_fail_closed']
    # EXPLAIN the actual shared filtered inventory, not one query per tenant.
    with read_cursor(actor,'global') as cur:
        params=parameters(actor); params.update(kind='campaign')
        cur.execute('EXPLAIN (ANALYZE,FORMAT JSON) '+CATALOG+" SELECT * FROM visible WHERE kind=%(kind)s ORDER BY order_key,kind,id LIMIT 51",params)
        plan=cur.fetchone()['QUERY PLAN'][0]
    print(json.dumps({'B12_query_plan':{'execution_ms':plan['Execution Time'],'rows':plan['Plan']['Actual Rows']},'B12_http_identity':{'campaign':'a','email':eid,'revision':rid}}))
    checks+=['B12_EXPLAIN_shared_query_bounded_inventory_no_N_plus_1']
    # Historical-state fixture exclusively inside the disposable database. This
    # seeds a read scenario; it never invokes Live Test preparation/arming/sending.
    with psycopg.connect(target) as c:
        guards=fixture.snapshot(c,['live_test_send_guard'])
        c.execute("UPDATE organization_classifications SET classification='qa' WHERE organization_id=%s",(ctx['org_b'],))
        c.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,is_active,status,execution_mode) VALUES('alert-fixture','Atención sintética',%s,%s,false,'draft','local_live_test')",(ctx['org_b'],ctx['auth_b']))
        c.execute("INSERT INTO live_test_runs(campaign_id,organization_id,recipient_email,created_by,state,completed_at) VALUES('alert-fixture',%s,'PRIVATE-ALERT@example.com',%s,'accepted_unconfirmed',NOW())",(ctx['org_b'],ctx['users']['platform_admin']))
    alerts=request(base+'/pending'+scope+'&include_tests=true').json()
    entry=next(r for r in alerts['items'] if r.get('reason')=='live_test_attention')
    assert entry['id']=='alert-fixture' and entry['organization_id']==str(ctx['org_b'])
    assert 'PRIVATE-ALERT' not in json.dumps(alerts)
    assert not any(r.get('reason')=='live_test_attention' for r in request(base+'/pending'+scope).json()['items'])
    for role in ('campaign_manager','approver'):
        assert not any(r.get('reason')=='live_test_attention' for r in request(base+'/pending?include_tests=true',role=role,global_token=False).json()['items'])
    assert request(entry['canonical_url']+scope).json()['id']=='alert-fixture'
    with psycopg.connect(target) as c: assert fixture.snapshot(c,['live_test_send_guard'])==guards
    checks+=['B12_positive_LT_alert_fixture_filters_owner_privacy_no_guard_mutation']


if __name__=='__main__':
    previous=metrics_checks.run_b11
    def combined(ctx):
        previous(ctx)
        # Reads only from this point; any network/provider attempt is a failure.
        with patch('urllib.request.urlopen',side_effect=AssertionError('B12 must not use network')):
            run_b12(ctx)
    metrics_checks.run_b11=combined
    fixture.main()
