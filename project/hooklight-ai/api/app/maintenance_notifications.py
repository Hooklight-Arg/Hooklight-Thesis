"""Maintenance mail uses the authority outbox, worker and transport unchanged."""
from datetime import timedelta,timezone
from html import escape
import json
import os

from .campaign_scheduler import LOCAL_TIMEZONE

_ACTIVE_ORGANIZATION = """NOT EXISTS (
    SELECT 1 FROM organization_classifications lifecycle
    WHERE lifecycle.organization_id = {organization_id}
      AND (lifecycle.archived OR lifecycle.deleted_at IS NOT NULL OR lifecycle.purged_at IS NOT NULL)
)"""


KINDS = {'authorization_expiry', 'operator_digest'}


def positive_days(name, default):
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= 36500:
        raise ValueError(f'{name} debe estar entre 1 y 36500 días.')
    return value


def pending(conn):
    # Each request is counted once; scope reviews are the existing system reviews.
    return conn.execute(f"""SELECT r.id::text,COALESCE(r.organization_id,l.organization_id)::text AS organization_id,
        r.payload->>'organization_name' AS name,
        CASE WHEN l.id IS NOT NULL THEN 'renewal' ELSE 'request' END AS kind
        FROM institutional_requests r LEFT JOIN authorization_renewal_links l ON l.request_id=r.id
        WHERE r.state='pending' AND {_ACTIVE_ORGANIZATION.format(organization_id='COALESCE(r.organization_id,l.organization_id)')}
        UNION ALL
        SELECT s.id::text,s.organization_id::text,o.name||' · '||s.submitted_name,'scope'
        FROM company_systems s JOIN organizations o ON o.id=s.organization_id
        WHERE s.approval_status IN ('pending_research','pending_review','correction_requested') AND {_ACTIVE_ORGANIZATION.format(organization_id='s.organization_id')}
        UNION ALL
        SELECT i.id::text,i.organization_id::text,o.name,'intake'
        FROM intake_submissions i JOIN organizations o ON o.id=i.organization_id
        WHERE i.operator_review_status='pending' AND {_ACTIVE_ORGANIZATION.format(organization_id='i.organization_id')}
         AND NOT EXISTS(SELECT 1 FROM institutional_requests r WHERE r.id=i.id)
        ORDER BY kind,id""").fetchall()


def context(conn, row, now, *, lock=False):
    if row['kind'] == 'authorization_expiry':
        source = conn.execute(f"""SELECT a.id,a.organization_id,a.authority_email,a.authority_first_name,
            a.authority_last_name,a.allowed_start_date,a.allowed_end_date,a.authorization_confirmed,
            o.name AS organization_name FROM organization_authorizations a JOIN organizations o ON o.id=a.organization_id
            WHERE a.id=%s AND a.organization_id=%s AND {_ACTIVE_ORGANIZATION.format(organization_id='a.organization_id')}""" + (' FOR SHARE OF a,o' if lock else ''),
            (row['authorization_id'],row['organization_id'])).fetchone()
        if not source or not source['authorization_confirmed'] or not source['allowed_end_date'] or not source['allowed_start_date']:
            return None
        if not source['allowed_start_date'] <= now <= source['allowed_end_date']:
            return None
        # A renewal approved for a later period supersedes this warning.
        if conn.execute("""SELECT 1 FROM organization_authorizations WHERE organization_id=%s AND id<>%s
            AND authorization_confirmed AND allowed_end_date>%s LIMIT 1""",
            (row['organization_id'],row['authorization_id'],source['allowed_end_date'])).fetchone():
            return None
        if source['allowed_end_date'].astimezone(timezone.utc).isoformat() != row['context']['end_date']:
            return None
        return {**source,'maintenance_kind':row['kind'],'renewal_instruction':row['context']['renewal_instruction']}
    user = conn.execute(f"""SELECT u.id,u.email FROM app_users u WHERE u.id=%s AND u.is_active
        AND hooklight_platform_role(u.id)='platform_admin'"""
        + (' FOR SHARE OF u' if lock else ''),(row['recipient_user_id'],)).fetchone()
    if not user or user['email'].strip().lower() != row['context']['email']:
        return None
    # Refresh before delivery: never report already resolved work as pending.
    items = pending(conn)
    if not items:
        return None
    counts = {kind:sum(item['kind']==kind for item in items) for kind in ('request','renewal','scope','intake')}
    return {'maintenance_kind':row['kind'],'authority_email':user['email'],
            'recipient_user_id':str(user['id']),'counts':counts,'items':[dict(item) for item in items[:10]],
            'operator_url':row['context']['operator_url']}


def render(source):
    if source['maintenance_kind'] == 'authorization_expiry':
        organization = ' '.join(source['organization_name'].split())
        subject = 'Hooklight · Tu autorización está por vencer · ' + organization
        end = source['allowed_end_date'].astimezone(LOCAL_TIMEZONE).strftime('%d/%m/%Y')
        text = (f"La autorización institucional de {source['organization_name']} vence el {end}.\n\n"
                'Para mantener la continuidad de las simulaciones, solicite la renovación antes de esa fecha. '
                'La renovación requiere revisar los datos, definir el nuevo período y firmar una nueva autorización. '
                'Su presentación quedará sujeta a revisión por el equipo de Hooklight.\n\n'
                f"{source['renewal_instruction']}\n\nEquipo de Hooklight")
    else:
        subject = 'Hooklight · Resumen de pendientes del equipo'
        counts = source['counts']
        text = ('El Panel Operativo tiene tareas pendientes de atención.\n\n'
                f"Solicitudes de alta o actualización: {counts['request']+counts['intake']}\n"
                f"Renovaciones: {counts['renewal']}\nRevisiones de alcance: {counts['scope']}\n\n"
                + '\n'.join(f"• {item['name']} ({dict(request='Solicitud',renewal='Renovación',scope='Revisión de alcance',intake='Alta institucional')[item['kind']]})" for item in source['items'])
                + f"\n\nRevise y resuelva las tareas en: {source['operator_url']}\n\nEquipo de Hooklight")
    # All variable values are text escaped for HTML; there is no model or caller narration.
    return {'subject':subject,'text_body':text,'html_body':'<p>'+escape(text).replace('\n\n','</p><p>').replace('\n','<br>')+'</p>'}


def enqueue_expiry(conn, now):
    days = positive_days('HOOKLIGHT_AUTHORIZATION_NOTICE_DAYS',7)
    instruction = os.getenv('HOOKLIGHT_RENEWAL_INSTRUCTION',
        'Responda a su contacto de Hooklight y solicite el enlace privado de renovación de su autorización institucional.')
    count = 0
    rows = conn.execute(f"""SELECT a.*,o.name AS organization_name FROM organization_authorizations a
        JOIN organizations o ON o.id=a.organization_id WHERE a.authorization_confirmed AND {_ACTIVE_ORGANIZATION.format(organization_id='a.organization_id')}
        AND a.allowed_start_date<=%s AND a.allowed_end_date>=%s
        AND a.allowed_end_date<=%s ORDER BY a.id""",(now,now,now+timedelta(days=days))).fetchall()
    for row in rows:
        end_date=row['allowed_end_date'].astimezone(timezone.utc).isoformat()
        key = 'authorization-expiry:'+str(row['id'])+':'+end_date
        data = {'end_date':end_date,'renewal_instruction':instruction}
        candidate = dict(kind='authorization_expiry',authorization_id=row['id'],organization_id=row['organization_id'],context=data)
        if not context(conn,candidate,now):
            continue
        count += conn.execute(f"""INSERT INTO campaign_authority_notifications
            (organization_id,authorization_id,kind,due_at,expires_at,deduplication_key,context)
            SELECT %s,%s,'authorization_expiry',%s,%s,%s,%s::jsonb WHERE {_ACTIVE_ORGANIZATION.format(organization_id='%s::uuid')} ON CONFLICT DO NOTHING""",
            (row['organization_id'],row['id'],now,row['allowed_end_date'],key,json.dumps(data),row['organization_id'])).rowcount
    return {'enqueued':count,'notice_days':days}


def enqueue_digest(conn, now):
    period = positive_days('HOOKLIGHT_OPERATOR_DIGEST_DAYS',1)
    if not pending(conn):
        return {'enqueued':0,'pending':0}
    # Stable AR calendar buckets survive retries, restarts and concurrent cron runs.
    bucket = now.astimezone(LOCAL_TIMEZONE).date().toordinal()//period
    users = conn.execute(f"""SELECT DISTINCT u.id,lower(trim(u.email)) AS email FROM app_users u
        WHERE hooklight_platform_role(u.id)='platform_admin'""").fetchall()
    count = 0
    for user in users:
        data = {'email':user['email'],'operator_url':os.getenv('HOOKLIGHT_OPERATOR_BASE_URL','http://127.0.0.1:8010/operator/')}
        count += conn.execute("""INSERT INTO campaign_authority_notifications
            (kind,recipient_user_id,due_at,expires_at,deduplication_key,context)
            VALUES('operator_digest',%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
            (user['id'],now,now+timedelta(days=period),'operator-digest:'+str(user['id'])+':'+str(period)+':'+str(bucket),json.dumps(data))).rowcount
    return {'enqueued':count}


def claim(conn, row, source_hash, rendered, now):
    from .authority_notifications import context_hash, permitted_transport
    source = context(conn,row,now,lock=True)
    job = conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s FOR UPDATE SKIP LOCKED',(row['id'],)).fetchone()
    if not job or job['state']!='queued' or job['due_at']>now or (job['expires_at'] and job['expires_at']<=now):
        return False
    if not source:
        conn.execute("UPDATE campaign_authority_notifications SET state='blocked',failure_code='maintenance_source_changed',completed_at=%s WHERE id=%s",(now,row['id']))
        return False
    if context_hash(source)!=source_hash or not permitted_transport(conn,source):
        return False
    conn.execute("""UPDATE campaign_authority_notifications SET state='dispatching',dispatching_at=%s,
        recipient_email=%s,subject=%s,text_body=%s,html_body=%s,context_sha256=%s WHERE id=%s""",
        (now,source['authority_email'].strip().lower(),rendered['subject'],rendered['text_body'],rendered['html_body'],source_hash,row['id']))
    return True
