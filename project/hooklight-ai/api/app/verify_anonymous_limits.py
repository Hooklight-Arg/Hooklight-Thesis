"""Persistent safety limits for anonymous Verify, independent of browser IDs."""
from datetime import timedelta
from ipaddress import ip_address

from fastapi import HTTPException


def anonymous_ip_actor(address):
    if not address:
        raise HTTPException(503,'No se pudo comprobar el límite de seguridad. Intentá nuevamente.')
    try:
        parsed=ip_address(address)
        address=str(getattr(parsed,'ipv4_mapped',None) or parsed)
    except ValueError:
        # A missing socket address is one shared, fail-closed bucket.
        address='unknown'
    from .verify_repository import content_hash
    return content_hash('verify-anonymous-ip',address)


def anonymous_ip_quota(c,available,actor):
    if actor is None:
        return available
    row=c.execute('''SELECT
      count(*) FILTER (WHERE created_at>clock_timestamp()-interval '1 minute') AS minute_used,
      (array_agg(created_at ORDER BY created_at DESC)
        FILTER (WHERE created_at>clock_timestamp()-interval '1 minute'))[10] AS minute_from,
      count(*) AS daily_used,(array_agg(created_at ORDER BY created_at DESC))[20] AS daily_from
      FROM verify_anonymous_ip_consultations
      WHERE ip_hash=%s AND created_at>clock_timestamp()-interval '24 hours' ''',(actor,)).fetchone()
    renewals=[]
    if row['minute_used']>=10:
        renewals.append(row['minute_from']+timedelta(minutes=1))
    if row['daily_used']>=20:
        renewals.append(row['daily_from']+timedelta(days=1))
    if not renewals:
        return available
    if available.next_available_at:
        renewals.append(available.next_available_at)
    return available.model_copy(update={'remaining':0,'security_limited':True,'next_available_at':max(renewals)})


def record_anonymous_ip(c,actor,consultation_id):
    if actor is not None:
        c.execute('INSERT INTO verify_anonymous_ip_consultations(consultation_id,ip_hash) VALUES(%s,%s)',
                  (consultation_id,actor))
