"""Real PostgreSQL validation on an empty schema clone; no live business writes.

Run inside the LOCAL API container with --schema and --migration. Code must be
on PYTHONPATH. The temporary database is removed even if an assertion fails.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from psycopg.rows import dict_row


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--schema',type=Path,required=True)
    parser.add_argument('--migration',type=Path,required=True)
    args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    original=os.environ['HOOKLIGHT_DATABASE_URL']
    config=conninfo_to_dict(original)
    name='hooklight_qa_maintenance_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'})
    target=make_conninfo(**{**config,'dbname':name})
    created=False
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)));created=True
        with psycopg.connect(target) as c:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines()
                if not line.startswith(('\\restrict ','\\unrestrict ')))
            c.execute(schema)
            c.execute('SET search_path=public')
            migration=args.migration.read_text(encoding='utf-8-sig')
            c.execute(migration);c.execute(migration)
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        os.environ['HOOKLIGHT_ENVIRONMENT']='local'
        os.environ['HOOKLIGHT_MODE']='local_safe'
        os.environ['HOOKLIGHT_EMAIL_TRANSPORT']='mailpit'
        os.environ['HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED']='true'
        from app import scheduled_maintenance as jobs
        from app import maintenance_notifications as mail
        from app.campaign_emails import bridge_legacy_drafts
        from app.campaign_revisions import capture_legacy_revisions
        from app.campaign_recipients import capture_legacy_recipients
        from app.campaign_schedule_repository import next_authority_notification,claim_authority_notification
        from app.authority_notifications import context_hash,process_one
        now=datetime.now(timezone.utc).replace(microsecond=0)
        from app.campaign_scheduler import LOCAL_TIMEZONE
        org,protected,auth,protected_auth,uid=[uuid4() for _ in range(5)]
        people=[]
        with psycopg.connect(target,row_factory=dict_row) as c:
            c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Cooperativa Vencida','Educación'),(%s,'Cooperativa Activa','Educación')",(org,protected))
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'maintenance-test','operator@example.org','Operadora')",(uid,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(uuid4(),uid,org))
            for oid,aid in [(org,auth),(protected,protected_auth)]:
                c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                    authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date,data_retention_days)
                    VALUES(%s,%s,'Directora','Institucional','Dirección','authority@example.org',
                    'simulacion_controlada_de_phishing',%s,%s,10)""",(aid,oid,now-timedelta(days=300),now-timedelta(days=5)))
                campaign='expired-'+str(oid)
                c.execute("""INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,tracking_status,results_closed_at,execution_mode,start_date,end_date)
                    VALUES(%s,'Campaña vencida',%s,%s,'completed',false,'closed',%s,'local_safe',%s,%s)""",(campaign,oid,aid,now-timedelta(days=10),now-timedelta(days=30),now-timedelta(days=10)))
                c.execute("INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload) VALUES(%s,%s,'Directora','Dirección','authority@example.org','{}')",(aid,oid))
                pids=[]
                for i in range(2):
                    pid,draft,delivery=[uuid4() for _ in range(3)]
                    email=f'private.{pid.hex}@example.org'
                    first='Ana'+str(i)
                    last='Apellido'+str(i)
                    full=first+' '+last
                    pids.append(pid)
                    people.append((oid,pid,email,full))
                    c.execute("""INSERT INTO participants(id,organization_id,intake_submission_id,name,first_name,last_name,email,consent,area,role,age_range)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,true,%s,'Analista','26-35')""",(pid,oid,aid,full,first,last,email,'Área '+str(i)))
                    c.execute("""INSERT INTO ai_campaign_drafts(id,organization_id,campaign_id,participant_id,scenario,subject,sender_name,sender_email,html_body,landing_html,variant_number)
                        VALUES(%s,%s,%s,%s,'Formación',%s,'Equipo','no-reply@example.org',%s,'<p>Formación</p>',1)""",
                        (draft,oid,campaign,pid,'Hola '+full,'<p>Hola '+full+' '+email+'</p>'))
                    sent=now-timedelta(days=11)+timedelta(minutes=i)
                    local=sent.astimezone(LOCAL_TIMEZONE)
                    c.execute("""INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,draft_id,sequence_number,scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                        VALUES(%s,%s,%s,%s,%s,1,%s,%s,%s,%s,'sent',%s)""",(delivery,oid,campaign,pid,draft,sent,local.date(),local.time(),local.hour*60+local.minute,sent))
                    for event in (['sent','open','open','click'] if i==0 else ['sent','click']):
                        c.execute('INSERT INTO events(delivery_id,user_id,campaign_id,event_type,event_time) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(delivery,pid,campaign,event,now-timedelta(days=11)))
                source={'participants':[dict(participant_id=str(pid),first_name='Ana'+str(i),last_name='Apellido'+str(i),
                    email=next(p[2] for p in people if p[1]==pid),area='Área '+str(i),role='Analista',age='26-35') for i,pid in enumerate(pids)]}
                c.execute('UPDATE intake_submissions SET payload=%s::jsonb WHERE id=%s',(json.dumps(source),aid))
                c.execute("INSERT INTO institutional_requests(id,organization_id,payload_hash,payload,state) VALUES(%s,%s,%s,%s::jsonb,'linked')",(aid,oid,'a'*64,json.dumps(source)))
                c.execute("INSERT INTO authorization_renewal_links(organization_id,token_hash,source,created_by,expires_at) VALUES(%s,%s,%s::jsonb,%s,%s)",
                    (oid,uuid4().hex*2,json.dumps(source),uid,now-timedelta(days=1)))
                for item in source['participants']:
                    c.execute('INSERT INTO institutional_recipient_authorizations(organization_id,authorization_id,participant_id,source_document) VALUES(%s,%s,%s,%s::jsonb)',
                        (oid,aid,item['participant_id'],json.dumps(item)))
                c.execute('SELECT set_config(\'hooklight.organization_id\',%s,true)',(str(oid),))
                with c.cursor(row_factory=dict_row) as cur:
                    assert bridge_legacy_drafts(cur,campaign)==2
                    captured=capture_legacy_revisions(cur,campaign)
                    assert captured['captured']==2,captured
                    assert capture_legacy_recipients(cur,campaign)['captured']==2
            # SAME participant belongs to an active campaign: old data must defer.
            c.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,execution_mode) VALUES('active-shared','Activa',%s,%s,'running',false,'local_safe')",(protected,protected_auth))
            # Unrelated active people in the SAME organization must not block the
            # expired cohort. Equal names must remain intact in shared sources.
            unrelated_auth,unrelated_person=uuid4(),uuid4()
            c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date)
                VALUES(%s,%s,'Directora','Actual','Dirección','authority.current@example.org','simulacion_controlada_de_phishing',%s,%s)""",
                (unrelated_auth,org,now-timedelta(days=1),now+timedelta(days=30)))
            unrelated_source={'participants':[dict(participant_id=str(unrelated_person),first_name='Ana0',last_name='Apellido0',email='current.person@example.org')]}
            c.execute("INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload) VALUES(%s,%s,'Directora','Dirección','authority.current@example.org','{}')",(unrelated_auth,org))
            c.execute("INSERT INTO participants(id,organization_id,intake_submission_id,name,first_name,last_name,email,consent) VALUES(%s,%s,%s,'Ana0 Apellido0','Ana0','Apellido0','current.person@example.org',true)",(unrelated_person,org,unrelated_auth))
            c.execute('UPDATE intake_submissions SET payload=%s::jsonb WHERE id=%s',(json.dumps(unrelated_source),unrelated_auth))
            c.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,execution_mode) VALUES('active-unrelated','Activa independiente',%s,%s,'running',false,'local_safe')",(org,unrelated_auth))
        def metric_snapshot(c):
            result={table:c.execute(sql.SQL('SELECT to_jsonb(t) AS v FROM {} t ORDER BY to_jsonb(t)::text').format(sql.Identifier(table))).fetchall()
                for table in ['events','campaign_deliveries','campaign_metrics','campaign_unique_metrics','anonymized_area_metrics','anonymized_age_metrics','human_risk_score']}
            from app.campaign_metrics import load_metrics
            with c.cursor() as cur:
                result['canonical_total']=load_metrics(cur,SimpleNamespace(role='platform_admin',organization_id=str(org)),'expired-'+str(org))['total']
            return result
        with psycopg.connect(target,row_factory=dict_row) as c:
            before=metric_snapshot(c)
            untouched=c.execute('SELECT to_jsonb(p) AS v FROM participants p WHERE organization_id=%s ORDER BY id',(protected,)).fetchall()
            assert c.execute('SELECT hooklight_anonymize_expired(%s) AS v',(now-timedelta(days=1),)).fetchone()['v']['anonymized_campaigns']==0
            c.execute("""CREATE FUNCTION hooklight_qa_retention_abort() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
                IF NEW.anonymized_at IS NOT NULL THEN RAISE EXCEPTION 'deliberate QA rollback'; END IF; RETURN NEW; END $$;
                CREATE TRIGGER qa_retention_abort BEFORE UPDATE ON participants FOR EACH ROW EXECUTE FUNCTION hooklight_qa_retention_abort();""")
        try:jobs.anonymize_expired()
        except psycopg.errors.RaiseException:pass
        else:raise AssertionError('Injected failure did not roll back')
        with psycopg.connect(target,row_factory=dict_row) as c:
            assert c.execute('SELECT count(*) AS n FROM campaigns WHERE anonymized_at IS NOT NULL').fetchone()['n']==0
            assert c.execute('SELECT count(*) AS n FROM retention_transactions').fetchone()['n']==0
            for oid,pid,email,full in people:
                assert c.execute('SELECT name,email FROM participants WHERE id=%s',(pid,)).fetchone()==dict(name=full,email=email)
            c.execute('DROP TRIGGER qa_retention_abort ON participants; DROP FUNCTION hooklight_qa_retention_abort()')
        def anonymize(_):return jobs.anonymize_expired()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(anonymize,range(2)))
        assert sum(x['anonymized_campaigns'] for x in outcomes)==1,outcomes
        assert jobs.anonymize_expired()['anonymized_campaigns']==0
        with psycopg.connect(target,row_factory=dict_row) as c:
            assert metric_snapshot(c)==before,'Metrics/events/deliveries changed'
            assert c.execute('SELECT to_jsonb(p) AS v FROM participants p WHERE organization_id=%s ORDER BY id',(protected,)).fetchall()==untouched
            assert c.execute('SELECT count(*) AS n FROM retention_transactions').fetchone()['n']==0
            assert c.execute('SELECT anonymized_at FROM campaigns WHERE id=%s',('expired-'+str(org),)).fetchone()['anonymized_at']
            assert c.execute('SELECT name,email,anonymized_at FROM participants WHERE id=%s',(unrelated_person,)).fetchone()==dict(name='Ana0 Apellido0',email='current.person@example.org',anonymized_at=None)
            assert c.execute('SELECT payload FROM intake_submissions WHERE id=%s',(unrelated_auth,)).fetchone()['payload']==unrelated_source
            for table,column in [('participants','name'),('intake_submissions','payload'),('ai_campaign_drafts','html_body'),
                ('campaign_email_revisions','document'),('campaign_email_artifacts','document'),
                ('campaign_email_recipient_sets','document'),('campaign_email_recipient_members','document'),
                ('institutional_requests','payload'),('authorization_renewal_links','source'),('institutional_recipient_authorizations','source_document')]:
                content=str(c.execute(sql.SQL('SELECT jsonb_agg(to_jsonb(t)) AS v FROM {} t WHERE organization_id=%s').format(sql.Identifier(table)),(org,)).fetchone()['v'])
                for oid,pid,email,full in people:
                    if oid==org:assert email not in content,(table,email)
            # Privacy writer is not exposed to the application tenant role.
            try:
                with c.transaction():
                    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
                    c.execute('SELECT hooklight_anonymize_expired()')
            except psycopg.errors.InsufficientPrivilege:pass
            else:raise AssertionError('Tenant role can invoke retention')
            try:
                with c.transaction():c.execute("UPDATE campaign_email_revisions SET generation_info='{}' WHERE organization_id=%s",(org,))
            except psycopg.errors.CheckViolation:pass
            else:raise AssertionError('Immutable evidence became mutable outside retention')
            try:
                with c.transaction():c.execute("UPDATE campaigns SET status='running' WHERE organization_id=%s",(org,))
            except psycopg.errors.CheckViolation:pass
            else:raise AssertionError('Anonymized campaign reopened')
            try:
                with c.transaction():c.execute("UPDATE participants SET email='restore@example.org' WHERE organization_id=%s AND anonymized_at IS NOT NULL",(org,))
            except psycopg.errors.CheckViolation:pass
            else:raise AssertionError('Anonymized identity restored')
            # Configurable drafts and preservation of recent unsigned input.
            c.execute("INSERT INTO intake_drafts(organization_key,responsible_email,snapshot,updated_at,expires_at) VALUES('abandoned','draft@example.org','{}',now()-interval '31 days',now()+interval '5 days'),('recent','draft@example.org','{}',now(),now()+interval '30 days')")
            c.execute("UPDATE campaigns SET status='completed',tracking_status='closed',results_closed_at=%s WHERE id='active-shared'",(now,))
        assert jobs.anonymize_expired()['anonymized_campaigns']==0,'Roster inside retention was anonymized'
        os.environ['HOOKLIGHT_DRAFT_RETENTION_DAYS']='30'
        assert jobs.cleanup_abandoned()=={'discarded':1}
        assert jobs.cleanup_abandoned()=={'discarded':0}
        # No pending input means no digest.
        with psycopg.connect(target,row_factory=dict_row) as c:
            c.execute("UPDATE intake_submissions SET operator_review_status='approved'")
            assert mail.enqueue_digest(c,now)['enqueued']==0
            notice_auth=uuid4()
            c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,
                authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date)
                VALUES(%s,%s,'Ana','Directora','Dirección','authority@example.org',
                'simulacion_controlada_de_phishing',%s,%s)""",(notice_auth,protected,now-timedelta(days=2),now+timedelta(days=7)))
        def expiry(_):
            with psycopg.connect(target,row_factory=dict_row) as c:return mail.enqueue_expiry(c,now)
        with ThreadPoolExecutor(max_workers=2) as pool:enqueued=list(pool.map(expiry,range(2)))
        assert sum(r['enqueued'] for r in enqueued)==1,enqueued
        # Real Mailpit preflight/SMTP through the existing worker. Address is synthetic.
        assert process_one(now)=='sent'
        assert process_one(now)=='idle'
        with psycopg.connect(target,row_factory=dict_row) as c:
            c.execute("INSERT INTO institutional_requests(id,payload_hash,payload) VALUES(%s,%s,%s::jsonb)",(uuid4(),'a'*64,json.dumps({'organization_name':'Cooperativa Pendiente'})))
        def digest(_):
            with psycopg.connect(target,row_factory=dict_row) as c:return mail.enqueue_digest(c,now)
        with ThreadPoolExecutor(max_workers=2) as pool:enqueued=list(pool.map(digest,range(2)))
        assert sum(r['enqueued'] for r in enqueued)==1,enqueued
        assert process_one(now)=='sent'
        assert process_one(now)=='idle'
        with psycopg.connect(target,row_factory=dict_row) as c:
            assert mail.enqueue_digest(c,now+timedelta(hours=1))['enqueued']==0
            assert mail.enqueue_expiry(c,now+timedelta(days=1))['enqueued']==0
            # Enqueue next period, then revoke operator before it can be claimed.
            assert mail.enqueue_digest(c,now+timedelta(days=1))['enqueued']==1
            c.execute('UPDATE app_users SET is_active=false WHERE id=%s',(uid,))
        assert next_authority_notification(now+timedelta(days=1)) is None
        with psycopg.connect(target,row_factory=dict_row) as c:
            states=c.execute("SELECT kind,state,count(*) AS n FROM campaign_authority_notifications GROUP BY kind,state ORDER BY kind,state").fetchall()
            assert c.execute('SELECT count(*) AS n FROM events').fetchone()['n']==len(before['events'])
            # Only remove Mailpit captures from this disposable queue, by exact header.
            own_ids={str(r['id']) for r in c.execute("SELECT id FROM campaign_authority_notifications WHERE state='sent'")}
        cleanup_mailpit(own_ids)
        print(json.dumps({'status':'PASS','concurrent_anonymized':1,'protected_roster_unchanged':True,'rollback_verified':True,
            'metric_projections_unchanged':list(before),'draft_cleanup_idempotent':True,
            'smtp_mailpit_captures':2,'queue_states':states,'temporary_database_removed_on_exit':True},default=str))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=original
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def cleanup_mailpit(own_ids):
    from email import policy
    from email.parser import BytesParser
    from urllib.request import Request,urlopen
    with urlopen('http://mailpit:8025/api/v1/messages',timeout=10) as response:entries=json.load(response)['messages']
    removed=0
    for entry in entries:
        if not any(to.get('Address') in {'operator@example.org','authority@example.org'} for to in entry.get('To',[])):continue
        with urlopen('http://mailpit:8025/api/v1/message/'+entry['ID']+'/raw',timeout=10) as response:raw=response.read()
        msg=BytesParser(policy=policy.default).parsebytes(raw)
        if msg['X-Hooklight-Administrative-ID'] not in own_ids:continue
        assert msg['X-Hooklight-Delivery-ID'] is None
        assert msg['Subject'] in {'Pendientes de revisión en Hooklight','Autorización de Hooklight próxima a vencer'}
        assert not list(msg.iter_attachments())
        with urlopen(Request('http://mailpit:8025/api/v1/messages',data=json.dumps({'IDs':[entry['ID']]}).encode(),method='DELETE',headers={'Content-Type':'application/json'}),timeout=10):pass
        removed+=1
    assert removed==2,removed


if __name__=='__main__':main()
