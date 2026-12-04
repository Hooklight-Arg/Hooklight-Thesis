"""Identity-free acquisition counters. Existing business records remain authoritative."""
import logging
import os

from fastapi import APIRouter, Depends, Response
from psycopg import Error

from .admin_audit import system_connect as connect
from .rate_limit import rate_limit

router = APIRouter()
logger = logging.getLogger(__name__)
limited = rate_limit(namespace='funnel-visit', limit=60, window_seconds=3600, private=True)


def record_counter(event, product):
    """Separate transaction: a rejected consultation rolls its own work back.

    No identifiers, URLs, referrers, message content or network metadata are stored.
    Metrics failure must not interrupt the product or replace its quota response.
    """
    if (event, product) not in {('visit', 'web'), ('limit', 'verify'), ('limit', 'guard'),
                               ('security_limit', 'verify')}:
        raise ValueError('Unsupported funnel counter')
    try:
        url = os.environ.get('HOOKLIGHT_DATABASE_URL', '').strip()
        if not url:
            raise ValueError('Metrics database unavailable')
        with connect(url, connect_timeout=2,
                     options='-c statement_timeout=2000 -c lock_timeout=1000') as connection:
            connection.execute('''INSERT INTO funnel_counters(bucket,event,product,total)
                VALUES (date_trunc('hour',clock_timestamp() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC',%s,%s,1)
                ON CONFLICT (bucket,event,product) DO UPDATE
                SET total=funnel_counters.total+1''', (event, product))
        return True
    except (Error, ValueError):
        logger.warning('Funnel counter unavailable (%s, %s).', event, product)
        return False


@router.post('/v1/public/funnel/visit', status_code=204, dependencies=[Depends(limited)])
def visit():
    record_counter('visit', 'web')
    return Response(status_code=204, headers={'Cache-Control': 'no-store'})
