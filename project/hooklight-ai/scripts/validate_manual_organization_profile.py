"""Disposable profile creation tests or additive LOCAL migration with row checks."""
import argparse
import base64
from dataclasses import replace
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from uuid import uuid4

from PIL import Image
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

sys.path.insert(0,'/app')


def snapshot(conn,columns=None):
    if columns is None:
        columns={}
        for table,column in conn.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name IN (SELECT tablename FROM pg_tables WHERE schemaname='public') ORDER BY table_name,ordinal_position"):
            columns.setdefault(table,[]).append(column)
    rows={}
    for table,names in columns.items():
        query=sql.SQL("SELECT count(*),md5(COALESCE(string_agg(to_jsonb(r)::text,E'\\n' ORDER BY to_jsonb(r)::text),'')) FROM (SELECT {} FROM public.{}) r").format(sql.SQL(',').join(map(sql.Identifier,names)),sql.Identifier(table))
        rows[table]=conn.execute(query).fetchone()
    return columns,rows


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--schema',type=Path);parser.add_argument('--migration',type=Path,required=True);parser.add_argument('--apply-local',action='store_true');args=parser.parse_args()
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source);migration=args.migration.read_text(encoding='utf-8-sig')
    if args.apply_local:
        assert config['dbname']=='hooklight_app'
        name='schema/052_complete_manual_organization_profile.sql';digest=hashlib.sha256(migration.encode()).hexdigest()
        with psycopg.connect(source) as conn:
            conn.execute("SET LOCAL lock_timeout='5s'");conn.execute('SELECT pg_advisory_xact_lock(742391)')
            tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
            for table in tables:conn.execute(sql.SQL('LOCK TABLE public.{} IN SHARE MODE').format(sql.Identifier(table)))
            columns,before=snapshot(conn)
            stored=conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            if stored:assert stored[0]==digest,'Migration checksum differs'
            else:conn.execute(migration)
            assert snapshot(conn,columns)[1]==before,'Existing data changed'
            if not stored:conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'status':'PASS','applied':not bool(stored),'existing_tables_preserved':len(before),'migration':name}));return
    assert args.schema
    database='hooklight_qa_profile_'+uuid4().hex[:12]
    admin_url=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':database});created=False
    try:
        with psycopg.connect(admin_url,autocommit=True) as conn:conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        anchor,admin_id,manager_id=[str(uuid4()) for _ in range(3)]
        with psycopg.connect(target) as conn:
            schema=args.schema.read_text(encoding='utf-8-sig');schema='\n'.join(line for line in schema.splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema);conn.execute('SET search_path TO public')
            columns,before=snapshot(conn);conn.execute(migration);conn.execute(migration);assert snapshot(conn,columns)[1]==before
            assert conn.execute("SELECT has_function_privilege('public','hooklight_create_manual_organization_profile(uuid,uuid,text,text,text,text,text,text,text)','EXECUTE')").fetchone()==(False,)
            conn.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Synthetic anchor','Educación')",(anchor,))
            for actor,role in [(admin_id,'platform_admin'),(manager_id,'campaign_manager')]:
                conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(actor,role+'@example.org'))
                conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(str(uuid4()),actor,anchor,role))
            _,frozen=snapshot(conn)
            anchor_metadata=conn.execute('SELECT to_jsonb(m) FROM organization_classifications m WHERE organization_id=%s',(anchor,)).fetchone()[0]
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        from app.auth import AuthPrincipal
        from app.campaign_creation import OrganizationCreateInput, create_manual_organization
        from app.operator_repository import OperatorRepositoryError
        actor=AuthPrincipal(admin_id,'platform_admin@example.org',None,None,'platform_admin',False)
        output=BytesIO();Image.new('RGB',(240,120),'orange').save(output,format='PNG')
        payload=OrganizationCreateInput(name='Synthetic profile',industry='Educación',country='Argentina',province='Mendoza',department='Godoy Cruz',logo_data_url='data:image/png;base64,'+base64.b64encode(output.getvalue()).decode(),idempotency_key=uuid4())
        first=create_manual_organization(actor,payload);second=create_manual_organization(actor,payload)
        assert not first['replayed'] and second['replayed'] and first['organization']==second['organization']
        saved=first['organization'];assert (saved['country'],saved['province'],saved['department'])==('Argentina','Mendoza','Godoy Cruz')
        assert saved['logo_data_url']==payload.logo_data_url
        for changed in [payload.model_copy(update={'department':'Capital'}),payload.model_copy(update={'logo_data_url':None})]:
            try:create_manual_organization(actor,changed)
            except OperatorRepositoryError as error:assert error.status_code==409
            else:raise AssertionError('Changed retry accepted')
        for principal in [replace(actor,role='campaign_manager',organization_id=anchor),replace(actor,token_kind='technical')]:
            try:create_manual_organization(principal,payload)
            except OperatorRepositoryError as error:assert error.status_code==403
            else:raise AssertionError('Unauthorized creation accepted')
        legacy=OrganizationCreateInput(name='Synthetic legacy retry',idempotency_key=uuid4())
        assert not create_manual_organization(actor,legacy)['replayed'] and create_manual_organization(actor,legacy)['replayed']
        with psycopg.connect(target) as conn:
            stored=conn.execute('SELECT country,province,department,logo_data_url FROM organizations WHERE id=%s',(saved['id'],)).fetchone()
            assert stored==('Argentina','Mendoza','Godoy Cruz',payload.logo_data_url)
            after=snapshot(conn)[1]
            changed=[table for table,value in frozen.items() if table not in {'organizations','manual_organization_requests','security_audit_logs','organization_classifications','organization_classification_history'} and after[table]!=value]
            assert not changed,changed
            assert conn.execute('SELECT to_jsonb(m) FROM organization_classifications m WHERE organization_id=%s',(anchor,)).fetchone()[0]==anchor_metadata
            assert after['organization_classifications'][0]==frozen['organization_classifications'][0]+2
            assert after['organization_classification_history'][0]==frozen['organization_classification_history'][0]+2
            assert conn.execute('SELECT classification,archived FROM organization_classifications WHERE organization_id=%s',(saved['id'],)).fetchone()==('unclassified',False)
            assert conn.execute('SELECT count(*) FROM organizations').fetchone()[0]==3
        print(json.dumps({'status':'PASS','disposable_database':True,'checks':['migration twice without backfill','country/province/locality/logo persisted atomically','same-key replay preserves profile','changed profile retry rejected','unauthorized roles denied','legacy receipt compatibility','no memberships consent campaigns or sends created']}))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert re.fullmatch(r'hooklight_qa_profile_[0-9a-f]{12}',database)
            with psycopg.connect(admin_url,autocommit=True) as conn:conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))


if __name__=='__main__':main()
