"""Validate directory SQL using session-local temporary tables; always roll back."""
from contextlib import contextmanager
import json
import os
import sys
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, '/app')
from app import organization_directory as d
from app.auth import AuthPrincipal

assert os.environ.get('HOOKLIGHT_ENVIRONMENT') == 'local'
actor = AuthPrincipal(str(uuid4()), 'synthetic@example.org', None, None, 'platform_admin', False)
ids = [str(uuid4()) for _ in range(4)]
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as conn:
    try:
        # pg_temp shadows the real tables only for this connection.
        conn.execute('CREATE TEMP TABLE organizations(id uuid,name text,industry text,province text,created_at timestamptz,logo_data_url text) ON COMMIT DROP')
        conn.execute('CREATE TEMP TABLE organization_classifications(organization_id uuid,classification text,archived boolean,version integer,deleted_at timestamptz,purged_at timestamptz) ON COMMIT DROP')
        conn.execute('CREATE TEMP TABLE campaigns(organization_id uuid,status text,is_active boolean,id text,name text,created_at timestamptz) ON COMMIT DROP')
        for i, name in enumerate(['Alfa', 'Beta', 'Gamma', 'Delta']):
            conn.execute("INSERT INTO pg_temp.organizations VALUES(%s,%s,'Educación','Mendoza',now(),NULL)", (ids[i], name))
        # Beta: draft and cancelled, neither completed. Gamma: completed + active + draft.
        for index, status, active in [(1, 'draft', False), (1, 'cancelled', False), (2, 'completed', False), (2, 'running', True), (2, 'draft', False), (2, 'running', True), (2, 'approved', False), (2, 'scheduled', False), (3, 'completed', False)]:
            conn.execute('INSERT INTO pg_temp.campaigns VALUES(%s,%s,%s,%s,%s,now())', (ids[index], status, active,str(uuid4()),'Campaña sintética '+status))

        @contextmanager
        def cursor(principal, scope):
            assert principal == actor and scope == 'global'
            with conn.cursor() as cur:
                yield cur

        with patch.object(d, 'read_cursor', cursor):
            listing = d.directory(actor, d.Filters(), 100)
            counts = {row['name']: row['completed_campaigns'] for row in listing['items']}
            assert counts == {'Alfa': 0, 'Beta': 0, 'Delta': 1, 'Gamma': 1}
            for sort, expected in [('name_desc', ['Gamma', 'Delta', 'Beta', 'Alfa']), ('campaigns_desc', ['Gamma', 'Beta', 'Delta', 'Alfa']), ('campaigns_asc', ['Alfa', 'Delta', 'Beta', 'Gamma'])]:
                assert [row['name'] for row in d.directory(actor, d.Filters(sort=sort), 100)['items']] == expected
            assert d.directory(actor, d.Filters(completed_campaigns='yes'), 1)['matched_total'] == 2
            assert d.directory(actor, d.Filters(completed_campaigns='no'))['matched_total'] == 2
            assert d.directory(actor, d.Filters(completed_campaigns='yes', active_campaigns='yes'))['items'][0]['name'] == 'Gamma'
            assert d.directory(actor, d.Filters(completed_campaigns='yes', active_campaigns='no'))['items'][0]['name'] == 'Delta'
            assert d.directory(actor, d.Filters(completed_campaigns='no', sort='campaigns_desc'), 1, 1)['items'][0]['name'] == 'Alfa'
            assert d.directory(actor, d.Filters(completed_campaigns='yes', industry='Salud'))['matched_total'] == 0
            gamma=next(row for row in listing['items'] if row['name']=='Gamma')
            assert (gamma['campaigns'],gamma['running_campaigns'],gamma['preparation_campaigns'],gamma['completed_campaigns'],gamma['cancelled_campaigns'])==(6,2,3,1,0)
            assert gamma['campaign_status_counts']=={'draft':1,'approved':1,'scheduled':1,'running':2,'completed':1}
            assert d.directory(actor,d.Filters(campaign_states=['running','scheduled']))['matched_total']==1
            assert d.directory(actor,d.Filters(campaign_states=['cancelled','completed']))['matched_total']==3
            assert d.directory(actor,d.Filters(campaign_states=['none','running']))['matched_total']==2
            assert d.directory(actor,d.Filters(campaign_states=['draft','completed'],sort='campaigns_desc'),1,1)['items'][0]['name']=='Beta'
            assert d.directory(actor,d.Filters(industries=['Salud','Educación'],provinces=['Córdoba','Mendoza']))['matched_total']==4
            with patch.object(d,'read_pending',return_value={'items':[{'organization_id':ids[2]},{'organization_id':None}],'next_cursor':None}):
                assert d.directory(actor,d.Filters(needs_attention=True))['items'][0]['name']=='Gamma'
            conn.execute("INSERT INTO pg_temp.organization_classifications VALUES(%s,'qa',true,1,NULL,NULL)",(ids[1],))
            assert d.directory(actor,d.Filters(statuses=['current','archived']))['matched_total']==4
            assert d.directory(actor,d.Filters(statuses=['current']))['matched_total']==3
            assert d.directory(actor,d.Filters(statuses=['archived'],classifications=['qa','operational']))['items'][0]['name']=='Beta'
            for sort in d.ORDERS:
                assert d.directory(actor,d.Filters(sort=sort),100)['items'][-1]['name']=='Beta'
            assert d.directory(actor,d.Filters(),1,3)['items'][0]['name']=='Beta'
            first=d.organization_campaigns(actor,ids[2],'preparation',2)
            assert first['total']==3 and len(first['items'])==2 and first['has_more']
            rest=d.organization_campaigns(actor,ids[2],'preparation',2,2)
            assert len(rest['items'])==1 and not rest['has_more']
            assert len({row['id'] for row in first['items']+rest['items']})==3
            assert {row['state'] for row in first['items']+rest['items']}=={'draft','approved','scheduled'}
            assert d.organization_campaigns(actor,ids[1],'cancelled')['total']==1
            conn.execute('UPDATE pg_temp.organization_classifications SET deleted_at=now() WHERE organization_id=%s',(ids[1],))
            try:
                d.organization_campaigns(actor,ids[1],'cancelled')
                raise AssertionError('trash organization exposed campaigns')
            except d.OperatorRepositoryError as error:
                assert error.status_code==404
        print(json.dumps({'status': 'PASS', 'temporary_tables_only': True, 'checks': ['six-state counts and three stages', 'three orders', 'OR within state filters', 'no-campaigns plus running', 'AND across dimensions', 'all-result pagination', 'pending queue identity intersection', 'multi-status organizations', 'global scoped cursor preserved']}))
    finally:
        conn.rollback()
