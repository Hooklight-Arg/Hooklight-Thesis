"""Arma la base E2E desde cero: roles, migraciones del repo y cuentas demo.

Solo acepta el cluster exclusivo de QA nativo (127.0.0.1:25490/hooklight_e2e).
"""
import argparse
import hashlib
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

PERMITIDA = ('127.0.0.1', 25490, '/hooklight_e2e')
ROLES = ('hooklight_rls_runtime', 'hooklight_research_runtime', 'hooklight_system_data_reader')


def base_permitida(url):
    partes = urlsplit(url)
    if (partes.hostname, partes.port, partes.path) != PERMITIDA:
        raise SystemExit(f'Base no permitida para E2E: {partes.hostname}:{partes.port}{partes.path}')


def crear_roles(db):
    for rol in ROLES:
        extra = ' NOREPLICATION' if rol == 'hooklight_system_data_reader' else ''
        db.execute(f"""DO $$ BEGIN CREATE ROLE {rol} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT{extra} NOBYPASSRLS;
                     EXCEPTION WHEN duplicate_object THEN NULL; END $$;""")
    db.execute(f"GRANT {', '.join(ROLES)} TO hooklight")


def migrar(db, producto):
    db.execute('CREATE TABLE IF NOT EXISTS hooklight_schema_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())')
    aplicadas = 0
    for tipo in ('schema', 'views'):
        for archivo in sorted((producto / 'project/sql' / tipo).glob('*.sql')):
            nombre = f'{tipo}/{archivo.name}'
            sql = archivo.read_text(encoding='utf-8').replace('\r\n', '\n')
            huella = hashlib.sha256(sql.encode('utf-8')).hexdigest()
            try:
                with db.transaction():
                    db.execute(sql)
                    db.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES (%s,%s)', (nombre, huella))
            except Exception as error:
                raise SystemExit(f'Falló la migración {nombre}: {error}')
            aplicadas += 1
    return aplicadas


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--producto', type=Path, required=True)
    parser.add_argument('--cuentas', type=Path, required=True)
    args = parser.parse_args()
    url = os.environ['HOOKLIGHT_DATABASE_URL']
    base_permitida(url)
    with psycopg.connect(url, autocommit=True) as db:
        crear_roles(db)
        total = migrar(db, args.producto)
    print(f'Migraciones aplicadas: {total}')
    script = args.producto / 'project/hooklight-ai/scripts/crear_cuentas_demo.py'
    subprocess.run([sys.executable, str(script), '--salida', str(args.cuentas),
                    '--api', 'http://127.0.0.1:8010', '--web', 'http://127.0.0.1:8765', '--regenerar'],
                   check=True, cwd=args.producto / 'project/hooklight-ai/api',
                   env={**os.environ, 'PYTHONPATH': str(args.producto / 'project/hooklight-ai/api')})


if __name__ == '__main__':
    main()
