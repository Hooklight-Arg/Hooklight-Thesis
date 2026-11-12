"""Additive LOCAL metrics installation with rollback fixtures and row preservation."""
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql


def main():
    assert os.environ['HOOKLIGHT_ENVIRONMENT'] == 'local'
    migration = Path('/tmp/054_add_age_band_metrics.sql').read_text(encoding='utf-8-sig')
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as c:
        assert c.execute('SELECT current_database()').fetchone()[0] == 'hooklight_app'
        c.execute("SET LOCAL lock_timeout='5s'")
        # Lock relevant source tables briefly; no source record is changed.
        tables = ['participants','organizations','campaigns','events','deliveries','intake_submissions','institutional_requests','campaign_authorizations']
        tables = [t for t in tables if c.execute('SELECT to_regclass(%s)',('public.'+t,)).fetchone()[0]]
        def snapshot():
            return {t:c.execute(sql.SQL("SELECT count(*), md5(COALESCE(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,'')) FROM {} t").format(sql.Identifier(t))).fetchone() for t in tables}
        for t in tables: c.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE').format(sql.Identifier(t)))
        before = snapshot()
        c.execute(migration)
        c.execute(migration)  # Idempotent DDL.
        assert snapshot() == before
        pairs = [('18','18-25'),('25','18-25'),('26','26-35'),('35','26-35'),('36','36-45'),('45','36-45'),('46','46-55'),('55','46-55'),('56','56+'),('100','56+'),('101',None),('unknown',None),('17',None)]
        pairs += [(v,v) for v in ['18-25','26-35','36-45','46-55','56+']]
        for value,expected in pairs:
            assert c.execute('SELECT public.hooklight_age_band(%s)',(value,)).fetchone()[0] == expected
        # Isolated schema exercises counts, shared exclusion and tenant consistency.
        schema='hooklight_qa_bands_'+uuid4().hex[:12]
        c.execute('SAVEPOINT age_fixtures')
        c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        c.execute(sql.SQL('SET LOCAL search_path TO {}, public').format(sql.Identifier(schema)))
        c.execute('CREATE TABLE participants(id TEXT,organization_id TEXT,age_range TEXT,recipient_type TEXT)')
        c.execute('CREATE TABLE campaigns(id TEXT,organization_id TEXT)')
        c.execute('CREATE TABLE events(user_id TEXT,campaign_id TEXT,event_type TEXT)')
        c.execute(migration.replace('public.',schema+'.'))
        c.execute("INSERT INTO participants VALUES('a','org','26-35','individual'),('b','org','30','individual'),('s','org',NULL,'shared_mailbox'),('foreign','else','18-25','individual')")
        c.execute("INSERT INTO campaigns VALUES('campaign','org')")
        c.execute("INSERT INTO events VALUES('a','campaign','sent'),('a','campaign','open'),('a','campaign','click'),('a','campaign','click'),('b','campaign','sent'),('b','campaign','click'),('s','campaign','sent'),('foreign','campaign','sent')")
        rows=c.execute('SELECT age_band,sent_users,open_users,click_users FROM anonymized_age_metrics').fetchall()
        assert rows == [('26-35',2,2,2)],rows
        assert c.execute("SELECT reloptions FROM pg_class WHERE oid='anonymized_age_metrics'::regclass").fetchone()[0] == ['security_invoker=true']
        c.execute('ROLLBACK TO SAVEPOINT age_fixtures')
        # The exact panel query, with Grafana macros expanded for a readonly SQL check.
        dashboard=json.loads(Path('/tmp/Hooklight-Dashboard.json').read_text(encoding='utf-8-sig'))
        query=next(p for p in dashboard['panels'] if p['id']==22)['targets'][0]['rawSql']
        query=query.replace('$__timeFilter(ef.event_time)','TRUE')
        for name in ['campaign','country','browser','department']:query=query.replace('${'+name+':raw}','__all')
        c.execute(query).fetchall()
        assert snapshot() == before
        name='schema/054_add_age_band_metrics.sql'
        digest=hashlib.sha256(migration.encode()).hexdigest()
        if c.execute("SELECT to_regclass('public.hooklight_schema_migrations')").fetchone()[0]:
            prior=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
            assert prior is None or prior[0]==digest
            if not prior:c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
    print(json.dumps({'status':'PASS','existing_tables_preserved':len(tables),'bands_checked':len(pairs),'aggregate_counts':True,'shared_excluded':True,'tenant_consistent':True,'grafana_query':True,'source_records_changed':0}))


if __name__ == '__main__': main()
