"""Migration integration in a disposable PostgreSQL database. No live data writes."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--schema',type=Path,required=True)
    parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--retention',type=Path)
    args=parser.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL']; config=conninfo_to_dict(source)
    database='hooklight_qa_sites_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'})
    target=make_conninfo(**{**config,'dbname':database})
    migration=args.migration.read_text(encoding='utf-8-sig')
    created=False; checks=[]
    def fingerprint(c):
        return c.execute("SELECT md5(COALESCE(jsonb_agg(to_jsonb(p) ORDER BY id)::text,'')) FROM participants p").fetchone()[0]
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as c:
            schema='\n'.join(line for line in args.schema.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            c.execute(schema)
            c.execute('SET search_path=public')
            oid=str(uuid4());pid=str(uuid4());empty=str(uuid4());shared=str(uuid4())
            c.execute("INSERT INTO organizations(id,name,industry,country,province,department) VALUES(%s,'Empresa fixture','Servicios','Argentina','Mendoza','Capital'),(%s,'Datos históricos incompletos','Sin informar',NULL,NULL,NULL)",(oid,empty))
            c.execute("INSERT INTO participants(id,organization_id,name,email,consent,province,department) VALUES(%s,%s,'Persona fixture','person@example.test',true,'Santa Fe','Domicilio declarado')",(pid,oid))
            c.execute("INSERT INTO participants(id,organization_id,name,email,recipient_type,shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users) VALUES(%s,%s,'Administración','shared@example.test','shared_mailbox','Administración','single_area',2)",(shared,oid))
            c.execute('ALTER TABLE participants DROP CONSTRAINT IF EXISTS participants_organization_required')
            c.execute("INSERT INTO participants(id,name,email) VALUES('bea7e682-16d1-5539-b816-11c9ee8ecd19','Fixture huérfano 1','orphan1@example.test'),('af549480-431a-5f83-a98c-14dd9e188924','Fixture huérfano 2','orphan2@example.test')")
            c.execute('ALTER TABLE participants ADD CONSTRAINT participants_organization_required CHECK(organization_id IS NOT NULL) NOT VALID')
            c.execute("INSERT INTO mendoza_departments_geo(department,lat,lon) VALUES('Capital',-32.8895,-68.8458) ON CONFLICT DO NOTHING")
        with psycopg.connect(target) as c:
            before=fingerprint(c)
            try:
                with c.transaction():
                    c.execute(migration)
                    raise RuntimeError('induced rollback')
            except RuntimeError:pass
            assert c.execute("SELECT to_regclass('organization_sites')").fetchone()[0] is None
            assert fingerprint(c)==before
            checks.append('induced_full_migration_rollback')
            c.execute(migration)
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM organization_sites').fetchone()[0]==4
            assert c.execute('SELECT count(*) FROM participants WHERE site_id IS NULL OR organization_id IS NULL').fetchone()[0]==0
            assert c.execute('SELECT province,department FROM participants WHERE id=%s',(pid,)).fetchone()==('Santa Fe','Domicilio declarado')
            checks.extend(['default_site_for_all_organizations','all_people_and_mailboxes_assigned','consent_residence_preserved','explicit_orphan_mapping'])
            stable=fingerprint(c)
            c.execute(migration)
            assert fingerprint(c)==stable
            assert c.execute('SELECT count(*) FROM organization_sites').fetchone()[0]==4
            checks.append('idempotent_second_application')
        with psycopg.connect(target) as c:
            c.execute('UPDATE participants SET shared_mailbox_estimated_users=1 WHERE id=%s',(shared,))
            for n in (0,1001):
                try:
                    with c.transaction():c.execute('UPDATE participants SET shared_mailbox_estimated_users=%s WHERE id=%s',(n,shared))
                except psycopg.errors.CheckViolation:pass
                else:raise AssertionError('Invalid mailbox count accepted')
            checks.append('mailbox_minimum_one_database')
            first=c.execute('SELECT id FROM organization_sites WHERE organization_id=%s',(oid,)).fetchone()[0]
            other=c.execute('SELECT id FROM organization_sites WHERE organization_id=%s',(empty,)).fetchone()[0]
            try:
                with c.transaction():c.execute('UPDATE participants SET site_id=%s WHERE id=%s',(other,pid))
            except psycopg.errors.ForeignKeyViolation:pass
            else:raise AssertionError('Cross-tenant site accepted')
            checks.append('cross_tenant_fk')
            try:
                with c.transaction():
                    c.execute('DELETE FROM organization_sites WHERE organization_id=%s',(empty,))
                    c.execute('SET CONSTRAINTS ALL IMMEDIATE')
            except psycopg.errors.CheckViolation:pass
            else:raise AssertionError('Last site deleted')
            checks.append('cannot_delete_last_site')
            sid=str(uuid4())
            body={'sites':[{'id':str(first),'name':'Casa central','country':'Argentina','province':'Mendoza','department':'Capital','locality':'Ciudad de Mendoza'},
                           {'id':sid,'name':'Sin coordenadas','country':'Argentina','province':'Mendoza','department':'Desconocido','locality':'Localidad declarada'}]}
            c.execute('SELECT hooklight_materialize_sites(%s,%s::jsonb)',(oid,json.dumps(body)))
            assert c.execute('SELECT lat FROM organization_sites_geo WHERE id=%s',(first,)).fetchone()[0] is not None
            assert c.execute('SELECT lat FROM organization_sites_geo WHERE id=%s',(sid,)).fetchone()[0] is None
            checks.extend(['four_level_geography','declared_department_centroid','unknown_coordinates_stay_null'])
            try:
                with c.transaction():c.execute("INSERT INTO participants(id,organization_id,name,email) VALUES(%s,%s,'Sin sede','missing@example.test')",(uuid4(),oid))
            except psycopg.errors.CheckViolation:pass
            else:raise AssertionError('Multi-site recipient silently defaulted')
            checks.append('multi_site_requires_explicit_choice')
            old_default=c.execute('SELECT id FROM organization_sites WHERE organization_id=%s',(empty,)).fetchone()[0]
            client=str(uuid4())
            same={'sites':[{'id':client,'name':'Sede principal','country':'Argentina','province':'Mendoza','department':'Capital','locality':'Ciudad de Mendoza'}]}
            c.execute('SELECT hooklight_materialize_sites(%s,%s::jsonb)',(empty,json.dumps(same)))
            c.execute('SELECT hooklight_materialize_sites(%s,%s::jsonb)',(empty,json.dumps(same)))
            assert c.execute('SELECT count(*) FROM organization_sites WHERE organization_id=%s',(empty,)).fetchone()[0]==1
            assert c.execute('SELECT hooklight_payload_site(%s,%s::jsonb)',(empty,json.dumps({'site_id':client}))).fetchone()[0]==old_default
            checks.append('reuse_existing_site_without_rewriting_signed_client_key')
            fresh=str(uuid4());request=str(uuid4());primary=str(uuid4());secondary=str(uuid4())
            c.execute("INSERT INTO organizations(id,name,industry,country,province,department) VALUES(%s,'Ingreso multi-sede fixture','Servicios','Argentina','Mendoza','Capital')",(fresh,))
            intake={'sites':[{'id':primary,'name':'Sede principal','country':'Argentina','province':'Mendoza','department':'Capital','locality':'Ciudad de Mendoza'},
                             {'id':secondary,'name':'Sede sur','country':'Argentina','province':'Mendoza','department':'San Rafael','locality':'Ciudad de San Rafael'}],
                    'participants':[{'first_name':'Ana','last_name':'Ejemplo','email':'new-person@example.test','area':'Soporte','role':'Analista','age':'26-35','site_id':secondary,'location':'Domicilio que no debe copiarse'}],
                    'shared_mailboxes':[{'label':'Administración','email':'new-shared@example.test','area':'Soporte','usage_scope':'single_area','estimated_users':1,'site_id':primary}]}
            c.execute("INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload) VALUES(%s,%s,'Responsable sintético','Directora','owner@example.test',%s::jsonb)",(request,fresh,json.dumps(intake)))
            assert c.execute('SELECT count(*) FROM organization_sites WHERE organization_id=%s',(fresh,)).fetchone()[0]==2
            assert c.execute('SELECT site_id::text,province,department FROM participants WHERE organization_id=%s AND recipient_type=\'individual\'',(fresh,)).fetchone()==(secondary,None,None)
            assert c.execute("SELECT shared_mailbox_estimated_users FROM participants WHERE organization_id=%s AND recipient_type='shared_mailbox'",(fresh,)).fetchone()[0]==1
            assert c.execute('SELECT payload FROM intake_submissions WHERE id=%s',(request,)).fetchone()[0]==intake
            checks.extend(['real_intake_trigger_materializes_multiple_sites','individual_and_mailbox_site_persisted','signed_payload_unchanged','legacy_location_not_copied_to_residence'])
            actor=str(uuid4());key=str(uuid4());digest='a'*64
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','sites-admin@example.test','Administrador sintético')",(actor,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'platform_admin')",(uuid4(),actor,oid))
            c.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true),set_config('hooklight.command','create_organization',true)",(actor,))
            profile_args=(actor,key,digest,'Alta manual con localidad','Servicios','Argentina','Mendoza','Godoy Cruz',None)
            result=c.execute('SELECT hooklight_create_manual_organization_profile(%s,%s,%s,%s,%s,%s,%s,%s,%s)',profile_args).fetchone()[0]
            completed=c.execute('SELECT hooklight_complete_manual_site(%s,%s,%s,%s)',(actor,key,'Ciudad de Godoy Cruz',digest)).fetchone()[0]
            assert completed['locality']=='Ciudad de Godoy Cruz'
            replay=c.execute('SELECT hooklight_create_manual_organization_profile(%s,%s,%s,%s,%s,%s,%s,%s,%s)',profile_args).fetchone()[0]
            assert replay['replayed'] and replay['organization']['locality']=='Ciudad de Godoy Cruz'
            assert c.execute('SELECT locality,legacy_incomplete FROM organization_sites WHERE organization_id=%s',(result['organization']['id'],)).fetchone()==('Ciudad de Godoy Cruz',False)
            checks.append('manual_profile_locality_and_exact_replay')
            c.execute("SELECT set_config('hooklight.actor_user_id','',true)")
            # RLS remains forced; a tenant context cannot see another tenant's sites.
            c.execute('SET LOCAL ROLE hooklight_rls_runtime')
            c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(oid,))
            assert c.execute('SELECT count(*) FROM organization_sites WHERE organization_id=%s',(empty,)).fetchone()[0]==0
            checks.append('rls_cross_tenant_read_blocked')
        if args.retention:
            with psycopg.connect(target) as c:
                source=args.retention.read_text(encoding='utf-8-sig')
                for name in ('hooklight_retention_scrub','hooklight_anonymize_expired'):
                    definition=re.search(r'CREATE OR REPLACE FUNCTION '+name+r'\(.*?\$\$;',source,re.S)
                    assert definition,name
                    c.execute(definition[0])
                c.execute(migration)
                original={'name':'Ana','site':{'name':'Sede Ana','locality':'Ana'},'locality':'Ana'}
                scrubbed=c.execute('SELECT hooklight_retention_scrub(%s::jsonb,%s::jsonb)',(json.dumps(original),json.dumps([['Ana','Destinatario anónimo']]))).fetchone()[0]
                assert scrubbed['name']=='Destinatario anónimo' and scrubbed['site']==original['site'] and scrubbed['locality']=='Ana'
                checks.append('retention_scrub_preserves_workplace_dimensions')
        print(json.dumps({'status':'PASS','checks':checks,'migration_sha256':hashlib.sha256(migration.encode()).hexdigest(),'live_database_writes':False},ensure_ascii=False))
    finally:
        if created:
            with psycopg.connect(admin,autocommit=True) as c:
                c.execute(sql.SQL('DROP DATABASE {} WITH(FORCE)').format(sql.Identifier(database)))


if __name__=='__main__':main()
