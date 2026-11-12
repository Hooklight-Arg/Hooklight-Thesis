"""Disposable PostgreSQL + three Mailpit captures; no campaign mail or live data."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.request import Request,urlopen
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo


def rows_digest(conn):
    tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
    return {t:conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,'')) FROM {} t").format(sql.Identifier(t))).fetchone() for t in tables}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--schema',type=Path);parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--output',type=Path);parser.add_argument('--apply-local',action='store_true')
    parser.add_argument('--migration-name',default='schema/055_create_authority_campaign_notifications.sql')
    parser.add_argument('--installed-code',action='store_true');args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    migration=args.migration.read_text(encoding='utf-8-sig')
    if args.apply_local:
        assert config['dbname']=='hooklight_app'
        with psycopg.connect(source) as conn:
            conn.execute("SET LOCAL lock_timeout='5s'");conn.execute('SELECT pg_advisory_xact_lock(742391)')
            before=rows_digest(conn);conn.execute(migration);conn.execute(migration)
            after=rows_digest(conn);assert all(after[t]==value for t,value in before.items())
            assert conn.execute('SELECT count(*) FROM campaign_authority_notification_enrollments').fetchone()[0]==0
            assert conn.execute('SELECT count(*) FROM campaign_authority_notifications').fetchone()[0]==0
            name=args.migration_name;digest=hashlib.sha256(migration.encode()).hexdigest()
            prior=conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            assert prior is None or prior[0]==digest
            if not prior:conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'status':'PASS','existing_tables_preserved':len(before),'historical_enrollments':0,'historical_emails':0}));return
    assert args.schema and args.output
    args.output.mkdir(parents=True,exist_ok=True)
    database='hooklight_qa_authority_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':database})
    own_jobs=set();captured_ids=[];created=False;recipient=None
    now=datetime(2027,2,10,12,tzinfo=timezone.utc)
    try:
        with psycopg.connect(admin,autocommit=True) as conn:conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as conn:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema)
            conn.execute('SET search_path=public')
            org,auth=uuid4(),uuid4()
            conn.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Cooperativa Sintética de Avisos','Educación')",(org,))
            recipient='authority.'+uuid4().hex[:12]+'@example.org'
            start=now+timedelta(days=1,hours=-2);end=now+timedelta(days=7,hours=14)
            conn.execute('''INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,authority_role,authority_email,authorized_scope,allowed_start_date,allowed_end_date)
             VALUES(%s,%s,'Ana','Ejemplo','Directora',%s,'simulacion_controlada_de_phishing',%s,%s)''',(auth,org,recipient,start,end))
            def campaign(identity):
                conn.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,activation_status,start_date,end_date,execution_mode) VALUES(%s,'Simulación sintética',%s,%s,'scheduled',false,'authorized',%s,%s,'local_safe')",(identity,org,auth,start,end))
            campaign('historical-do-not-notify')
            conn.execute(migration);conn.execute(migration)
            assert conn.execute('SELECT count(*) FROM campaign_authority_notification_enrollments').fetchone()[0]==0
            campaign('synthetic-notification-circuit')
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        os.environ['HOOKLIGHT_MODE']='local_safe';os.environ['HOOKLIGHT_EMAIL_TRANSPORT']='mailpit';os.environ['HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED']='true'
        sys.path.insert(0,'/app')
        import app
        if not args.installed_code:app.__path__.insert(0,'/tmp/authority-code')
        from app.authority_notifications import process_one,context_hash,fields
        from app.authority_notification_templates import render
        from app.campaign_scheduler import authority_notification_window
        from app.campaign_schedule_repository import (sync_authority_notification_jobs,next_authority_notification,claim_authority_notification)
        assert process_one(now)=='sent'
        assert process_one(now)=='idle'
        due_end,_=authority_notification_window('before_end',start,end)
        with ThreadPoolExecutor(max_workers=2) as pool:outcomes=list(pool.map(lambda _:process_one(due_end),range(2)))
        assert sorted(outcomes)==['idle','sent'],outcomes
        with psycopg.connect(target) as conn:
            for index in range(2):
                pid,did=uuid4(),uuid4();at=end-timedelta(hours=2-index)
                conn.execute("INSERT INTO participants(id,organization_id,name,email,consent) VALUES(%s,%s,%s,%s,true)",(pid,org,'PRIVATE PERSON '+str(index),f'private.{index}@example.org'))
                local=at.astimezone(__import__('zoneinfo').ZoneInfo('America/Argentina/Buenos_Aires'))
                conn.execute('''INSERT INTO campaign_deliveries(id,organization_id,campaign_id,participant_id,sequence_number,scheduled_for,scheduled_local_date,scheduled_local_time,scheduled_minute,status,sent_at)
                 VALUES(%s,%s,'synthetic-notification-circuit',%s,1,%s,%s,%s,%s,'sent',%s)''',(did,org,pid,at,local.date(),local.time(),local.hour*60+local.minute,at))
                for event in ['sent','open','open'] if index==0 else ['sent','click','click']:
                    conn.execute("INSERT INTO events(delivery_id,user_id,campaign_id,event_type,event_time) VALUES(%s,%s,'synthetic-notification-circuit',%s,%s) ON CONFLICT DO NOTHING",(did,pid,event,at+timedelta(minutes=1)))
            last=end-timedelta(hours=1);close=last+timedelta(hours=72)
        assert process_one(close-timedelta(seconds=1))=='idle'
        assert process_one(close)=='sent'
        assert process_one(close+timedelta(minutes=1))=='idle'
        with psycopg.connect(target) as conn:
            rows=conn.execute('SELECT id,kind,state,recipient_email,attachment_pdf,attachment_sha256 FROM campaign_authority_notifications ORDER BY kind').fetchall()
            assert len(rows)==3 and all(row[2]=='sent' and row[3]==recipient for row in rows)
            own_jobs={str(row[0]) for row in rows}
            pdf=next(row[4] for row in rows if row[1]=='results')
            assert bytes(pdf).startswith(b'%PDF')
            args.output.joinpath('informe-agregado-ejemplo.pdf').write_bytes(bytes(pdf))
            assert conn.execute("SELECT status,tracking_status,results_closed_at FROM campaigns WHERE id='synthetic-notification-circuit'").fetchone()==('completed','closed',close)
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO campaign_authority_notification_enrollments(organization_id,campaign_id,authorization_id) VALUES(%s,'synthetic-notification-circuit',%s)",(uuid4(),auth))
            except psycopg.errors.ForeignKeyViolation:pass
            else:raise AssertionError('Cross-organization enrollment admitted')
            conn.execute("SET LOCAL ROLE hooklight_rls_runtime")
            conn.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(org),))
            assert conn.execute('SELECT count(*) FROM campaign_authority_notifications').fetchone()[0]==0
        with urlopen('http://mailpit:8025/api/v1/messages',timeout=10) as response:messages=json.load(response)['messages']
        found={}
        for entry in messages:
            # Read only messages addressed to this disposable authority.
            if not any(item.get('Address','').lower()==recipient for item in entry.get('To',[])):continue
            with urlopen('http://mailpit:8025/api/v1/message/'+entry['ID']+'/raw',timeout=10) as response:raw=response.read()
            message=BytesParser(policy=policy.default).parsebytes(raw);identity=message['X-Hooklight-Administrative-ID']
            if identity not in own_jobs:continue
            found[identity]=message;captured_ids.append(entry['ID'])
            assert message['To']==recipient and message['X-Hooklight-Delivery-ID'] is None
            args.output.joinpath(str(identity)+'.eml').write_bytes(raw)
        assert len(found)==3
        result_job=next(row for row in rows if row[1]=='results')
        attachments=list(found[str(result_job[0])].iter_attachments())
        assert len(attachments)==1 and attachments[0].get_content_type()=='application/pdf'
        assert hashlib.sha256(attachments[0].get_payload(decode=True)).hexdigest()==result_job[5]
        # Expiry and interrupted-dispatch recovery never produce catch-up duplicates.
        with psycopg.connect(target) as conn:
            conn.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,activation_status,start_date,end_date,execution_mode) VALUES('interrupted-notice','Interrupted',%s,%s,'scheduled',false,'authorized',%s,%s,'local_safe')",(org,auth,start,end))
        sync_authority_notification_jobs(now)
        job,context=next_authority_notification(now);digest=context_hash(context)
        with psycopg.connect(target) as conn:conn.execute("UPDATE organizations SET name='Cooperativa Sintética Actualizada' WHERE id=%s",(org,))
        assert claim_authority_notification(job,digest,render(job['kind'],fields(context)),None,now) is False
        job,context=next_authority_notification(now)
        assert claim_authority_notification(job,context_hash(context),render(job['kind'],fields(context)),None,now) is True
        sync_authority_notification_jobs(now+timedelta(minutes=6))
        with psycopg.connect(target) as conn:assert conn.execute('SELECT state FROM campaign_authority_notifications WHERE id=%s',(job['id'],)).fetchone()[0]=='uncertain'
        assert process_one(now+timedelta(minutes=6))=='idle'
        with psycopg.connect(target) as conn:
            conn.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,activation_status,start_date,end_date,execution_mode) VALUES('expired-notice','Expired',%s,%s,'scheduled',false,'authorized',%s,%s,'local_safe')",(org,auth,start,end))
        sync_authority_notification_jobs(start)
        with psycopg.connect(target) as conn:assert conn.execute("SELECT state FROM campaign_authority_notifications WHERE campaign_id='expired-notice' AND kind='before_start'").fetchone()[0]=='expired'
        with psycopg.connect(target) as conn:
            conn.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,status,is_active,activation_status,start_date,end_date,execution_mode) VALUES('already-closed-notice','Closed',%s,%s,'scheduled',false,'authorized',%s,%s,'local_safe')",(org,auth,start,end))
            conn.execute("UPDATE campaigns SET status='completed',tracking_status='closed',results_closed_at=%s WHERE id='already-closed-notice'",(now,))
        sync_authority_notification_jobs(now)
        with psycopg.connect(target) as conn:assert conn.execute("SELECT count(*) FROM campaign_authority_notifications WHERE campaign_id='already-closed-notice' AND kind<>'results' AND state='expired'").fetchone()[0]==2
        with psycopg.connect(target) as conn:
            conn.execute("UPDATE organization_authorizations SET authorization_confirmed=false WHERE id=%s",(auth,))
        sync_authority_notification_jobs(close)
        with psycopg.connect(target) as conn:
            assert conn.execute("SELECT count(*) FROM campaign_authority_notifications WHERE state='sent'").fetchone()[0]==3
            assert conn.execute("SELECT count(*) FROM campaign_authority_notifications WHERE campaign_id='expired-notice' AND state='blocked'").fetchone()[0]==2
        evidence={'status':'PASS','smtp_captures':3,'recipient':'synthetic_authority_only','concurrent_tick_outcomes':outcomes,
          'no_duplicate_after_replay':True,'automatic_actual_send_72h_close':True,'pdf_attached_and_hash_verified':True,'rls_private':True,'cross_tenant_enrollment_rejected':True,'expired_notice_not_sent':True,'closed_campaign_reminders_suppressed':True,'revoked_authorization_blocked':True,'changed_context_blocked':True,'interrupted_dispatch_not_resent':True,'live_source_data_used':False}
        args.output.joinpath('checks.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
        print(json.dumps(evidence))
    finally:
        if recipient:
            with urlopen('http://mailpit:8025/api/v1/messages',timeout=10) as response:remaining=json.load(response)['messages']
            captured_ids.extend(entry['ID'] for entry in remaining if any(item.get('Address','').lower()==recipient for item in entry.get('To',[])))
        for identity in set(captured_ids):
            request=Request('http://mailpit:8025/api/v1/messages',data=json.dumps({'IDs':[identity]}).encode(),headers={'Content-Type':'application/json'},method='DELETE')
            with urlopen(request,timeout=10):pass
        if created:
            with psycopg.connect(admin,autocommit=True) as conn:
                conn.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()',(database,))
                conn.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(database)))


if __name__=='__main__':main()
