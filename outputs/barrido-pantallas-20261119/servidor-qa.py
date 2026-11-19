"""Exclusive restored database; no background jobs or real email transport."""
import os,json,secrets,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parent
for key in list(os.environ):
    if key.startswith('HOOKLIGHT_'):del os.environ[key]
env=json.loads((OUT/'compose.aislado.json').read_text())['services']['barrido-copia-cerebro']['environment']
os.environ.update(env)
os.environ.pop('HOOKLIGHT_AUTH_SIGNING_SECRET_FILE',None)
os.environ.update(HOOKLIGHT_DATABASE_URL='postgresql://barrido@127.0.0.1:25489/hooklight_barrido',
                  HOOKLIGHT_SYSTEM_DATA_DATABASE_URL='postgresql://hooklight_system_data_runtime@127.0.0.1:25489/hooklight_barrido',
                  HOOKLIGHT_AUTH_SIGNING_SECRET=secrets.token_urlsafe(48),
                  HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='false',
                  HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED='false',
                  HOOKLIGHT_RESEARCH_WORKER_ENABLED='false',
                  HOOKLIGHT_OPERATOR_REDIRECT_URI='http://127.0.0.1:8026/operator/',
                  HOOKLIGHT_N8N_WEBHOOK_BASE_URL='http://127.0.0.1:5678/webhook',
                  WEASYPRINT_DLL_DIRECTORIES=str(ROOT/'outputs/arreglos-qa1-F4-20261118/weasyprint-runtime/onedir/weasyprint/_internal'))
# Opt-in only: Martina explicitly approved this task's in-memory privacy key
# reuse. No key is logged, printed, persisted, or used to sign this QA's tokens.
if os.getenv('BARRIDO_PRIVACY_KEY_APPROVED')=='true':
    key_result=subprocess.run(['docker','exec','hooklight-ai','python','-c',
        'import sys;from app.runtime_config import privacy_hash_secret;sys.stdout.buffer.write(privacy_hash_secret())'],
        capture_output=True,timeout=30)
    if key_result.returncode or len(key_result.stdout)<32:
        raise RuntimeError('No se pudo preparar la identidad de lectura de los datos restaurados.')
    os.environ['HOOKLIGHT_VERIFY_HASH_SECRET']=key_result.stdout.decode('utf-8')
    del key_result
sys.path.insert(0,str(ROOT/'project/hooklight-ai/api'))
import weasyprint
import uvicorn
# Lifespan is disabled in this read-only browsing process so no job expires drafts,
# sends notifications, syncs workbooks, or touches pending execution units.
if __name__=='__main__':
    uvicorn.run('app.main:app',host='127.0.0.1',port=8026,lifespan='off')
