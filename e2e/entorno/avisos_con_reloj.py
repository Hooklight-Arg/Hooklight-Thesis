"""Corre el trabajo de avisos institucionales del producto con un reloj de referencia de QA.

Uso: python avisos_con_reloj.py <ruta-producto> <referencia ISO-8601> [máximo]
Llama a authority_notifications.process_one(referencia), el mismo ciclo que el worker de la API ejecuta cada 30 s
con la hora real. No cambia datos ni plazos: solo adelanta la hora de referencia (p. ej. para que venza el aviso
de resultados con el informe PDF). Envía a Mailpit LOCAL (127.0.0.1:11025). Solo contra la base E2E descartable.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

producto, referencia = sys.argv[1], sys.argv[2]
maximo = int(sys.argv[3]) if len(sys.argv) > 3 else 10
os.environ.update({'HOOKLIGHT_DATABASE_URL': 'postgresql://hooklight@127.0.0.1:25490/hooklight_e2e',
                   'HOOKLIGHT_ENVIRONMENT': 'local', 'HOOKLIGHT_MODE': 'local_safe', 'HOOKLIGHT_STRICT_STARTUP': 'false',
                   'HOOKLIGHT_EMAIL_TRANSPORT': 'mailpit', 'HOOKLIGHT_MAILPIT_HOST': '127.0.0.1', 'HOOKLIGHT_MAILPIT_PORT': '11025',
                   'HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED': 'true', 'HOOKLIGHT_PUBLIC_WEB_BASE_URL': 'http://127.0.0.1:8765'})
dlls = os.environ.get('WEASYPRINT_DLL_DIRECTORIES') or str(Path(__file__).resolve().parents[2] / 'datos-locales/qa-nativo/weasyprint/onedir/weasyprint/_internal')
if sys.platform == 'win32' and Path(dlls).exists():
    os.environ['WEASYPRINT_DLL_DIRECTORIES'] = dlls
    import weasyprint  # noqa: F401  (las DLL del renderizador antes que psycopg)
sys.path.insert(0, str(Path(producto) / 'project' / 'hooklight-ai' / 'api'))
from app.authority_notifications import process_one  # noqa: E402

estados = []
for _ in range(maximo):
    estado = process_one(datetime.fromisoformat(referencia))
    estados.append(estado)
    if estado in ('idle', 'disabled'):
        break
print(json.dumps({'estados': estados}))
