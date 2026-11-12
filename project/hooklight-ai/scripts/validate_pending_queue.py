"""Real query/RLS acceptance on an isolated schema; no providers or live writes.

Fixtures intentionally bypass domain triggers only while seeding the disposable
database. They test the read projection, not command/manifest validation.
"""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from psycopg.types.json import Jsonb

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--schema',type=Path,required=True);parser.add_argument('--migration',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED']=='false'
    config=conninfo_to_dict(os.environ['HOOKLIGHT_DATABASE_URL']);assert config['dbname']=='hooklight_app'
    admin=make_conninfo(**{**config,'dbname':'postgres'});dbname='hooklight_qa_pending_'+uuid4().hex[:12];target=make_conninfo(**{**config,'dbname':dbname})
    created=False;checks=[]
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)));created=True
        with psycopg.connect(target) as c:
            schema='\n'.join(line for line in args.schema.read_text().splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            c.execute(schema,prepare=False);c.execute('SET search_path=public');c.execute(args.migration.read_text(),prepare=False);c.execute(args.migration.read_text(),prepare=False)
            org,other,actor,manager=uuid4(),uuid4(),uuid4(),uuid4()
            for oid in [org,other]:c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,%s,'Servicios')",(oid,'Empresa '+str(oid)))
            for uid,role in [(actor,'platform_admin'),(manager,'campaign_manager')]:
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(uid,str(uid)+'@example.test'))
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(uuid4(),uid,org,role))
            # Only synthetic data in this newly created database.
            c.execute("SET LOCAL session_replication_role='replica'")
            def insert(table,**row):
                c.execute(sql.SQL('INSERT INTO {} ({}) VALUES ({})').format(sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,row)),sql.SQL(',').join(sql.Placeholder() for _ in row)),[Jsonb(v) if isinstance(v,(dict,list)) else v for v in row.values()])
            digest='a'*64;ids={}
            for cid,oid in [('editorial',org),('approved_only',org),('healthy',org),('error',org),('normal',org),('foreign',other)]:
                c.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,start_date,end_date) VALUES(%s,%s,%s,'draft',false,NOW()+INTERVAL '1 day',NOW()+INTERVAL '30 days')",(cid,'Campaña '+cid,oid))
                eid,rid,sid,approval=uuid4(),uuid4(),uuid4(),uuid4();ids[cid]=(eid,rid,sid,approval)
                insert('campaign_emails',id=eid,organization_id=oid,campaign_id=cid,name='Correo '+cid,scenario='Concientización',origin='explicit')
                insert('campaign_email_revisions',id=rid,organization_id=oid,campaign_id=cid,email_id=eid,number=1,content_hash=digest,document={},origin='manual')
                insert('campaign_email_recipient_sets',id=sid,version=1,organization_id=oid,campaign_id=cid,email_id=eid,basis='explicit',content_hash=digest,document={},provenance='explicit_selection')
                insert('campaign_revision_reviews',id=approval,organization_id=oid,campaign_id=cid,email_id=eid,revision_id=rid,revision_hash=digest,set_id=sid,set_version=1,set_hash=digest,number=1,email_version_before=1,decision='correction_requested' if cid=='editorial' else 'approved',reviewed_by=actor,reviewed_at='2026-10-22T12:00:00Z',document={})
            eid,rid,sid,approval=ids['healthy'];chosen,agenda=uuid4(),uuid4()
            insert('campaign_execution_selections',id=chosen,version=2,organization_id=org,campaign_id='healthy',state='selected',content_hash=digest,document={},excluded_email_ids=[],authority={},created_by=actor)
            insert('campaign_execution_items',selection_id=chosen,selection_version=2,organization_id=org,campaign_id='healthy',email_id=eid,position=1,revision_id=rid,revision_hash=digest,approval_id=approval,set_id=sid,set_version=1,set_hash=digest,document={})
            insert('campaign_manifest_schedules',id=agenda,version=2,organization_id=org,campaign_id='healthy',selection_id=chosen,selection_version=2,selection_hash=digest,content_hash=digest,document={},created_by=actor)
            for cid,state in [('normal','armed'),('error','failed_or_uncertain')]:
                c.execute('INSERT INTO live_test_runs(campaign_id,organization_id,recipient_email,created_by,state,completed_at) VALUES(%s,%s,%s,%s,%s,NOW())',(cid,org,'fixture@example.test',actor,state))
            request=uuid4();insert('institutional_requests',id=request,organization_id=org,payload_hash=digest,payload={'organization_name':'Empresa A','_renewal':{'label':'Otra ronda'}},state='pending')
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        from app.auth import AuthPrincipal
        from app.canonical_reads import pending,read_cursor
        principal=AuthPrincipal(str(actor),'fixture@example.test',None,None,'platform_admin',False)
        def queue(who=principal,scope='global',limit=2):
            rows=[];cursor=None
            while True:
                page=pending(who,scope=scope,include_requests=True,include_tests=True,limit=limit,cursor=cursor);rows+=page['items'];cursor=page['next_cursor']
                if not cursor:assert len(rows)==page['total'];return rows
        rows=queue();assert any(r['kind']=='revision' and r['campaign_id']=='editorial' for r in rows)
        assert any(r['reason']=='campaign_schedule_review' and r['campaign_id']=='approved_only' for r in rows)
        assert not any(r['campaign_id']=='healthy' for r in rows)
        assert not any(r['campaign_id']=='normal' and r['reason']=='live_test_attention' for r in rows)
        assert any(r['campaign_id']=='error' and r['reason']=='live_test_attention' for r in rows)
        assert next(r for r in rows if r['kind']=='request')['metadata']['review_purpose']=='authorization_renewal'
        assert next(r for r in rows if r['kind']=='revision')['metadata']['campaign_name']=='Campaña editorial'
        checks+=['real_cursor_traversal','correction_pending','approval_does_not_hide_scheduling','healthy_schedule_exits_queue','armed_is_not_a_problem','failed_is_a_problem','explicit_renewal_and_campaign_name']
        scoped=AuthPrincipal(str(manager),'manager@example.test',str(org),'Empresa A','campaign_manager',False)
        assert all(r['organization_id']==str(org) for r in queue(scoped,'organization'))
        with read_cursor(principal,'global') as cur:
            cur.execute('SELECT * FROM hooklight_pending_campaign_status(%s,%s)',(org,'healthy'));result=cur.fetchone();assert result=={'schedule_review':False,'attention_state':None,'attention_since':None}
            for table in ['campaign_manifest_schedules','campaign_execution_items','campaign_execution_units','campaign_email_recipient_sets']:
                cur.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(sql.Identifier(table)));assert cur.fetchone()['n']==0,table
        with read_cursor(scoped,'organization') as cur:
            cur.execute('SELECT * FROM hooklight_pending_campaign_status(%s,%s)',(other,'foreign'));assert cur.fetchone() is None
        # A technical token cannot turn a direct SQL function call into global authority.
        with psycopg.connect(target) as c:
            c.execute('SET LOCAL ROLE hooklight_rls_runtime');c.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.read_scope','global',true),set_config('hooklight.organization_id','',true),set_config('hooklight.token_kind','technical',true)",(str(actor),))
            assert c.execute('SELECT * FROM hooklight_pending_campaign_status(%s,%s)',(org,'healthy')).fetchone() is None
        checks+=['global_summary_without_global_private_rows','tenant_isolation','technical_global_denied']
        # Recipient/revision evidence invalidates a previously confirmed schedule.
        with psycopg.connect(target) as c:
            c.execute("SET LOCAL session_replication_role='replica'")
            c.execute("INSERT INTO campaign_email_revisions(id,organization_id,campaign_id,email_id,number,content_hash,document,origin) VALUES(%s,%s,'healthy',%s,2,%s,'{}','manual')",(uuid4(),org,ids['healthy'][0],digest))
        assert any(r['campaign_id']=='healthy' for r in queue());checks.append('new_revision_reopens_review')
        with psycopg.connect(target) as c:c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(actor,))
        try:queue()
        except Exception as error:assert getattr(error,'status_code',None)==403
        else:raise AssertionError('revoked administrator retained access')
        checks.append('revoked_authority_denied')
        result={'status':'PASS','checks':checks,'disposable_database':True,'live_business_writes':0}
        args.output.write_text(json.dumps(result,indent=2));print(json.dumps(result))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=make_conninfo(**config)
        if created:
            with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(dbname)))

if __name__=='__main__':main()
