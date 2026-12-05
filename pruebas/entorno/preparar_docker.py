"""Prepare only the dedicated, unexposed Docker QA database; never read .env."""
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from preparar_base import base_permitida, crear_roles, migrar

if os.environ.get('HOOKLIGHT_QA_DOCKER') != '1':
    raise SystemExit('Este preparador requiere el Compose de hooklight-pruebas.')
url = os.environ['HOOKLIGHT_DATABASE_URL']
base_permitida(url)
repo = Path('/repo')
estado = Path(os.environ['HOOKLIGHT_QA_ESTADO'])
with psycopg.connect(url, autocommit=True) as db:
    if db.execute("SELECT to_regclass('public.hooklight_schema_migrations')").fetchone()[0]:
        raise SystemExit('La base ya fue preparada; no se borra ni se vuelve a sembrar.')
    crear_roles(db)
    print('Migraciones:', migrar(db, repo))
for nombre in ('cuentas', 'secretos'):
    (estado / nombre).mkdir(parents=True, exist_ok=True)
subprocess.run(['python', str(repo / 'aplicacion/servidor/scripts/crear_cuentas_demo.py'),
                '--salida', str(estado / 'cuentas'), '--api', os.getenv('HOOKLIGHT_QA_DEMO_API', 'http://127.0.0.1:8010'),
                '--web', os.getenv('HOOKLIGHT_QA_DEMO_WEB', 'http://127.0.0.1:8765'), '--regenerar'], check=True)
(estado / 'secretos/tokens.json').write_text(json.dumps({
    'local_transport_token': os.environ['HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'],
    'maintenance_token': os.environ['HOOKLIGHT_MAINTENANCE_TOKEN'],
    'qa_runner_token': os.environ['HOOKLIGHT_QA_RUNNER_TOKEN']}))
try:
    commit = subprocess.check_output(['git', '-c', 'safe.directory=/repo', '-C', '/repo', 'rev-parse', 'HEAD'], text=True, stderr=subprocess.DEVNULL).strip()
except (OSError, subprocess.CalledProcessError):
    # Descargado como ZIP desde GitHub: no hay historial de Git.
    commit = 'sin-git'
(estado / 'entorno.json').write_text(json.dumps(dict(producto='/repo', commit=commit,
    iniciado=datetime.now(timezone.utc).isoformat(), envio='run-mailpit',
    aislamiento='Docker Compose -p hooklight-pruebas; sin puertos publicados ni redes principales')))
