"""Corre los tests de PostgreSQL de la suite existente (los que se saltean sin base).

Cada familia de tests exige su propia base descartable (usuario, puerto y nombre fijos en el test).
Acá se crea cada una desde cero con PostgreSQL portátil y todas las migraciones del producto,
se corre su archivo de pytest y se apaga el cluster. Nunca toca LOCAL.

Uso: python suite_postgres.py --producto <raíz> --herramientas <datos-locales/qa-nativo> --salida <carpeta>
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from preparar_base import crear_roles, migrar  # noqa: E402

import psycopg  # noqa: E402

# puerto, usuario, bases, archivos de test, variables de entorno (con {dsn:<base>})
FAMILIAS = [
    (55487, 'addons_qa', ['hooklight_addons_qa'], ['tests/planes/test_subscription_addons_postgres.py'],
     {'HOOKLIGHT_ADDONS_TEST_DSN': 'hooklight_addons_qa'}),
    (55485, 'contacto_qa', ['hooklight_contacto_qa'], ['tests/planes/test_public_contact_postgres.py'],
     {'HOOKLIGHT_CONTACT_TEST_DSN': 'hooklight_contacto_qa'}),
    (25588, 'planes_qa', ['hooklight_planes_tramos_qa'], ['tests/planes/test_company_standalone_postgres.py'],
     {'HOOKLIGHT_COMPANY_PRICING_TEST_DSN': 'hooklight_planes_tramos_qa'}),
    (55489, 'hooklight', ['hooklight_embudo_qa', 'hooklight_qa_salvaguardas', 'hooklight_bloqueo_qa'],
     ['tests/metricas/test_funnel_postgres.py', 'tests/metricas/test_funnel_dashboard.py', 'tests/metricas/test_funnel_filters.py',
      'tests/metricas/test_funnel_journey.py', 'tests/metricas/test_funnel_weekly.py', 'tests/campanas/test_campaign_safeguards.py',
      'tests/acceso/test_login_lockout_postgres.py'],
     {'HOOKLIGHT_FUNNEL_TEST_DSN': 'hooklight_embudo_qa', 'HOOKLIGHT_CAMPAIGN_SAFETY_TEST_DSN': 'hooklight_qa_salvaguardas',
      'HOOKLIGHT_LOCKOUT_TEST_DSN': 'hooklight_bloqueo_qa'}),
    (25484, 'suite_f4', ['hooklight_suite_f4'],
     ['tests/informes/test_report_reads_pg.py', 'tests/informes/test_report_charts_pg.py', 'tests/metricas/test_reaction_metrics.py'],
     {'HOOKLIGHT_DATABASE_URL': 'hooklight_suite_f4', 'HOOKLIGHT_REPORT_TEST_POSTGRES': '1',
      'HOOKLIGHT_REACTION_TEST_POSTGRES': '1'}),
]


def correr(cmd, log, **kw):
    with open(log, 'ab') as salida:
        return subprocess.Popen(cmd, stdout=salida, stderr=subprocess.STDOUT, **kw).wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--producto', type=Path, required=True)
    parser.add_argument('--herramientas', type=Path, required=True)
    parser.add_argument('--salida', type=Path, required=True)
    args = parser.parse_args()
    binarios = args.herramientas / 'postgresql/bin'
    trabajo = args.herramientas / 'estado-suite-pg'
    if trabajo.exists():
        shutil.rmtree(trabajo)
    args.salida.mkdir(parents=True, exist_ok=True)
    api = args.producto / 'aplicacion/servidor/api'
    resumen = []
    for puerto, usuario, bases, archivos, variables in FAMILIAS:
        datos = trabajo / f'pg-{puerto}'
        log = args.salida / f'pg-{puerto}.log'
        correr([str(binarios / 'initdb.exe'), '-D', str(datos), '-U', usuario, '-A', 'trust', '-E', 'UTF8', '--locale=C'], log)
        if correr([str(binarios / 'pg_ctl.exe'), '-D', str(datos), '-l', str(datos.parent / f'pg-{puerto}-server.log'),
                   '-o', f'-p {puerto} -c listen_addresses=127.0.0.1', '-w', 'start'], log) != 0:
            resumen.append((puerto, 'no arrancó PostgreSQL'))
            continue
        try:
            entorno = {k: v for k, v in os.environ.items() if not k.startswith('HOOKLIGHT_')}
            for base in bases:
                with psycopg.connect(f'postgresql://{usuario}@127.0.0.1:{puerto}/postgres', autocommit=True) as db:
                    db.execute(f'CREATE DATABASE {base}')
                with psycopg.connect(f'postgresql://{usuario}@127.0.0.1:{puerto}/{base}', autocommit=True) as db:
                    if usuario != 'hooklight':
                        db.execute("DO $$ BEGIN CREATE ROLE hooklight NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;")
                    crear_roles(db)
                    migrar(db, args.producto)
            for clave, valor in variables.items():
                entorno[clave] = valor if valor == '1' else f'postgresql://{usuario}@127.0.0.1:{puerto}/{valor}'
            entorno['PYTHONPATH'] = str(api)
            junit = args.salida / f'pytest-pg-{puerto}.xml'
            # En Windows las DLL de WeasyPrint se cargan antes que las de psycopg (igual que qa_suite/run.py).
            arranque = ('import os, sys\nif os.environ.get("WEASYPRINT_DLL_DIRECTORIES"): import weasyprint\n'
                        'import pytest\nsys.exit(pytest.main(sys.argv[1:]))')
            codigo = correr([sys.executable, '-c', arranque, '-ra', '--tb=short', '-p', 'no:cacheprovider',
                             f'--junitxml={junit}', *archivos], args.salida / f'pytest-pg-{puerto}.log', cwd=api, env=entorno)
            resumen.append((puerto, f'pytest salió con {codigo}'))
        finally:
            correr([str(binarios / 'pg_ctl.exe'), '-D', str(datos), '-m', 'fast', '-w', 'stop'], log)
    for puerto, texto in resumen:
        print(f'{puerto}: {texto}')


if __name__ == '__main__':
    main()
