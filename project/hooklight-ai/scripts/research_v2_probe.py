import os,json
import psycopg
from psycopg.rows import dict_row
from app.ai_provider import provider_diagnostics
print(json.dumps(provider_diagnostics()))
print(json.dumps({'worker':os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'),'mode':os.getenv('HOOKLIGHT_MODE')}))
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    print(json.dumps(c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='app_users'").fetchall()))
    print(json.dumps(c.execute('SELECT max(name) AS last FROM hooklight_schema_migrations').fetchone()))
