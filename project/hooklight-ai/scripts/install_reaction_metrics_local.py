"""Bounded LOCAL installer: new aggregate view and two source files, no business writes."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
from datetime import datetime, timezone

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

FILES = ['app/campaign_metrics.py', 'app/final_report.py']
NAME = 'schema/059_create_campaign_reaction_metrics.sql'


def snapshot(conn, tables):
    return {table: conn.execute(sql.SQL("SELECT count(*),md5(COALESCE(string_agg(to_jsonb(r)::text,E'\\n' ORDER BY to_jsonb(r)::text),'')) FROM public.{} r").format(sql.Identifier(table))).fetchone()
            for table in tables}


def main():
    assert os.environ.get('HOOKLIGHT_ENVIRONMENT') == 'local'
    assert os.environ.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED') == 'false'
    url = os.environ['HOOKLIGHT_DATABASE_URL']
    assert conninfo_to_dict(url)['dbname'] == 'hooklight_app'
    with tarfile.open(sys.argv[1]) as archive:
        source = {name: archive.extractfile(name).read() for name in FILES+[NAME]}
        baseline = {name: archive.extractfile('before/'+name).read() for name in FILES}
    for name in FILES:
        compile(source[name], name, 'exec')
        expected = [value.decode().replace('\r\n','\n') for value in (baseline[name], source[name])]
        assert (Path('/app')/name).read_text().replace('\r\n','\n') in expected, 'Runtime differs from reviewed source: '+name
    backup = Path('/tmp/hooklight-reaction-backup-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    backup.mkdir()
    for name in FILES:
        dest = backup/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path('/app')/name, dest)
    digest = hashlib.sha256(source[NAME]).hexdigest()
    with psycopg.connect(url) as conn:
        conn.execute('SELECT pg_advisory_xact_lock(742391)')
        tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'hooklight_schema_migrations' ORDER BY tablename")]
        for table in tables:
            conn.execute(sql.SQL('LOCK TABLE public.{} IN SHARE MODE').format(sql.Identifier(table)))
        before = snapshot(conn, tables)
        (backup/'data-before.json').write_text(json.dumps(before))
        stored = conn.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s', (NAME,)).fetchone()
        if stored:
            assert stored[0] == digest, 'Applied migration checksum differs'
        else:
            conn.execute(source[NAME].decode(), prepare=False)
            conn.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)', (NAME, digest))
        assert snapshot(conn, tables) == before, 'Existing table contents changed'
        assert conn.execute("SELECT reloptions FROM pg_class WHERE oid='campaign_reaction_metrics'::regclass").fetchone()[0] == ['security_invoker=true']
    for name in FILES:
        (Path('/app')/name).write_bytes(source[name])
    print(json.dumps({'status':'installed', 'business_tables_preserved':len(before),
        'business_writes':0, 'migration':NAME, 'sha256':digest, 'backup':str(backup),
        'source_hashes':{name:hashlib.sha256(source[name]).hexdigest() for name in FILES}}))


if __name__ == '__main__':
    main()
