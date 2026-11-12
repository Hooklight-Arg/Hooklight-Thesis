"""Restore the actual LOCAL backup into a disposable DB, migrate and compare old columns."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from psycopg.rows import dict_row


def main():
    p=argparse.ArgumentParser();p.add_argument('--backup',type=Path,required=True);p.add_argument('--migration',type=Path,required=True)
    p.add_argument('--apply-local',action='store_true');p.add_argument('--map-query',type=Path);args=p.parse_args()
    assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    name='hooklight_qa_sites_restore_'+uuid4().hex[:12]
    admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':name})
    created=False;migration=args.migration.read_text(encoding='utf-8-sig')
    def rows(c,table,columns):
        return c.execute(sql.SQL('SELECT {} FROM {} ORDER BY {}').format(sql.SQL(',').join(map(sql.Identifier,columns)),sql.Identifier(table),sql.SQL(',').join(map(sql.Identifier,columns)))).fetchall()
    def snapshot(c):
        result={}
        columns={}
        for table,column in c.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name IN(SELECT tablename FROM pg_tables WHERE schemaname='public') ORDER BY table_name,ordinal_position"):
            columns.setdefault(table,[]).append(column)
        for table,cols in columns.items():
            c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(table)))
            result[table]=c.execute(sql.SQL("SELECT COALESCE(jsonb_agg(to_jsonb(q) ORDER BY to_jsonb(q)::text),'[]') FROM(SELECT {} FROM {}) q").format(sql.SQL(',').join(map(sql.Identifier,cols)),sql.Identifier(table))).fetchone()[0]
        return result,columns
    def apply_and_compare(c):
        before,columns=snapshot(c)
        baselines=[]
        for oid, in c.execute('SELECT DISTINCT organization_id FROM organization_authorizations WHERE authorization_confirmed'):
            try:
                with c.transaction():baseline=c.execute('SELECT hooklight_renewal_source(%s)',(oid,)).fetchone()[0]
            except psycopg.errors.NoDataFound:continue
            baselines.append((oid,baseline))
        c.execute(migration)
        for oid,baseline in baselines:
            assert c.execute('SELECT hooklight_renewal_site_source_matches(%s,%s::jsonb)',(oid,json.dumps(baseline))).fetchone()[0], 'Unchanged legacy renewal source was invalidated'
        for table,cols in columns.items():
            current=c.execute(sql.SQL("SELECT COALESCE(jsonb_agg(to_jsonb(q) ORDER BY to_jsonb(q)::text),'[]') FROM(SELECT {} FROM {}) q").format(sql.SQL(',').join(map(sql.Identifier,cols)),sql.Identifier(table))).fetchone()[0]
            expected=before[table]
            if table=='participants':
                mapping={'bea7e682-16d1-5539-b816-11c9ee8ecd19':'fc769a55-d5a1-5400-9267-000000000001','af549480-431a-5f83-a98c-14dd9e188924':'fc769a55-d5a1-5400-9267-000000000002'}
                for row in expected:
                    if row['organization_id'] is None and row['id'] in mapping:row['organization_id']=mapping[row['id']]
            if table in {'organizations','organization_classifications','organization_classification_history'}:
                key='id' if table=='organizations' else 'organization_id'
                old_ids={r[key] for r in expected};current=[r for r in current if r[key] in old_ids]
            canonical=lambda value:sorted(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in value)
            assert canonical(current)==canonical(expected),f'Unexpected changes in {table}'
        assert c.execute('SELECT count(*) FROM participants WHERE site_id IS NULL OR organization_id IS NULL').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM organizations o WHERE NOT EXISTS(SELECT 1 FROM organization_sites s WHERE s.organization_id=o.id AND is_default)').fetchone()[0]==0
        return len(columns)
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)));created=True
        with psycopg.connect(target) as c:
            dump='\n'.join(line for line in args.backup.read_text(encoding='utf-8-sig').splitlines() if not line.startswith(('\\restrict ','\\unrestrict ')))
            c.execute(dump);c.execute('SET search_path=public')
        with psycopg.connect(target) as c:
            preserved=apply_and_compare(c)
        map_checks=None
        with psycopg.connect(target) as c:
            apply_and_compare(c)
            counts=dict(zip(('organizations','sites','participants','mailboxes'),c.execute("SELECT (SELECT count(*) FROM organizations),(SELECT count(*) FROM organization_sites),(SELECT count(*) FROM participants),(SELECT count(*) FROM participants WHERE recipient_type='shared_mailbox')").fetchone()))
            if args.map_query:
                query=args.map_query.read_text(encoding='utf-8-sig').replace('$__timeFrom()',"'2020-01-01T00:00:00Z'").replace('$__timeTo()',"'2030-01-01T00:00:00Z'")
                total=located=unlocated=0
                for oid, in c.execute('SELECT id::text FROM organizations'):
                    rendered=re.sub(r'\$\{(\w+):sqlstring\}',lambda m:"'"+(oid if m[1]=='organization' else '__all')+"'",query)
                    with c.cursor(row_factory=dict_row) as cur:
                        cur.execute(rendered);data=cur.fetchall()
                    expected=c.execute('SELECT count(*) FROM organization_sites WHERE organization_id=%s',(oid,)).fetchone()[0]
                    assert len(data)==expected
                    for row in data:
                        assert 0<=row['Con clic']<=row['Con envío']
                        assert row['Tasa de clic (%)'] is None if row['Con envío']==0 else 0<=row['Tasa de clic (%)']<=100
                        assert (row['lat'] is None)==(row['lon'] is None)
                        located+=row['lat'] is not None;unlocated+=row['lat'] is None
                    total+=len(data)
                map_checks={'sites':total,'located':located,'unlocated':unlocated,'rates_and_denominators_valid':True}
            delivery=c.execute('SELECT d.id,d.site_snapshot,d.organization_id,d.participant_id FROM campaign_deliveries d WHERE d.site_snapshot IS NOT NULL LIMIT 1').fetchone()
            if delivery:
                try:
                    with c.transaction():
                        sid=uuid4()
                        c.execute("INSERT INTO organization_sites(id,organization_id,name,country,province,department,locality) VALUES(%s,%s,'Traslado fixture','Argentina','Mendoza','San Rafael','Ciudad de San Rafael')",(sid,delivery[2]))
                        c.execute('UPDATE participants SET site_id=%s WHERE id=%s',(sid,delivery[3]))
                        assert c.execute('SELECT site_snapshot FROM campaign_deliveries WHERE id=%s',(delivery[0],)).fetchone()[0]==delivery[1]
                        raise RuntimeError('rollback synthetic recipient move')
                except RuntimeError:pass
        installed=False
        if args.apply_local:
            assert config['dbname']=='hooklight_app'
            with psycopg.connect(source) as c:
                c.execute("SET LOCAL lock_timeout='5s'");c.execute('SELECT pg_advisory_xact_lock(742391)')
                receipt='schema/060_create_organization_sites.sql';digest=hashlib.sha256(migration.encode()).hexdigest()
                prior=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(receipt,)).fetchone()
                if prior:assert prior[0]==digest
                else:
                    apply_and_compare(c)
                    c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(receipt,digest));installed=True
        print(json.dumps({'status':'PASS','backup_restore_verified':True,'old_tables_compared':preserved,'twice_migrated':True,'counts':counts,'map':map_checks,'historical_delivery_snapshot_preserved_on_move':bool(delivery),'installed_local':installed,'migration_sha256':hashlib.sha256(migration.encode()).hexdigest()}))
    finally:
        if created:
            with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE {} WITH(FORCE)').format(sql.Identifier(name)))


if __name__=='__main__':main()
