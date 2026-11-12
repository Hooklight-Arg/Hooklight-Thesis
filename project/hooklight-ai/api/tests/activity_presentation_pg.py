"""Activity projection in session-local temporary tables; always roll back."""
from contextlib import contextmanager
import json
import os
import sys
from unittest.mock import patch
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

sys.path.insert(0,'/app')
from app.auth import AuthPrincipal
from app import canonical_reads as reads

assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
actor=AuthPrincipal(str(uuid4()),'synthetic@example.org',None,None,'platform_admin',False)
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
    try:
        for table in ['organizations','organization_classifications','campaigns','campaign_emails',
                      'campaign_email_revisions','campaign_revision_reviews','security_audit_logs']:
            conn.execute(sql.SQL('CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT * FROM public.{} WITH NO DATA').format(sql.Identifier(table),sql.Identifier(table)))
        ids=[uuid4() for _ in range(4)]
        for index,identity in enumerate(ids):
            conn.execute('INSERT INTO pg_temp.organizations(id,name) VALUES(%s,%s)',(identity,'Empresa sintética '+str(index)))
            conn.execute('''INSERT INTO pg_temp.organization_classifications(organization_id,classification,archived,deleted_at,purged_at)
                VALUES(%s,%s,%s,CASE WHEN %s THEN now() END,CASE WHEN %s THEN now() END)''',
                (identity,'qa' if index==3 else 'operational',index>0,index>0,index==2))
            for action in ['organization_trash','create_email']:
                conn.execute('''INSERT INTO pg_temp.security_audit_logs(id,organization_id,occurred_at,action,resource_type,resource_id,details)
                    VALUES(%s,%s,now(),%s,%s,%s,%s::jsonb)''',(uuid4(),identity,action,'organization' if action=='organization_trash' else 'campaign_email',str(identity),json.dumps({'recipient_count':12,'token':'PRIVATE','notes':'PRIVATE','recipient_email':'PRIVATE'})))

        @contextmanager
        def cursor(principal,scope):
            assert principal==actor and scope=='global'
            with conn.cursor() as cur:yield cur

        with patch.object(reads,'read_cursor',cursor):
            listing=reads.activity(actor,scope='global',include_archived=True)
            assert listing['total']==4  # Two current events; lifecycle only for trash/purge.
            assert not any(item['resource'] for item in listing['items'] if item['organization_id']!=str(ids[0]))
            assert all(item['action']=='organization_trash' for item in listing['items'] if item['organization_id']!=str(ids[0]))
            assert all(item['event_context']=={'recipient_count':12} for item in listing['items'])
            assert 'PRIVATE' not in json.dumps(listing,default=str)
            assert reads.activity(actor,scope='global',include_archived=False)['total']==2
            assert reads.activity(actor,scope='global',include_archived=True,include_tests=True)['total']==5
            assert reads.activity(actor,scope='global',include_archived=True,organization_id=str(ids[2]))['total']==1
            first=reads.activity(actor,scope='global',include_archived=True,limit=2)
            second=reads.activity(actor,scope='global',include_archived=True,limit=2,cursor=first['next_cursor'])
            assert len(second['items'])==2 and not {x['id'] for x in first['items']} & {x['id'] for x in second['items']}
            assert reads.activity(actor,scope='global',include_archived=True,campaign_id='other')['total']==0
        print(json.dumps({'status':'PASS','temporary_tables_only':True,'checks':['safe presentation facts','trash/purge lifecycle retained without business resources','classification and organization filters','keyset pagination','no secret or address payload']}))
    finally:
        conn.rollback()
