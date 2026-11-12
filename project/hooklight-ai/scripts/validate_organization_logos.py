"""Logo flow on a disposable DB; guarded additive migration for LOCAL only."""
import argparse
import base64
from datetime import date, timedelta
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from PIL import Image
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from validate_organization_directory import snapshot


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--schema',type=Path)
    parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--apply-local',action='store_true')
    args=parser.parse_args()
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    migration=args.migration.read_text(encoding='utf-8-sig')
    name='schema/051_add_optional_organization_logos.sql'
    if args.apply_local:
        assert config.get('dbname')=='hooklight_app' and os.environ.get('HOOKLIGHT_ENVIRONMENT')=='local'
        with psycopg.connect(source) as conn:
            conn.execute('SELECT pg_advisory_xact_lock(742391)')
            tables=[r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
            for table in tables:conn.execute(sql.SQL('LOCK TABLE public.{} IN SHARE MODE').format(sql.Identifier(table)))
            columns,before=snapshot(conn)
            digest=hashlib.sha256(migration.encode()).hexdigest()
            stored=conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            if stored:assert stored[0]==digest,'Applied migration checksum differs'
            else:conn.execute(migration)
            assert snapshot(conn,columns)[1]==before,'Existing data changed'
            if not stored:conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'migration':name,'existing_tables_preserved':len(before),'applied':not bool(stored)}))
        return
    assert args.schema
    database='hooklight_qa_logos_'+uuid4().hex[:12]
    admin_url=make_conninfo(**{**config,'dbname':'postgres'})
    target=make_conninfo(**{**config,'dbname':database});created=False
    try:
        with psycopg.connect(admin_url,autocommit=True) as conn:
            conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        org_a,org_b,admin_id,manager_id=[str(uuid4()) for _ in range(4)]
        with psycopg.connect(target) as conn:
            schema=args.schema.read_text(encoding='utf-8-sig')
            schema='\n'.join(line for line in schema.splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            conn.execute(schema);conn.execute('SET search_path TO public')
            columns,before=snapshot(conn);conn.execute(migration)
            assert snapshot(conn,columns)[1]==before
            conn.execute(migration)
            for identity,label in [(org_a,'Synthetic A'),(org_b,'Synthetic B')]:
                conn.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,%s,'Education')",(identity,label))
            for identity,role in [(admin_id,'platform_admin'),(manager_id,'campaign_manager')]:
                conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,'Synthetic')",(identity,role+'@example.org'))
                conn.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(str(uuid4()),identity,org_a,role))
        os.environ['HOOKLIGHT_DATABASE_URL']=target;sys.path.insert(0,'/app')
        from app.auth import AuthPrincipal
        from app.models import IntakeSubmissionRequest
        from app import institutional_requests as requests
        from app import organization_directory as directory
        from app.operator_repository import OperatorRepositoryError
        actor=AuthPrincipal(admin_id,'platform_admin@example.org',None,None,'platform_admin',False)
        manager=AuthPrincipal(manager_id,'campaign_manager@example.org',org_a,'Synthetic A','campaign_manager',False)
        def logo(color):
            output=BytesIO();Image.new('RGB',(300,120),color).save(output,format='PNG')
            return 'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode()
        def body(index,with_logo=True):
            payload=dict(submission_key=str(uuid4()),organization_name='Synthetic Logo '+str(index),organization_sector='Education',
                organization_domain='example.org',organization_country='Argentina',organization_province='Mendoza',organization_department='Capital',
                contact_name='Ana Ejemplo',contact_role='Responsable',contact_email='ana@example.org',
                participants=[dict(first_name='Eva',last_name='Ejemplo',email=f'eva{index}@example.org',area='Soporte',role='Analista',age=30)],
                allowed_start_date=date.today().isoformat(),allowed_end_date=(date.today()+timedelta(days=10)).isoformat(),
                campaign_goal='Synthetic education',authorization_confirmed=True,detailed_information_opened=True,information_acknowledged=True,
                systems=[dict(name='Synthetic Portal '+str(index),sector='Education',declared_usage='Synthetic internal portal',visibility='custom_internal')])
            if with_logo:payload['organization_logo']=logo('orange' if index==1 else 'blue')
            return IntakeSubmissionRequest.model_validate(payload)
        def admit(payload,organization_id=None):
            identity=requests.receive_request(payload,payload.submission_key)['id']
            assert requests.receive_request(payload,payload.submission_key)['replayed']
            requests.review_request(actor,identity,requests.RequestDecisionInput(action='approved',expected_version=1,idempotency_key=uuid4(),notes='Synthetic review'))
            resolution=requests.RequestResolutionInput(expected_version=2,idempotency_key=uuid4(),organization_id=organization_id,
                confirmation='VINCULAR ORGANIZACIÓN' if organization_id else 'CREAR ORGANIZACIÓN')
            result=requests.resolve_request(actor,identity,resolution)
            assert requests.resolve_request(actor,identity,resolution)['replayed']
            return str(result['organization_id'])
        first=body(1);identity=requests.receive_request(first,first.submission_key)['id']
        with psycopg.connect(target) as conn:
            assert conn.execute('SELECT count(*) FROM organizations').fetchone()[0]==2
            assert conn.execute('SELECT payload->>\'organization_logo\' FROM institutional_requests WHERE id=%s',(identity,)).fetchone()[0]==first.organization_logo
        first_org=admit(first)
        first_item=directory.directory(actor,directory.Filters(search='Synthetic Logo 1'))['items'][0]
        assert first_item['logo_data_url']==first.organization_logo
        assert directory.directory(manager,directory.Filters())['total']==1
        assert not directory.directory(manager,directory.Filters(search='Synthetic Logo 1'))['items']
        second=body(2);assert admit(second,first_org)==first_org
        assert directory.directory(actor,directory.Filters(search='Synthetic Logo 1'))['items'][0]['logo_data_url']==first.organization_logo
        third=body(3,False);admit(third)
        assert directory.directory(actor,directory.Filters(search='Synthetic Logo 3'))['items'][0]['logo_data_url'] is None
        with psycopg.connect(target) as conn:
            stored=conn.execute('SELECT payload,payload_hash FROM institutional_requests WHERE id=%s',(third.submission_key,)).fetchone()
            assert 'organization_logo' not in stored[0]
            legacy=third.model_dump(mode='json',exclude={'organization_logo'})
            assert stored[1]==hashlib.sha256(json.dumps(legacy,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        for principal in [manager,AuthPrincipal(admin_id,'platform_admin@example.org',None,None,'platform_admin',False,'technical')]:
            try:
                with requests._command(principal) as conn:
                    conn.execute('SELECT hooklight_attach_request_logo(%s)',(identity,))
                raise AssertionError('Unauthorized logo admission accepted')
            except OperatorRepositoryError as error:assert error.status_code==403
        print(json.dumps({'status':'PASS','disposable':True,'checks':['additive migration twice','pending logo preserved without organization creation',
            'approval and explicit resolution propagate sanitized logo','resolution replay','existing logo retained on linking',
            'optional logo absent with stable legacy hash','directory tenant isolation','technical and non-admin rejection']}))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert database.startswith('hooklight_qa_logos_') and len(database)==31
            with psycopg.connect(admin_url,autocommit=True) as conn:conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))


if __name__=='__main__':main()
