"""Real PostgreSQL families, only in the five unexposed QA containers."""
import json,os,subprocess,sys
from pathlib import Path
import psycopg
from psycopg import sql
from preparar_base import crear_roles,migrar
from suite_postgres import FAMILIAS

assert os.environ.get('HOOKLIGHT_QA_DOCKER')=='1'
repo=Path('/repo');api=repo/'aplicacion/servidor/api';out=repo/'outputs/entrega-20261202/postgres'
out.mkdir(parents=True,exist_ok=True)
results=[]
for port,user,databases,files,variables in FAMILIAS:
    for name in databases:
        with psycopg.connect(f'postgresql://{user}@127.0.0.1:{port}/postgres',autocommit=True) as c:
            if not c.execute('SELECT 1 FROM pg_database WHERE datname=%s',(name,)).fetchone():
                c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        with psycopg.connect(f'postgresql://{user}@127.0.0.1:{port}/{name}',autocommit=True) as c:
            if not c.execute("SELECT to_regclass('public.hooklight_schema_migrations')").fetchone()[0]:
                if user!='hooklight':c.execute('DO $$ BEGIN CREATE ROLE hooklight NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$')
                crear_roles(c);migrar(c,repo)
    env={k:v for k,v in os.environ.items() if not k.startswith('HOOKLIGHT_')}
    for key,value in variables.items():env[key]=value if value=='1' else f'postgresql://{user}@127.0.0.1:{port}/{value}'
    env['PYTHONPATH']=str(api);env['PYTHONDONTWRITEBYTECODE']='1'
    if port==25484:
        env.update(HOOKLIGHT_GRAFANA_SQL_TESTS='1',HOOKLIGHT_GRAFANA_SQL_TEST_DSN=f'postgresql://{user}@127.0.0.1:{port}/hooklight_suite_f4')
        files=files+['tests/metricas/test_grafana_dashboard.py','tests/metricas/test_operator_metrics.py','tests/metricas/test_age_segment_privacy.py']
    command=[sys.executable,'-m','pytest','-ra','-p','no:cacheprovider',f'--junitxml={out}/pytest-{port}.xml',*files]
    with (out/f'pytest-{port}.log').open('w') as log:
        r=subprocess.run(command,cwd=api,env=env,stdout=log,stderr=subprocess.STDOUT)
    results.append(dict(port=port,databases=databases,exit_code=r.returncode))
    print(json.dumps(results[-1]),flush=True)
(out/'resumen.json').write_text(json.dumps(results,indent=2))
raise SystemExit(any(r['exit_code'] for r in results))
