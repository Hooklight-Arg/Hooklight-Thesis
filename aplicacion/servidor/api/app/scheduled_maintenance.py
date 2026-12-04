"""Authenticated n8n cron entry points. No caller dates, recipients or SQL."""
from datetime import datetime,timezone
import hmac
import os

from fastapi import APIRouter,Header,HTTPException,Depends
from .administrative_notifications import connection
from .runtime_config import is_local_environment, read_secret


def require_maintenance(x_hooklight_maintenance_token:str|None=Header(default=None)):
    expected = read_secret('HOOKLIGHT_MAINTENANCE_TOKEN','HOOKLIGHT_MAINTENANCE_TOKEN_FILE')
    if len(expected.encode())<32:
        raise HTTPException(503,'El acceso de mantenimiento no está configurado.')
    if not x_hooklight_maintenance_token or not hmac.compare_digest(expected.encode(),x_hooklight_maintenance_token.encode()):
        raise HTTPException(403,'Credencial de mantenimiento inválida.')


router = APIRouter(dependencies=[Depends(require_maintenance)])


@router.post('/internal/retention/anonymize-expired',include_in_schema=False)
def anonymize_expired():
    if is_local_environment() and os.getenv('HOOKLIGHT_LOCAL_RETENTION_ENABLED', 'false').strip().lower() != 'true':
        return {'status':'disabled_local','anonymized_campaigns':0,'deferred_campaigns':0}
    with connection() as conn:
        conn.execute("SET LOCAL lock_timeout='5s'")
        # Owner-run entry point (migration 120): server clock, no caller dates or campaigns.
        return conn.execute('SELECT hooklight_run_retention_maintenance() AS result').fetchone()['result']


@router.post('/internal/drafts/cleanup-abandoned',include_in_schema=False)
def cleanup_abandoned():
    from .intake_drafts import purge
    with connection() as conn:
        return {'discarded':purge(conn)}


@router.post('/internal/authorizations/expiry-notices',include_in_schema=False)
def expiry_notices():
    from .maintenance_notifications import enqueue_expiry
    with connection() as conn:
        return enqueue_expiry(conn,datetime.now(timezone.utc))


@router.post('/internal/operator/pending-digest',include_in_schema=False)
def pending_digest():
    from .maintenance_notifications import enqueue_digest
    with connection() as conn:
        return enqueue_digest(conn,datetime.now(timezone.utc))
