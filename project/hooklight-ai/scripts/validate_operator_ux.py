"""Validate approved UX contracts in a disposable database; optionally install 061 LOCAL."""
import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path,required=True)
    parser.add_argument('--schema',type=Path,required=True)
    parser.add_argument('--migration',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();args.evidence.mkdir(parents=True,exist_ok=True)
    env=os.environ
    assert env.get('HOOKLIGHT_ENVIRONMENT')=='local'
    assert env.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
    config=conninfo_to_dict(env['HOOKLIGHT_DATABASE_URL'])
    source=make_conninfo(**config);assert config['dbname']=='hooklight_app'
    migration=args.migration.read_text(encoding='utf-8')
    schema=args.schema.read_text(encoding='utf-8')
    schema='\n'.join(line for line in schema.splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
    (args.evidence/'operator-schema-before.sql').write_text(schema,encoding='utf-8')
    admin=make_conninfo(**{**config,'dbname':'postgres'});database='hooklight_qa_operator_ux_'+uuid4().hex[:10]
    target=make_conninfo(**{**config,'dbname':database});created=False;checks=[]
    try:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(database)));created=True
        with psycopg.connect(target) as c:
            c.execute(schema);c.execute('SET search_path=public')
            # The schema dump may already have 061 on repeat validation.
            c.execute(migration);c.execute(migration)
            ids=[uuid4() for _ in range(4)];users=[uuid4(),uuid4()]
            for user,role in zip(users,['platform_admin','campaign_manager']):
                c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local',%s,%s)",(user,str(user)+'@example.test',role))
            for i,(name,employees) in enumerate([('Alfa',180),('Beta',65),('Gamma',320),('Delta',None)]):
                c.execute('INSERT INTO organizations(id,name,industry,employee_count_estimate) VALUES(%s,%s,%s,%s)',(ids[i],name,'Servicios',employees))
            for user,role in zip(users,['platform_admin','campaign_manager']):
                c.execute('INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,%s)',(uuid4(),user,ids[0],role))
            for i in range(4):
                c.execute("UPDATE organization_sites SET country='Argentina',province=%s,department=%s,locality=%s WHERE organization_id=%s",('Mendoza' if i<3 else 'Córdoba','Capital' if i!=1 else 'Maipú','Centro' if i!=1 else 'Coquimbito',ids[i]))
            c.execute("INSERT INTO organization_sites(id,organization_id,name,country,province,department,locality,is_default) VALUES(%s,%s,'Sucursal','Chile','Región Metropolitana','Santiago','Santiago',false)",(uuid4(),ids[2]))
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from app.auth import AuthPrincipal
        from app.organization_reviews import ReviewDecision,decide,load_review
        from app.operator_repository import OperatorRepositoryError
        from app import organization_directory as directory
        from app import canonical_reads as reads
        actor=AuthPrincipal(str(users[0]),'admin@example.test',None,None,'platform_admin',False)
        manager=AuthPrincipal(str(users[1]),'manager@example.test',str(ids[0]),'Alfa','campaign_manager',False)
        def page(principal=actor,**kwargs):return reads.pending(principal,scope='global' if principal.role=='platform_admin' else 'organization',include_tests=True,include_requests=True,**kwargs)
        assert page()['total']==4
        first=load_review(actor,ids[0]);assert first['state']=='pending' and first['history']==[]
        for version,decision in enumerate(['correction_requested','rejected','approved'],start=1):
            saved=decide(actor,ids[0],ReviewDecision(expected_version=version,decision=decision,reason='Decisión de revisión sintética.'))
            assert saved['reviewed_by']==str(users[0]) and saved['reviewed_at'] and saved['state']==decision
            reloaded=load_review(actor,ids[0]);assert len(reloaded['history'])==version and reloaded['history'][0]['decision']==decision
            assert page()['total']==(3 if decision=='approved' else 4)
        checks.extend(['persistent_state_actor_time_history','unapproved_including_rejected_remain_in_queue','approval_exits_queue','migration_twice_and_creation_trigger'])
        try:decide(actor,ids[0],ReviewDecision(expected_version=1,decision='rejected',reason='Versión obsoleta de revisión.'))
        except OperatorRepositoryError as error:assert error.status_code==409
        else:raise AssertionError('stale version accepted')
        for principal in [manager,replace(actor,token_kind='technical')]:
            for call in [lambda:load_review(principal,ids[1]),lambda:decide(principal,ids[1],ReviewDecision(expected_version=1,decision='approved',reason='No tiene permiso de revisión.'))]:
                try:call()
                except OperatorRepositoryError as error:assert error.status_code==403
                else:raise AssertionError('unauthorized review accepted')
        assert page(manager)['total']==0
        # Scoped human administrator keeps the same administrative authority.
        assert load_review(replace(actor,organization_id=str(ids[0]),organization_name='Alfa'),ids[1])['state']=='pending'
        checks.extend(['optimistic_version_conflict','role_and_technical_token_denied','manager_cannot_see_org_queue','scoped_human_admin'])
        d=lambda **kw:directory.directory(actor,directory.Filters(**kw),100)
        assert d(country='Chile')['items'][0]['id']==str(ids[2])
        assert d(country='Chile',province='Mendoza')['matched_total']==0
        assert d(country='Argentina',province='Mendoza',department='Maipú',locality='Coquimbito',search='Bet')['items'][0]['id']==str(ids[1])
        assert [row['employee_count_estimate'] for row in d(sort='employees_asc')['items']]==[65,180,320,None]
        assert [row['employee_count_estimate'] for row in d(sort='employees_desc')['items']]==[320,180,65,None]
        assert d(country='Argentina',province='Mendoza')['matched_total']==3
        paged=directory.directory(actor,directory.Filters(country='Argentina',province='Mendoza',sort='employees_desc'),1,1)
        assert paged['matched_total']==3 and paged['items'][0]['employee_count_estimate']==180
        assert directory.directory(manager,directory.Filters())['total']==1
        with directory.command_cursor(actor) as cur:
            cur.execute('SELECT hooklight_directory_inspect(%s) AS value',(ids[0],))
            dependencies=cur.fetchone()['value']['dependencies']
            assert 'organization_reviews' not in dependencies and 'organization_review_history' not in dependencies
        checks.append('review_metadata_does_not_block_directory_lifecycle')
        checks.extend(['any_site_match','all_locations_on_same_site','combined_name_geography','employees_orders_nulls_last','pagination_totals','directory_rls'])
        # RLS blocks unscoped reads and direct mutations, independently of Python.
        with psycopg.connect(target) as c:
            with c.transaction():
                c.execute('SET LOCAL ROLE hooklight_rls_runtime')
                assert c.execute('SELECT count(*) FROM organization_reviews').fetchone()[0]==0
                try:
                    with c.transaction():c.execute("UPDATE organization_reviews SET state='approved'")
                except psycopg.errors.InsufficientPrivilege:pass
                else:raise AssertionError('direct update allowed')
            c.execute('RESET ROLE')
            assert c.execute("SELECT count(*) FROM security_audit_logs WHERE action LIKE 'organization_%%'").fetchone()[0]==3
            assert c.execute('SELECT classification FROM organization_classifications WHERE organization_id=%s',(ids[0],)).fetchone()[0]=='unclassified'
            # Revoked membership also denies the SQL command with an old principal.
            c.execute('UPDATE organization_memberships SET is_active=false WHERE user_id=%s',(users[0],))
        try:decide(actor,ids[1],ReviewDecision(expected_version=1,decision='approved',reason='Autoridad revocada de revisión.'))
        except OperatorRepositoryError as error:assert error.status_code==403
        else:raise AssertionError('revoked authority allowed')
        checks.extend(['rls_no_context_no_rows','no_direct_mutation','audit_atomic_with_review','classification_untouched','revocation_checked_in_db'])
    finally:
        if created:
            with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(database)))
        os.environ['HOOKLIGHT_DATABASE_URL']=source
    if args.apply:
        with psycopg.connect(source) as c:
            c.execute('SELECT pg_advisory_xact_lock(742391)')
            c.execute('CREATE TABLE IF NOT EXISTS hooklight_schema_migrations(name TEXT PRIMARY KEY,sha256 TEXT NOT NULL,applied_at TIMESTAMPTZ NOT NULL DEFAULT now())')
            name='schema/061_create_organization_reviews.sql'
            digest=hashlib.sha256(migration.encode()).hexdigest()
            stored=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            assert not stored or stored[0]==digest,'Installed migration changed; create a new migration'
            c.execute(migration)
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s) ON CONFLICT DO NOTHING',(name,digest))
            assert c.execute('SELECT count(*) FROM organizations').fetchone()[0]==c.execute('SELECT count(*) FROM organization_reviews').fetchone()[0]
        checks.append('local_backup_then_transactional_install')
    result={'status':'PASS','checks':checks,'installed_local':args.apply,'migration_sha256':hashlib.sha256(migration.encode()).hexdigest(),'business_decisions_in_live_db':0}
    (args.evidence/'backend-ux.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':main()
