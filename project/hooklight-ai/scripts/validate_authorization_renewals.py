"""Renewal lifecycle in a disposable database, or additive LOCAL installation."""
import argparse
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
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

sys.path.insert(0,str(Path(__file__).resolve().parent))


def snapshot(c):
    result={}
    for table, in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall():
        result[table]=c.execute(sql.SQL("SELECT count(*),md5(COALESCE(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,'')) FROM {} t").format(sql.Identifier(table))).fetchone()
    return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--schema',type=Path);parser.add_argument('--migration',required=True,type=Path);parser.add_argument('--apply-local',action='store_true');args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source);migration=args.migration.read_text(encoding='utf-8-sig')
    if args.apply_local:
        assert config['dbname']=='hooklight_app'
        with psycopg.connect(source) as c:
            c.execute("SET LOCAL lock_timeout='5s'");c.execute('SELECT pg_advisory_xact_lock(742391)')
            # Compare every pre-existing column, excluding only the migration receipt itself.
            tables={}
            for table,column in c.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name IN(SELECT tablename FROM pg_tables WHERE schemaname='public') ORDER BY table_name,ordinal_position"):
                tables.setdefault(table,[]).append(column)
            def old_rows():
                return {t:c.execute(sql.SQL("SELECT md5(COALESCE(jsonb_agg(to_jsonb(q) ORDER BY to_jsonb(q)::text)::text,'')) FROM(SELECT {} FROM {}) q").format(sql.SQL(',').join(map(sql.Identifier,cols)),sql.Identifier(t))).fetchone()[0] for t,cols in tables.items()}
            for t in tables:c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(t)))
            before=old_rows();name='schema/053_create_authorization_renewals.sql';digest=hashlib.sha256(migration.encode()).hexdigest()
            prior=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            if prior:assert prior[0]==digest
            else:c.execute(migration)
            assert old_rows()==before
            if not prior:c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        print(json.dumps({'status':'PASS','installed':not bool(prior),'existing_tables_preserved':len(tables)}));return
    assert args.schema
    database='hooklight_qa_renewal_'+uuid4().hex[:12];admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':database});created=False
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as c:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            c.execute(schema);c.execute('SET search_path=public');c.execute('SET row_security=on');c.execute(migration);first=snapshot(c);c.execute(migration);assert snapshot(c)==first
            oid,uid=str(uuid4()),str(uuid4())
            c.execute("INSERT INTO organizations(id,name,industry,country,province,department) VALUES(%s,'Cooperativa Ejemplo','Educación','Argentina','Mendoza','Capital')",(oid,))
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','admin@example.org','Admin sintético')",(uid,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(str(uuid4()),uid,oid))
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        from app.auth import AuthPrincipal
        from app.models import IntakeSubmissionRequest
        from app.institutional_requests import receive_request,review_request,resolve_request,request_detail,RequestDecisionInput,RequestResolutionInput
        from app.authorization_renewals import issue_link,load_link,submit_renewal,RenewalInput,SECTIONS
        from app.operator_repository import OperatorRepositoryError
        actor=AuthPrincipal(uid,'admin@example.org',None,None,'platform_admin',False)
        from fastapi.testclient import TestClient
        from app.main import app
        from app.auth import require_operator_read_access
        app.dependency_overrides[require_operator_read_access]=lambda:actor
        client=TestClient(app)
        p=dict(organization_name='Cooperativa Ejemplo',organization_sector='Educación',organization_country='Argentina',organization_province='Mendoza',organization_department='Capital',organization_domain=None,organization_domains=[],email_setup_type='external_service',recipient_mode='mixed',contact_name='Ana Ejemplo',contact_role='Directora',contact_email='ana@example.org',campaign_goal='Concientización',participants=[dict(first_name='Eva',last_name='Ejemplo',email='eva@example.org',area='Soporte',role='Analista',age=30)],shared_mailboxes=[dict(label='Mesa de ayuda',email='mesa@example.org',area='Soporte',usage_scope='single_area',estimated_users=3)],systems=[dict(name='Portal Ejemplo',sector='Educación',declared_usage='Portal de uso interno',visibility='commercial_internal_use')],allowed_start_date=(date.today()+timedelta(days=1)).isoformat(),allowed_end_date=(date.today()+timedelta(days=7)).isoformat(),authorization_confirmed=True,detailed_information_opened=True,information_acknowledged=True)
        rid=str(uuid4());receive_request(IntakeSubmissionRequest.model_validate(p),rid)
        review_request(actor,rid,RequestDecisionInput(action='approved',expected_version=1,idempotency_key=uuid4()))
        resolve_request(actor,rid,RequestResolutionInput(expected_version=2,idempotency_key=uuid4(),organization_id=oid,confirmation='VINCULAR ORGANIZACIÓN'))
        with psycopg.connect(target) as c:
            frozen=c.execute('SELECT to_jsonb(a) FROM organization_authorizations a WHERE id=%s',(rid,)).fetchone()[0]
            people=c.execute('SELECT id::text,email FROM participants WHERE organization_id=%s ORDER BY email',(oid,)).fetchall();assert len(people)==2
        def draft():
            response=client.post('/v1/operator/organizations/'+oid+'/renewal-link');assert response.status_code==200,response.text
            link=response.json();header='Renewal '+link['url'].split('=')[1]
            response=client.get('/intake/renewal',headers={'Authorization':header});assert response.status_code==200,response.text
            assert response.headers['cache-control']=='no-store';base=response.json()['baseline'];body=deepcopy(base)
            body.update(submission_key=str(uuid4()),allowed_start_date=(date.today()+timedelta(days=8)).isoformat(),allowed_end_date=(date.today()+timedelta(days=15)).isoformat(),confirmations={k:'same' for k in [*SECTIONS,'recipient_count']},authorization_confirmed=True,information_acknowledged=True,detailed_information_opened=True,instrument_reviewed=True,final_signature_confirmation=True)
            return header,body
        header,body=draft()
        response=client.post('/intake/renewal/preview',headers={'Authorization':header},json=body);assert response.status_code==200,response.text
        assert response.json()['changes']==[] and response.json()['period']['after']['allowed_start_date']==body['allowed_start_date']
        response=client.post('/intake/renewal',headers={'Authorization':header},json=body);assert response.status_code==200,response.text
        submitted=response.json();nrid=submitted['submission_id'];assert submitted['renewal']['label']=='Renovación sin cambios'
        assert load_link(header)['already_submitted']
        assert submit_renewal(header,RenewalInput.model_validate(body))['submission_id']==nrid
        changed=deepcopy(body);changed['allowed_end_date']=(date.today()+timedelta(days=16)).isoformat()
        try:submit_renewal(header,RenewalInput.model_validate(changed))
        except OperatorRepositoryError as e:assert e.status_code==409
        else:raise AssertionError('Changed retry admitted')
        with psycopg.connect(target) as c:
            assert c.execute('SELECT authorization_confirmed FROM organization_authorizations WHERE id=%s',(nrid,)).fetchone()==(False,)
            assert c.execute('SELECT count(*) FROM participants WHERE organization_id=%s',(oid,)).fetchone()==(2,)
        decision=RequestDecisionInput(action='approved',expected_version=1,idempotency_key=uuid4());assert review_request(actor,nrid,decision)==review_request(actor,nrid,decision)
        assert request_detail(actor,nrid)['state']=='linked'
        header,body=draft();old_id=body['participants'][0]['participant_id'];old_shared=body['shared_mailboxes'][0]['participant_id']
        body['participants'][0]['email']='eva@example.com';body['shared_mailboxes']=[];body['recipient_mode']='individual'
        body.update(organization_domains=['example.com'],organization_domain='example.com',email_setup_type='mixed')
        body['participants'].append(dict(first_name='Luz',last_name='Ejemplo',email='luz@example.net',area='Soporte',role='Analista',age=31))
        body['systems']=[dict(name='Sistema Nuevo',sector='Educación',declared_usage='Sistema de uso interno',visibility='commercial_internal_use')]
        body['confirmations'].update(recipient_data='update',recipient_count='update',systems='update',addresses='update')
        submitted=submit_renewal(header,RenewalInput.model_validate(body));assert submitted['renewal']['scope_changed'];nrid=submitted['submission_id']
        review_request(actor,nrid,RequestDecisionInput(action='approved',expected_version=1,idempotency_key=uuid4()))
        with psycopg.connect(target) as c:
            assert c.execute('SELECT email,is_active FROM participants WHERE id=%s',(old_id,)).fetchone()==('eva@example.com',True)
            assert c.execute('SELECT organization_domains,email_setup_type FROM organizations WHERE id=%s',(oid,)).fetchone()==(['example.com'],'mixed')
            assert c.execute('SELECT consent,is_active FROM participants WHERE id=%s',(old_shared,)).fetchone()==(False,False)
            assert c.execute('SELECT to_jsonb(a) FROM organization_authorizations a WHERE id=%s',(rid,)).fetchone()[0]==frozen
            assert c.execute('SELECT count(*) FROM organization_authorizations WHERE organization_id=%s',(oid,)).fetchone()==(3,)
            assert c.execute('SELECT count(*) FROM campaigns').fetchone()==(0,)
            assert c.execute('SELECT count(*) FROM campaign_deliveries').fetchone()==(0,)
            assert c.execute('SELECT count(*) FROM company_systems WHERE organization_id=%s AND is_active',(oid,)).fetchone()==(1,)
        header,body=draft()
        with psycopg.connect(target) as c:c.execute("UPDATE organizations SET name='Cambio concurrente' WHERE id=%s",(oid,))
        try:submit_renewal(header,RenewalInput.model_validate(body))
        except OperatorRepositoryError as e:assert e.status_code==409
        else:raise AssertionError('Stale renewal admitted')
        for invalid_actor in [replace(actor,role='analyst'),replace(actor,token_kind='technical')]:
            try:issue_link(invalid_actor,oid)
            except OperatorRepositoryError as e:assert e.status_code==403
            else:raise AssertionError('Unauthorized link issued')
        assert client.get('/intake/renewal').status_code==404
        assert client.get('/intake/renewal',headers={'Authorization':'Renewal unavailable-token'}).status_code==404
        app.dependency_overrides.clear()
        print(json.dumps({'status':'PASS','disposable_database':True,'checks':['migration idempotency','private preload','fresh authorization pending review','same-key replay','changed-key replay denied','single approval with idempotency','email updated with stable recipient ID','removed mailbox inactive','systems replaced without deletion','previous authorization byte-for-byte preserved','stale source rejected','human administrator required','zero campaigns and sends']}))
    except Exception as e:
        if e.__cause__:print('Diagnostic:',repr(e.__cause__))
        raise
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        if created:
            assert re.fullmatch('hooklight_qa_renewal_[0-9a-f]{12}',database)
            with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))


if __name__=='__main__':main()
