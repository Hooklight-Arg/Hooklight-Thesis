"""Prepara un Grafana portátil para QA: configuración, datasources y tableros del producto."""
import argparse
import os
import secrets
import shutil
from pathlib import Path

import psycopg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--producto', type=Path, required=True)
    parser.add_argument('--estado', type=Path, required=True)
    args = parser.parse_args()
    raiz = args.estado / 'grafana'
    prov = raiz / 'provisioning'
    for carpeta in ('datasources', 'dashboards', 'plugins', 'alerting'):
        (prov / carpeta).mkdir(parents=True, exist_ok=True)
    (raiz / 'data').mkdir(exist_ok=True)
    plugins = raiz / 'plugins'
    shutil.copytree(args.producto / 'aplicacion/grafana/plugins', plugins, dirs_exist_ok=True)
    tableros = raiz / 'dashboards'
    shutil.copytree(args.producto / 'aplicacion/grafana/dashboards', tableros, dirs_exist_ok=True)

    lector = 'grafana_embudo_qa'
    clave_lector = secrets.token_urlsafe(24)
    clave_admin = secrets.token_urlsafe(18)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], autocommit=True) as db:
        db.execute(f"DROP ROLE IF EXISTS {lector}")
        db.execute(f"CREATE ROLE {lector} LOGIN PASSWORD %s IN ROLE hooklight_funnel_reader".replace('%s', "'" + clave_lector + "'"))
    (args.estado / 'secretos' / 'grafana-admin.txt').write_text(clave_admin, encoding='utf-8')

    origen = args.producto / 'aplicacion/grafana/provisioning'
    puerto_pg = '127.0.0.1:25490'
    for nombre in ('datasource.yml', 'funnel.yml'):
        texto = (origen / 'datasources' / nombre).read_text(encoding='utf-8')
        texto = (texto.replace('postgres:5432', puerto_pg)
                      .replace('${HOOKLIGHT_DB}', 'hooklight_e2e')
                      .replace('${POSTGRES_USER}', 'hooklight')
                      .replace('${POSTGRES_PASSWORD}', 'sin-clave-trust')
                      .replace('${HOOKLIGHT_FUNNEL_DB_USER}', lector)
                      .replace('${HOOKLIGHT_FUNNEL_DB_PASSWORD}', clave_lector))
        (prov / 'datasources' / nombre).write_text(texto, encoding='utf-8')
    texto = (origen / 'dashboards/dashboard.yml').read_text(encoding='utf-8')
    (prov / 'dashboards/dashboard.yml').write_text(texto.replace('/var/lib/grafana/dashboards', tableros.as_posix()), encoding='utf-8')

    ini = f"""[paths]
data = {(raiz / 'data').as_posix()}
logs = {(raiz / 'logs').as_posix()}
plugins = {plugins.as_posix()}
provisioning = {prov.as_posix()}
[server]
http_addr = 127.0.0.1
http_port = 13000
root_url = http://127.0.0.1:13000
[security]
admin_user = admin
admin_password = {clave_admin}
allow_embedding = true
[users]
allow_sign_up = false
viewers_can_edit = false
[auth.anonymous]
enabled = false
[plugins]
allow_loading_unsigned_plugins = hooklight-donut-panel
[analytics]
reporting_enabled = false
check_for_updates = false
check_for_plugin_updates = false
"""
    (raiz / 'grafana.ini').write_text(ini, encoding='utf-8')
    print('Grafana preparado (clave de admin en estado/secretos/grafana-admin.txt).')


if __name__ == '__main__':
    main()
