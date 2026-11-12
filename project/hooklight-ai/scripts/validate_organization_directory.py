"""Disposable DB lifecycle tests, or metadata-only guarded LOCAL migration."""
import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


def snapshot(conn, columns=None):
    if columns is None:
        columns={}
        for table,column in conn.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name IN (SELECT tablename FROM pg_tables WHERE schemaname='public') ORDER BY table_name,ordinal_position"):
            columns.setdefault(table,[]).append(column)
    result={}
    for table,names in columns.items():
        query=sql.SQL("SELECT count(*),md5(COALESCE(string_agg(to_jsonb(r)::text,E'\\n' ORDER BY to_jsonb(r)::text),'')) FROM (SELECT {} FROM public.{}) r").format(sql.SQL(',').join(map(sql.Identifier,names)),sql.Identifier(table))
        result[table]=conn.execute(query).fetchone()
    return columns,result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--schema',type=Path)
    parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--apply-local',action='store_true')
    args=parser.parse_args()
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    migration=args.migration.read_text(encoding='utf-8-sig')
    if args.apply_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        with psycopg.connect(source) as conn:
            conn.execute('SELECT pg_advisory_xact_lock(742391)')
            tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
            for table in tables:conn.execute(sql.SQL('LOCK TABLE public.{} IN SHARE MODE').format(sql.Identifier(table)))
            columns,before=snapshot(conn)
            name='schema/050_create_organization_directory_actions.sql';digest=hashlib.sha256(migration.encode()).hexdigest()
            stored=conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            if stored:assert stored[0]==digest,'Different applied migration checksum'
            else:conn.execute(migration)
            assert snapshot(conn,columns)[1]==before,'Existing data changed'
            if not stored:conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'migration':name,'existing_tables_preserved':len(before),'applied':not bool(stored)}))
        return
    assert args.schema
    database='hooklight_qa_orgdir_'+uuid4().hex[:12]
    admin_url=make_conninfo(**{**config,'dbname':'postgres'})
    target=make_conninfo(**{**config,'dbname':database})
    created=False
    try:
        with psycopg.connect(admin_url,autocommit=True) as conn:
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        ids=[str(uuid4()) for _ in range(5)];users=[str(uuid4()) for _ in range(2)]
        with psycopg.connect(target) as conn:
            schema=args.schema.read_text(encoding='utf-8-sig')
            schema='\n'.join(line for line in schema.splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema)
            conn.execute('SET search_path TO public')
            columns,before=snapshot(conn);conn.execute(migration);assert snapshot(conn,columns)[1]==before
            conn.execute(migration)  # Idempotent schema install.
            for i,identity in enumerate(ids):
                conn.execute("INSERT INTO organizations(id,name,industry,province,created_at) VALUES(%s,%s,%s,%s,%s)",(identity,f'Synthetic Org {i}','Educación' if i%2==0 else 'Tecnología','Mendoza' if i%2==0 else 'Córdoba',f'2026-01-0{i+1}T00:00:00Z'))
            for i,role in enumerate(['platform_admin','campaign_manager']):
                conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(users[i],f'qa{i}@example.org'))
                conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(str(uuid4()),users[i],ids[0],role))
            conn.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,activation_status,activation_approved_by,activation_approved_at) VALUES('qa-active','Synthetic active',%s,'draft',true,'authorized',%s,now())",(ids[1],users[0]))
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        sys.path.insert(0,'/app')
        from app.auth import AuthPrincipal
        from app import organization_directory as d
        from app.operator_repository import OperatorRepositoryError
        actor=AuthPrincipal(users[0],'qa0@example.org',None,None,'platform_admin',False)
        manager=AuthPrincipal(users[1],'qa1@example.org',ids[0],'Synthetic Org 0','campaign_manager',False)
        listing=d.directory(actor,d.Filters(),2,0)
        assert listing['total']==listing['matched_total']==5 and len(listing['items'])==2
        assert d.directory(actor,d.Filters(active_campaigns='yes'))['matched_total']==1
        assert d.directory(actor,d.Filters(province='Mendoza',industry='Educación'))['matched_total']==3
        assert d.directory(actor,d.Filters(sort='newest'),1)['items'][0]['id']==ids[-1]
        assert d.directory(actor,d.Filters(sort='oldest'),1)['items'][0]['id']==ids[0]
        assert d.directory(manager,d.Filters())['total']==1
        request=lambda action,selection:d.Preview(action=action,selection=selection)
        selected=lambda *identities:d.Selection(ids=list(identities))
        whole=d.preview(actor,request('archive',d.Selection(mode='all')))
        assert whole['count']==5 and not whole['can_execute'] and whole['preview_token'] is None
        excepted=d.preview(actor,request('archive',d.Selection(mode='all',excluded_ids=[ids[1]])))
        assert excepted['count']==4 and excepted['can_execute']
        try:d.preview(manager,request('trash',selected(ids[2])))
        except OperatorRepositoryError as exc:assert exc.status_code==403
        else:raise AssertionError('Manager command allowed')
        def prepare(action,identity):
            value=d.preview(actor,request(action,selected(identity)));assert value['can_execute'],value
            return d.Execute(preview_token=value['preview_token'],idempotency_key=uuid4(),reason='Synthetic directory validation',confirmation='CONFIRMAR')
        operation=prepare('archive',ids[2]);first=d.execute(actor,operation)
        assert first['count']==1 and not first['replayed'] and d.execute(actor,operation)['replayed']
        assert d.directory(actor,d.Filters(status='archived'))['matched_total']==1
        try:d.execute(actor,operation.model_copy(update={'reason':'Changed synthetic reason'}))
        except OperatorRepositoryError as exc:assert exc.status_code==409
        else:raise AssertionError('Changed idempotency request allowed')
        d.execute(actor,prepare('restore',ids[2]))
        stale=prepare('trash',ids[3])
        d.execute(actor,prepare('archive',ids[3]))
        try:d.execute(actor,stale)
        except OperatorRepositoryError as exc:assert exc.status_code==409
        else:raise AssertionError('Stale preview applied')
        # Recheck new campaign activity after preview, not just at read time.
        stale_active=prepare('trash',ids[4])
        with psycopg.connect(target) as conn:conn.execute("INSERT INTO campaigns(id,name,organization_id,status,is_active,activation_status,activation_approved_by,activation_approved_at) VALUES('qa-race','New active',%s,'draft',true,'authorized',%s,now())",(ids[4],users[0]))
        try:d.execute(actor,stale_active)
        except OperatorRepositoryError as exc:assert exc.status_code==409
        else:raise AssertionError('New active campaign not rechecked')
        with psycopg.connect(target) as conn:conn.execute("UPDATE campaigns SET is_active=false WHERE id='qa-race'")
        d.execute(actor,prepare('trash',ids[4]))
        assert not d.preview(actor,request('purge',selected(ids[4])))['can_execute']
        d.execute(actor,prepare('trash',ids[2]));d.execute(actor,prepare('purge',ids[2]))
        assert d.directory(actor,d.Filters(status='all'))['total']==4
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM organizations').fetchone()[0]==5
            assert conn.execute('SELECT count(*) FROM campaigns').fetchone()[0]==2
            assert conn.execute('SELECT count(*) FROM organization_classification_history WHERE organization_id=%s',(ids[2],)).fetchone()[0]>=5
        print(json.dumps({'status':'PASS','checks':['scoped totals','combined filters','date order','pagination','all matching selection','role rejection','active blockers','atomic metadata actions','idempotent retry','stale preview rejection','activity race rejection','trash restore','permanent panel removal only without business dependencies','business evidence and audit preserved']}))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert re.fullmatch(r'hooklight_qa_orgdir_[0-9a-f]{12}',database)
            with psycopg.connect(admin_url,autocommit=True) as conn:
                conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))


if __name__=='__main__':main()
