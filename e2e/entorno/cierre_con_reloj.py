"""Corre el cierre automático de resultados del producto con un reloj de referencia de QA.

Uso: python cierre_con_reloj.py <ruta-producto> <campaña> <referencia ISO-8601>
Llama a sync_authority_notification_jobs(referencia), el mismo trabajo que el producto ejecuta con la hora real:
no cambia el período de gracia ni los datos de la campaña; solo adelanta la hora que ese trabajo usa para decidir
si la gracia venció. Solo se permite contra la base E2E descartable (127.0.0.1:25490/hooklight_e2e).
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

producto, campana, referencia = sys.argv[1], sys.argv[2], sys.argv[3]
dsn = 'postgresql://hooklight@127.0.0.1:25490/hooklight_e2e'
os.environ.update({'HOOKLIGHT_DATABASE_URL': dsn, 'HOOKLIGHT_ENVIRONMENT': 'local', 'HOOKLIGHT_MODE': 'local_safe',
                   'HOOKLIGHT_EMAIL_TRANSPORT': 'mailpit', 'HOOKLIGHT_STRICT_STARTUP': 'false'})
sys.path.insert(0, str(Path(producto) / 'project' / 'hooklight-ai' / 'api'))
from app.campaign_schedule_repository import sync_authority_notification_jobs  # noqa: E402
import psycopg  # noqa: E402

sync_authority_notification_jobs(datetime.fromisoformat(referencia))
with psycopg.connect(dsn) as conn:
    fila = conn.execute("SELECT tracking_status, results_close_mode, results_closed_at::text FROM campaigns WHERE id=%s", (campana,)).fetchone()
print(json.dumps({'tracking_status': fila[0], 'close_mode': fila[1], 'closed_at': fila[2]}))
