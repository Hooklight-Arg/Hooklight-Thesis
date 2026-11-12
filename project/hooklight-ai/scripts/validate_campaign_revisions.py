"""B05 bounded real PostgreSQL + HTTP contracts, provider fixtures only.

--apply-local installs only 036 and captures B04-accredited legacy content.
Temporary mode never starts a lifespan, worker, workflow or external transport.
"""
import argparse
from dataclasses import asdict
from concurrent.futures import ThreadPoolExecutor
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

MIGRATION='036_create_immutable_email_revisions.sql'
TABLES=('campaign_email_revisions','campaign_email_artifacts','campaign_revision_requests')


def snapshot(c,tables):
    result={}
    for table in tables:
        # Additive discriminator columns are schema, not changed legacy evidence.
        expression="to_jsonb(t)-'model_kind'-'artifact_id'" if table=='ai_campaign_drafts' else 'to_jsonb(t)'
        rows=c.execute(sql.SQL('SELECT ({})::text FROM {} t ORDER BY 1').format(sql.SQL(expression),sql.Identifier(table))).fetchall()
        result[table]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
    return result


def all_old_tables(c):
    return [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>ALL(%s) ORDER BY tablename",(list(TABLES)+['hooklight_schema_migrations'],)).fetchall()]


def capture(c):
    from app.campaign_revisions import capture_legacy_revisions
    campaigns=c.execute('SELECT DISTINCT organization_id,campaign_id FROM campaign_legacy_draft_links ORDER BY 1,2').fetchall()
    count,skipped=0,[]
    for organization,campaign in campaigns:
        c.execute('SET LOCAL ROLE hooklight_rls_runtime')
        c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(organization),))
        with c.cursor(row_factory=dict_row) as cur:
            result=capture_legacy_revisions(cur,campaign)
            count+=result['captured']
            skipped+=result['invalid_content_skipped']
        c.execute('RESET ROLE')
    return {'captured':count,'invalid_content_skipped':skipped}


def schema(c):
    rows=c.execute('SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)',(list(TABLES),)).fetchall()
    assert len(rows)==3 and all(r[1:]==(True,True) for r in rows)
    assert c.execute("SELECT rolbypassrls,rolinherit FROM pg_roles WHERE rolname='hooklight_rls_runtime'").fetchone()==(False,False)
    for table in TABLES:
        for action in ('UPDATE','DELETE'):
            assert not c.execute('SELECT has_table_privilege(%s,%s,%s)',('hooklight_rls_runtime',table,action)).fetchone()[0]
    assert c.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'hooklight_revision_%' AND prosecdef").fetchone()[0]==0
    assert c.execute("SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace AND relkind='v' AND NOT ('security_invoker=true'=ANY(COALESCE(reloptions,'{}')))").fetchone()[0]==0
    assert c.execute("SELECT count(*) FROM pg_constraint WHERE conrelid='campaign_deliveries'::regclass AND contype='u' AND pg_get_constraintdef(oid)='UNIQUE (draft_id)'").fetchone()[0]==1


def denied(c,statement,parameters,expected):
    c.execute('SAVEPOINT denied')
    try:
        c.execute(statement,parameters)
    except psycopg.Error as exc:
        c.execute('ROLLBACK TO SAVEPOINT denied')
        assert exc.sqlstate==expected,(exc.sqlstate,expected,str(exc))
    else:
        raise AssertionError('SQL unexpectedly allowed: '+statement)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--apply-local',action='store_true')
    parser.add_argument('--runtime-app',action='store_true',help='Use deployed /app instead of isolated source copy')
    parser.add_argument('--read-local',action='store_true',help='Read-only HTTP checks against the running LOCAL service')
    args=parser.parse_args()
    sys.path.insert(0,'/app' if args.runtime_app else str(args.root/'api'))
    from app.local_delivery_worker import local_delivery_worker_enabled
    assert not local_delivery_worker_enabled(),'Refuse effective delivery worker'
    source=os.environ['HOOKLIGHT_DATABASE_URL']
    config=conninfo_to_dict(source)
    migration=(args.root/'sql/schema'/MIGRATION).read_text(encoding='utf-8')
    checksum=hashlib.sha256(migration.encode()).hexdigest()
    if args.read_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        from app.auth import issue_access_token
        from app.auth_repository import Membership
        with psycopg.connect(source,row_factory=dict_row) as c:
            row=c.execute('''SELECT r.organization_id::text,r.campaign_id,r.email_id::text,r.id::text,
                u.id::text AS user_id,u.email,m.role,o.name
                FROM campaign_email_revisions r JOIN organizations o ON o.id=r.organization_id
                JOIN organization_memberships m ON m.is_active AND
                  (m.organization_id=r.organization_id OR m.role='platform_admin')
                JOIN app_users u ON u.id=m.user_id AND u.is_active
                WHERE m.role IN ('platform_admin','campaign_manager','approver') ORDER BY r.id LIMIT 1''').fetchone()
            assert row
            token=issue_access_token(Membership(row['user_id'],row['email'],row['organization_id'],row['name'],row['role'],False))
            base='http://127.0.0.1:8010'
            paths=['/health/ready','/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+row['email_id'],
                '/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+row['email_id']+'/revisions',
                '/v1/operator/campaigns/'+row['campaign_id']+'/emails/'+row['email_id']+'/revisions/'+row['id']]
            for path in paths:
                with urllib.request.urlopen(urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token}),timeout=10) as response:
                    assert response.status==200
                    body=json.load(response)
            from app.domain_contracts import Revision,document_hash
            assert document_hash('revision',Revision.model_validate(body['document']))==body['content_hash']
            stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',('schema/'+MIGRATION,)).fetchone()
            assert stored['sha256']==checksum
            assert c.execute("SELECT count(*) AS n FROM pg_database WHERE datname LIKE 'hooklight_qa_b05_%'").fetchone()['n']==0
        print(json.dumps({'running_local_http_reads':4,'migration_checksum':'ok','runtime_revision_hash':'ok',
            'worker_enabled':False,'temporary_b05_databases':0,'provider_calls':0,'writes':0}))
        return
    if args.apply_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute("SET LOCAL lock_timeout='5s'")
            tables=all_old_tables(c)
            for table in tables:
                c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            before=snapshot(c,tables)
            name='schema/'+MIGRATION
            stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            if stored:
                assert stored[0]==checksum,'Applied migration checksum mismatch'
            else:
                latest=c.execute("SELECT max(name) FROM hooklight_schema_migrations WHERE name LIKE 'schema/%'").fetchone()[0]
                assert latest=='schema/035_create_campaign_email_identities.sql',latest
                c.execute(migration)
                c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,checksum))
            schema(c)
            result=capture(c)
            captured=snapshot(c,TABLES)
            assert capture(c)['captured']==0
            assert snapshot(c,TABLES)==captured
            assert snapshot(c,tables)==before,'Historical evidence changed; rollback'
            missing=c.execute('''SELECT count(*) FROM campaign_legacy_draft_links l
                WHERE NOT EXISTS(SELECT 1 FROM campaign_email_revisions r WHERE r.email_id=l.email_id)''').fetchone()[0]
            orphan=c.execute('SELECT count(*) FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()[0]
        print(json.dumps({'migration':name,'sha256':checksum,'newly_applied':not bool(stored),
            'capture':result,'repeat_created':0,'mapped_without_snapshot':missing,'orphan_drafts_preserved':orphan,
            'old_tables_preserved':len(tables),'historical_snapshot_sha256':hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest(),
            'new_tables':captured,'rls_privileges':'ok'},ensure_ascii=False))
        return

    dbname='hooklight_qa_b05_'+uuid4().hex[:12]
    target=urlunsplit(urlsplit(source)._replace(path='/'+dbname))
    admin=make_conninfo(**{**config,'dbname':'postgres'})
    created=False
    checks=[]
    with psycopg.connect(source) as c:
        real_tables=all_old_tables(c)+[t for t in TABLES if c.execute('SELECT to_regclass(%s)',(t,)).fetchone()[0]]
        # Periodic workbook health is independent of these isolated mutations.
        real_tables=[t for t in real_tables if t!='simulation_workbook_sync']
        periodic_before=snapshot(c,['simulation_workbook_sync'])
        real_before=snapshot(c,real_tables)
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
            created=True
        org_a,org_b=uuid4(),uuid4()
        auth_a,auth_b=uuid4(),uuid4()
        p_a,p_b=uuid4(),uuid4()
        roles=('platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst')
        users={r:uuid4() for r in roles}
        draft_a,draft_closed,draft_live,unmapped=uuid4(),uuid4(),uuid4(),uuid4()
        historical_delivery=uuid4()
        with psycopg.connect(target) as c:
            for path in sorted((args.root/'sql/schema').glob('*.sql')):
                if path.name<MIGRATION:
                    if path.name.startswith('015_'):
                        c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                        for _ in range(2):
                            c.execute("""INSERT INTO ai_campaign_drafts(id,variant_number,scenario,subject,sender_name,sender_email,html_body,landing_html)
                                VALUES(%s,1,'Histórico','Sin contexto','Hooklight','qa@example.com','<p>Seguro</p>','<p>Seguro</p>')""",(uuid4(),))
                    c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root/'sql/views').glob('*.sql')):
                c.execute(path.read_text(encoding='utf-8'))
            for org in (org_a,org_b):
                c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Institución sintética','Education')",(org,))
            for role,user in users.items():
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(user,role+'@example.com'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(uuid4(),user,org_a,role))
            for org,authorization,participant in [(org_a,auth_a,p_a),(org_b,auth_b,p_b)]:
                c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                    authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,notes)
                    VALUES(%s,%s,'Ana','Pérez','Dirección','ana@example.com','simulacion_controlada_de_phishing',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days','Concientización preventiva')""",(authorization,org))
                c.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,operator_review_status)
                    VALUES(%s,%s,'Ana Pérez','Dirección','ana@example.com','{}','completed','approved')""",(authorization,org))
                c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,first_name,email,consent) VALUES(%s,%s,%s,'Ana',%s,true)",(participant,org,authorization,str(participant)+'@example.com'))
            for campaign,org,authorization in [('a',org_a,auth_a),('a2',org_a,auth_a),('closed',org_a,auth_a),('live',org_a,auth_a),('b',org_b,auth_b)]:
                c.execute("""INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,start_date,end_date)
                    VALUES(%s,'Campaña sintética',%s,%s,'draft',false,NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days')""",(campaign,org,authorization))
            c.execute("""UPDATE participants SET recipient_type='shared_mailbox',shared_mailbox_label='Mesa institucional',
                shared_mailbox_usage_scope='single_area',shared_mailbox_estimated_users=5 WHERE id=%s""",(p_a,))
            c.execute("UPDATE campaigns SET status='completed',end_date=NOW()-INTERVAL '1 day',results_closed_at=NOW()-INTERVAL '1 hour',results_close_at=NOW()-INTERVAL '1 hour',tracking_status='closed',start_date=NOW()-INTERVAL '5 days' WHERE id='closed'")
            c.execute("UPDATE campaigns SET execution_mode='local_live_test' WHERE id='live'")
            for draft,campaign in [(draft_a,'a'),(draft_closed,'closed'),(draft_live,'live')]:
                c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,scenario,subject,sender_name,sender_email,html_body,landing_html,approval_status,approved_by,approved_at)
                    VALUES(%s,%s,%s,%s,'Portal','Contenido histórico A','Hooklight','qa@example.com','<html>Histórico</html>','<html>Seguro</html>','approved','authority@example.com',NOW())""",(draft,org_a,campaign,p_a))
            c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,scenario,subject,sender_name,sender_email,html_body,landing_html)
                VALUES(%s,%s,'a',%s,'Ambiguo','Sin vínculo','Hooklight','qa@example.com','<html>Seguro</html>','<html>Seguro</html>')""",(unmapped,org_a,p_b))
            c.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,
                scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                VALUES(%s,%s,'closed',%s,%s,1,(CURRENT_DATE-2+'10:01:00'::time) AT TIME ZONE 'America/Argentina/Buenos_Aires',
                CURRENT_DATE-2,'10:01:00',601,'sent',NOW()-INTERVAL '2 days')""",(historical_delivery,org_a,p_a,draft_closed))
            for kind in ('sent','open','click'):
                c.execute("INSERT INTO events(user_id,campaign_id,event_type,delivery_id) VALUES(%s,'closed',%s,%s)",(p_a,kind,historical_delivery))
            from app.campaign_emails import bridge_legacy_drafts
            tables=all_old_tables(c)
            before=snapshot(c,tables)
            c.execute(migration)
            c.execute(migration)
            assert snapshot(c,tables)==before
            schema(c)
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            with c.cursor(row_factory=dict_row) as cur:
                for campaign in ('a','closed','live'):
                    bridge_legacy_drafts(cur,campaign)
            c.execute('RESET ROLE')
            tables=all_old_tables(c)
            before=snapshot(c,tables)
            assert capture(c)['captured']==3
            captured=snapshot(c,TABLES)
            assert capture(c)['captured']==0 and snapshot(c,TABLES)==captured
            assert snapshot(c,tables)==before
            assert c.execute('SELECT count(*) FROM ai_campaign_drafts WHERE organization_id IS NULL').fetchone()[0]==2
            assert c.execute('SELECT count(*) FROM campaign_legacy_draft_links WHERE legacy_draft_id=%s',(unmapped,)).fetchone()[0]==0
            legacy_id=c.execute('SELECT email_id FROM campaign_legacy_draft_links WHERE legacy_draft_id=%s',(draft_a,)).fetchone()[0]
            legacy_revision=c.execute('SELECT id,document FROM campaign_email_revisions WHERE email_id=%s',(legacy_id,)).fetchone()
            # Regression under B06: generation now requires an explicit frozen scope.
            recipient_migration=args.root/'sql/schema/037_create_email_recipient_sets.sql'
            if recipient_migration.exists():
                c.execute(recipient_migration.read_text(encoding='utf-8'))
        checks+=['ddl_twice_preserves_original_rows','force_rls_minimum_privileges_invoker_views','legacy_capture_repeatable_three_campaigns','two_orphans_and_ambiguous_untouched','delivery_draft_unique_preserved']
        os.environ.update(HOOKLIGHT_DATABASE_URL=target,HOOKLIGHT_AI_PROVIDER='none',HOOKLIGHT_EMAIL_REVISION_WRITES_ENABLED='true')
        from app.main import app
        from fastapi.testclient import TestClient
        from app.auth import AuthPrincipal,issue_access_token
        from app.auth_repository import Membership
        from app.rate_limit import _REQUESTS
        from app.domain_contracts import Revision,document_hash
        from app.campaign_generator import generate_campaign
        from app.operator_repository import persist_generated_variants
        from app.campaign_generator import generate_campaign_variants_from_row
        from app.models import InstitutionalParticipantRow
        from app.campaign_revisions import _request_for
        from app.operator_repository import load_campaign_monitoring
        from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf
        client=TestClient(app)
        history_actor=AuthPrincipal(str(users['campaign_manager']),'campaign_manager@example.com',str(org_a),'Synthetic','campaign_manager',False)
        monitor_before=load_campaign_monitoring(history_actor,'closed')
        report_before=asdict(load_campaign_final_report('closed',history_actor)); report_before.pop('generated_at')
        with psycopg.connect(target) as c:
            history_before=snapshot(c,('campaign_deliveries','events','live_test_send_guard','live_test_runs'))
        def headers(role='campaign_manager',org=org_a):
            return {'Authorization':'Bearer '+issue_access_token(Membership(str(users[role]),role+'@example.com',str(org),'Synthetic',role,False))}
        def call(method,path,status,body=None,role='campaign_manager'):
            response=client.request(method,path,json=body,headers=headers(role))
            assert response.status_code==status,(method,path,status,response.status_code,response.text)
            return response.json()
        def email(campaign='a',name='Recibo de sueldo disponible'):
            _REQUESTS.clear()
            identity=call('POST',f'/v1/operator/campaigns/{campaign}/emails',201,{'name':name,'scenario':name,'idempotency_key':str(uuid4())})['email']['email_id']
            call('PUT',f'/v1/operator/campaigns/{campaign}/emails/{identity}/recipients',200,
                {'expected_version':1,'idempotency_key':str(uuid4()),'participant_ids':[str(p_a)]})
            return identity
        e1,e2,e3=email(),email(name='Documento pendiente de firma'),email('a2')
        path='/v1/operator/campaigns/a/emails/'+e1+'/revisions'
        path2='/v1/operator/campaigns/a/emails/'+e2+'/revisions'
        counter=0
        def offline(request):
            nonlocal counter
            counter+=1
            result=generate_campaign(request,force_offline=True)
            result.subject=f'Recibo disponible {counter}'
            return result
        request={'idempotency_key':str(uuid4()),'expected_version':2}
        with patch('app.campaign_revisions.generate_campaign',side_effect=offline):
            before_calls=counter
            call('GET',path,200)
            call('GET','/v1/operator/campaigns/a/emails/'+e1,200)
            assert counter==before_calls
            r1=call('POST',path+'/generate',201,request)
            assert r1['document']['artifacts'][0]['recipient']['shared_mailbox_label']=='Mesa institucional'
            immutable=json.dumps(r1['document'],sort_keys=True)
            replay=call('POST',path+'/generate',201,request)
            assert replay['revision_id']==r1['revision_id'] and replay['replayed'] and counter==1
            call('POST',path2+'/generate',409,request)
            call('POST',path+'/generate',409,request,role='platform_admin')
            next_request={'idempotency_key':str(uuid4()),'expected_version':r1['email_version'],
                'parent_revision_id':r1['revision_id'],'parent_revision_hash':r1['content_hash']}
            r2=call('POST',path+'/generate',201,next_request)
            assert r1['document']['email_id']==r2['document']['email_id']==e1
            assert r1['document']['artifacts'][0]['content']['subject']!=r2['document']['artifacts'][0]['content']['subject']
            assert json.dumps(call('GET',path+'/'+r1['revision_id'],200)['document'],sort_keys=True)==immutable
            other=call('POST',path2+'/generate',201,{'idempotency_key':str(uuid4()),'expected_version':2})
            assert other['document']['number']==1 and other['document']['email_id']==e2
            call('GET',path2+'/'+r1['revision_id'],404)
            call('GET','/v1/operator/campaigns/a2/emails/'+e1+'/revisions',404)
            for role in roles:
                _REQUESTS.clear()
                status=200 if role in {'platform_admin','campaign_manager','approver'} else 403
                call('GET',path,status,role=role)
                if role not in {'platform_admin','campaign_manager'}:
                    call('POST',path+'/generate',403,next_request,role=role)
            assert client.get(path).status_code==401
            bpath='/v1/operator/campaigns/b/emails/'+e1+'/revisions'
            call('GET',bpath,404)
            with psycopg.connect(target) as c:
                c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users['campaign_manager'],))
            call('GET',path,401)
            with psycopg.connect(target) as c:
                c.execute('UPDATE organization_memberships SET is_active=true WHERE user_id=%s',(users['campaign_manager'],))
            _REQUESTS.clear()
            # Same operation concurrent: provider invoked exactly once.
            shared={'idempotency_key':str(uuid4()),'expected_version':r2['email_version'],
                'parent_revision_id':r2['revision_id'],'parent_revision_hash':r2['content_hash']}
            before_calls=counter
            with ThreadPoolExecutor(max_workers=2) as pool:
                duplicates=list(pool.map(lambda _:client.post(path+'/generate',json=shared,headers=headers()),range(2)))
            assert [r.status_code for r in duplicates]==[201,201]
            assert len({r.json()['revision_id'] for r in duplicates})==1 and counter==before_calls+1
            current=duplicates[0].json()
            competing=[{**shared,'idempotency_key':str(uuid4()),'expected_version':current['email_version'],
                'parent_revision_id':current['revision_id'],'parent_revision_hash':current['content_hash']} for _ in range(2)]
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses=list(pool.map(lambda b:client.post(path+'/generate',json=b,headers=headers()),competing))
            assert sorted(r.status_code for r in responses)==[201,409]
            current=next(r.json() for r in responses if r.status_code==201)
            for _ in range(29):
                _REQUESTS.clear()
                current=call('POST',path+'/generate',201,{'idempotency_key':str(uuid4()),'expected_version':current['email_version'],
                    'parent_revision_id':current['revision_id'],'parent_revision_hash':current['content_hash']})
            assert current['document']['number']==33
        checks+=['create_reads_no_provider','r1_r2_same_email_previous_bytes_recoverable','independent_email_and_campaign_history',
            'durable_replay_request_and_actor_hash','eight_roles_auth_revocation','concurrent_same_key_one_generation',
            'concurrent_different_keys_one_winner_stale_conflict','33_revisions_without_legacy_slots']
        checks+=['shared_mailbox_identity_label_preserved_generation_and_capture']
        _REQUESTS.clear()
        edited=json.loads(json.dumps(current['document']['artifacts']))
        edited[0]['content']['subject']='Recibo corregido manualmente'
        edit_request={'idempotency_key':str(uuid4()),'expected_version':current['email_version'],
            'parent_revision_id':current['revision_id'],'parent_revision_hash':current['content_hash'],'replacement_artifacts':edited}
        manual=call('POST',path+'/edit',201,edit_request)
        assert manual['document']['number']==34 and manual['document']['origin']=='manual' and manual['review']=='unreviewed'
        assert manual['document']['artifacts'][0]['artifact_id']!=edited[0]['artifact_id']
        assert document_hash('revision',Revision.model_validate(manual['document']))==manual['content_hash']
        edited[0]['content']['subject']='Ingrese su password'
        call('POST',path+'/edit',422,{**edit_request,'idempotency_key':str(uuid4()),'expected_version':manual['email_version'],
            'parent_revision_id':manual['revision_id'],'parent_revision_hash':manual['content_hash'],'replacement_artifacts':edited})
        checks+=['manual_append_server_artifact_identity','effective_hash_matches_B01','unsafe_manual_content_rejected','new_revision_unreviewed_unselected_no_delivery']
        # Provider fixture runs the real generator normalization; no network.
        from app.campaign_generator import _fallback_campaign
        class ProviderFixture:
            def generate_json(self,prompt):
                fixture_request=_request_for(row_for_provider,{'scenario':'Prueba provider'})
                return _fallback_campaign(fixture_request,[],mode='offline_fallback').model_dump(exclude={'generation_mode','validation_warnings'})
        from app.operator_repository import _organization_cursor,_generation_rows
        with _organization_cursor(history_actor) as cur:
            row_for_provider=_generation_rows(cur,'a')[0]
        os.environ['HOOKLIGHT_AI_PROVIDER']='groq'
        os.environ['HOOKLIGHT_AI_MODEL']='synthetic-provider-model'
        _REQUESTS.clear()
        with patch('app.campaign_generator.get_ai_provider',return_value=ProviderFixture()):
            provider_revision=call('POST',path+'/generate',201,{'idempotency_key':str(uuid4()),'expected_version':manual['email_version'],
                'parent_revision_id':manual['revision_id'],'parent_revision_hash':manual['content_hash']})
        assert provider_revision['document']['origin']=='ai_provider' and provider_revision['document']['model']=='synthetic-provider-model'
        from app.ai_provider import AIProviderError
        with patch('app.campaign_generator.get_ai_provider',side_effect=AIProviderError('fixture')):
            fallback_revision=call('POST',path+'/generate',201,{'idempotency_key':str(uuid4()),'expected_version':provider_revision['email_version'],
                'parent_revision_id':provider_revision['revision_id'],'parent_revision_hash':provider_revision['content_hash']})
        assert fallback_revision['document']['origin']=='offline_fallback' and fallback_revision['document']['provider'] is None
        os.environ['HOOKLIGHT_AI_PROVIDER']='none'
        checks+=['provider_model_fixture_and_normalized_error_fallback']
        with psycopg.connect(target) as c:
            assert c.execute("SELECT count(*) FROM campaign_email_revisions WHERE email_id=%s",(e1,)).fetchone()[0]==36
            assert c.execute('SELECT document FROM campaign_email_revisions WHERE id=%s',(legacy_revision[0],)).fetchone()[0]==legacy_revision[1]
            assert c.execute('SELECT count(*) FROM campaign_legacy_draft_links WHERE email_id=%s',(e1,)).fetchone()[0]==0
            assert c.execute("SELECT count(*) FROM ai_campaign_drafts WHERE model_kind='domain_v1' AND (variant_number IS NOT NULL OR approval_status<>'draft' OR approved_by IS NOT NULL)").fetchone()[0]==0
            draft_new=c.execute('SELECT id FROM ai_campaign_drafts WHERE artifact_id=%s',(manual['document']['artifacts'][0]['artifact_id'],)).fetchone()[0]
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_b),))
            assert c.execute('SELECT count(*) FROM campaign_email_revisions WHERE email_id=%s',(e1,)).fetchone()[0]==0
            candidate={**manual['document'],'revision_id':str(uuid4()),'number':37}
            insert='''INSERT INTO campaign_email_revisions(id,organization_id,campaign_id,email_id,number,content_hash,document,origin)
                VALUES(%s,%s,%s,%s,%s,%s,%s::jsonb,'manual')'''
            params=(candidate['revision_id'],org_a,'a',e1,37,document_hash('revision',Revision.model_validate(candidate)),json.dumps(candidate))
            denied(c,insert,params,'42501')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org_a),))
            mismatched={**candidate,'campaign_id':'a2','email_id':e3,'number':1}
            scoped_insert='''INSERT INTO campaign_email_revisions(id,organization_id,campaign_id,email_id,number,content_hash,document,origin,parent_revision_id,parent_revision_hash)
                VALUES(%s,%s,'a2',%s,1,%s,%s::jsonb,'manual',%s,%s)'''
            denied(c,scoped_insert,(mismatched['revision_id'],org_a,e3,document_hash('revision',Revision.model_validate(mismatched)),
                json.dumps(mismatched),manual['revision_id'],manual['content_hash']),'23503')
            c.execute('SAVEPOINT incomplete')
            c.execute(insert,params)
            denied(c,'SET CONSTRAINTS revision_manifest_complete IMMEDIATE',(),'23514')
            c.execute('ROLLBACK TO SAVEPOINT incomplete')
            denied(c,'UPDATE campaign_email_revisions SET origin=%s WHERE id=%s',('manual',manual['revision_id']),'42501')
            denied(c,'DELETE FROM campaign_email_artifacts WHERE revision_id=%s',(manual['revision_id'],),'42501')
            denied(c,'UPDATE ai_campaign_drafts SET subject=%s WHERE id=%s',('Overwritten',draft_new),'23514')
            c.execute('RESET ROLE')
            denied(c,'UPDATE campaign_email_revisions SET content_hash=%s WHERE id=%s',('a'*64,manual['revision_id']),'23514')
            denied(c,'DELETE FROM campaign_revision_requests WHERE revision_id=%s',(manual['revision_id'],),'23514')
        call('PATCH','/v1/operator/drafts/'+str(draft_new),409,{'subject':'Cambio legacy','notes':'B05 proof'})
        call('POST','/v1/operator/campaigns/a/drafts/review',409,{'draft_ids':[str(draft_new)],'action':'approved','notes':'B05 proof'},role='approver')
        checks+=['rls_cross_org_read_denied','immutable_db_runtime_and_owner','domain_draft_bridge_no_legacy_mutation_or_approval']
        checks+=['rls_cross_org_insert_denied','parent_revision_cross_campaign_fk_denied','incomplete_manifest_commit_denied']
        os.environ['HOOKLIGHT_EMAIL_REVISION_WRITES_ENABLED']='false'
        call('POST',path+'/generate',404,{'idempotency_key':str(uuid4()),'expected_version':manual['email_version']})
        call('GET',path,200)
        call('GET',path+'/'+r1['revision_id'],200)
        os.environ['HOOKLIGHT_EMAIL_REVISION_WRITES_ENABLED']='true'
        checks+=['logical_rollback_keeps_history_readable']
        # Legacy writer uses the new partial index and original UUIDv5 slots.
        actor=AuthPrincipal(str(users['campaign_manager']),'campaign_manager@example.com',str(org_a),'Synthetic','campaign_manager',False)
        from app.operator_repository import _organization_cursor,_generation_rows
        with _organization_cursor(actor) as cur:
            row=_generation_rows(cur,'a2')[0]
        values={k:v for k,v in row.items() if k!='participant_id'}
        values['campaign_goal']=values.get('campaign_goal') or 'Concientización preventiva'
        values['difficulty']=values.get('difficulty') or 'media'
        variants=generate_campaign_variants_from_row(InstitutionalParticipantRow(**values),force_offline=True)
        # Explicit identity deliberately blocks legacy writer, preserving B04.
        try:
            persist_generated_variants(actor,'a2',[(str(p_a),variants)])
        except Exception as exc:
            assert getattr(exc,'status_code',None)==409
        else:
            raise AssertionError('legacy route bypass')
        with psycopg.connect(target) as c:
            c.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active) VALUES('legacy-writer','Legacy writer',%s,%s,'draft',false)",(org_a,auth_a))
        values['campaign_id']='legacy-writer'
        variants=generate_campaign_variants_from_row(InstitutionalParticipantRow(**values),force_offline=True)
        first=persist_generated_variants(actor,'legacy-writer',[(str(p_a),variants)])
        second=persist_generated_variants(actor,'legacy-writer',[(str(p_a),variants)])
        assert first['persisted']==second['persisted']==4
        checks+=['legacy_writer_partial_conflict_uuidv5_twice','explicit_email_legacy_generation_rejected']
        with psycopg.connect(target) as c:
            assert snapshot(c,('campaign_deliveries','events','live_test_send_guard','live_test_runs'))==history_before
            schema(c)
        assert load_campaign_monitoring(history_actor,'closed')==monitor_before
        report_after=asdict(load_campaign_final_report('closed',history_actor)); report_after.pop('generated_at')
        assert report_before==report_after
        assert build_campaign_final_report_pdf(load_campaign_final_report('closed',history_actor)).startswith(b'%PDF-')
        checks+=['historical_delivery_events_guards_unchanged','monitoring_final_report_data_and_pdf_compatible']
        with psycopg.connect(source) as c:
            real_after=snapshot(c,real_tables)
            changed=[t for t in real_tables if real_after[t]!=real_before[t]]
            assert not changed,('Real LOCAL data changed during isolated validation',changed)
            periodic_after=snapshot(c,['simulation_workbook_sync'])
        print(json.dumps({'database':dbname,'checks':checks,'passed':len(checks),'real_local_tables_preserved':len(real_tables),
            'periodic_table_before':periodic_before,'periodic_table_after':periodic_after,'external_calls':0,'deliveries_created':0},ensure_ascii=False))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))
            print('temporary_database_removed=ok')


if __name__=='__main__':
    main()
