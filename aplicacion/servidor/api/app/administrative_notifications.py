from .platform_settings import runtime_value
"""Separate, durable administrative notification delivery. Never campaign mail."""
from .admin_audit import system_connect as audited_connect
from contextlib import contextmanager
from html import escape
from uuid import UUID
import os
from fastapi import APIRouter,Header,HTTPException
from pydantic import Field
from .domain_contracts import Contract
from .runtime_config import is_local_environment,hooklight_mode,campaign_runtime_enabled,live_campaign_mode,production_campaigns_enabled
from .orchestration_security import require_orchestration,issue_orchestration


class NotificationReference(Contract):
    notification_email_id: UUID


class NotificationCompletion(NotificationReference):
    accepted: bool
    provider_message_id: str|None=Field(default=None,max_length=500)


@contextmanager
def connection():
    import psycopg
    from psycopg.rows import dict_row
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
        yield conn


def enabled():
    return campaign_runtime_enabled() and runtime_value('HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED','false')=='true'


@contextmanager
def open_local_administrative_transport():
    """Preflight before any durable claim. This connection never reaches a provider."""
    import smtplib
    if not is_local_environment() or hooklight_mode()!='local_safe' or runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')!='mailpit':
        raise RuntimeError('El transporte administrativo LOCAL exige local_safe y Mailpit.')
    host=os.getenv('HOOKLIGHT_MAILPIT_HOST','mailpit').strip()
    if host not in {'mailpit','127.0.0.1','localhost','::1'}:
        raise RuntimeError('El host de Mailpit debe ser LOCAL.')
    with smtplib.SMTP(host, int(os.getenv('HOOKLIGHT_MAILPIT_PORT','1025')), timeout=10) as smtp:
        smtp.ehlo_or_helo_if_needed()
        code,_=smtp.noop()
        if code!=250:raise RuntimeError('Mailpit no está listo.')
        yield smtp


def _permitted(conn,row):
    active=conn.execute('''SELECT EXISTS(SELECT 1 FROM app_users u WHERE u.id=%s AND hooklight_platform_role(u.id)='platform_admin' AND lower(u.email)=%s) AS allowed''',
        (row['recipient_user_id'],row['recipient_email'])).fetchone()['allowed']
    if not active:return False,'admin_revoked'
    if live_campaign_mode():
        if not production_campaigns_enabled() and not conn.execute('SELECT hooklight_local_address_authorized(%s) AS allowed',(row['recipient_email'],)).fetchone()['allowed']:
            return False,'recipient_not_authorized_local'
        from .campaign_execution import configuration
        try:configuration()
        except Exception:return False,'mailgun_profile_unavailable'
    elif runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')!='mailpit':return False,'local_transport_unavailable'
    return True,None


def message(row):
    title='Nueva solicitud recibida'
    name=escape(row['organization_name'])
    link=os.getenv('HOOKLIGHT_OPERATOR_REDIRECT_URI','http://127.0.0.1:8010/operator/').rstrip('/')+'/#/requests/'+str(row['request_id'])
    return {'to_email':row['recipient_email'],'subject':title+' · '+' '.join(row['organization_name'].split())[:180],
        'sender_name':'Hooklight · Administración','sender_email':'no-reply@mg.hooklight.org',
        'html_body':f'<h1>{title}</h1><p>Organización: {name}</p><p>La solicitud espera revisión institucional.</p><p><a href="{escape(link,quote=True)}">Revisar solicitud en el panel operativo</a></p><p>Notificación administrativa. No es un correo de campaña ni autoriza envíos.</p>'}


def complete(identity,accepted,provider_message_id=None):
    with connection() as conn:
        row=conn.execute('SELECT * FROM administrative_email_notifications WHERE id=%s FOR UPDATE',(identity,)).fetchone()
        if not row:raise HTTPException(404)
        if row['state']!='dispatching':return {'state':row['state'],'replayed':True}
        state='sent' if accepted and provider_message_id else 'uncertain'
        conn.execute('UPDATE administrative_email_notifications SET state=%s,provider_message_id=%s,completed_at=NOW() WHERE id=%s',
            (state,provider_message_id,identity))
        return {'state':state,'provider_message_id':provider_message_id}


def record_provider_receipt(message_id,recipient,event_id,signature_hash,event_type,occurred_at):
    """Called only AFTER Mailgun signature verification; never campaign attribution."""
    if event_type not in {'delivered','bounce'} or not message_id:return None
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('public.administrative_email_notifications') AS available").fetchone()['available']:return None
        row=conn.execute('''SELECT id FROM administrative_email_notifications
            WHERE trim(both '<>' from provider_message_id)=trim(both '<>' from %s) AND recipient_email=%s''',
            (message_id,str(recipient).lower())).fetchone()
        if not row:
            if not conn.execute("SELECT to_regclass('public.campaign_authority_notification_receipts') AS available").fetchone()['available']:return None
            authority=conn.execute('''SELECT id FROM campaign_authority_notifications
                WHERE trim(both '<>' from provider_message_id)=trim(both '<>' from %s) AND recipient_email=%s''',
                (message_id,str(recipient).lower())).fetchone()
            if not authority:return None
            inserted=conn.execute('''INSERT INTO campaign_authority_notification_receipts(provider_event_id,signature_hash,notification_id,event_type,occurred_at)
                VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING provider_event_id''',
                (event_id,signature_hash,authority['id'],event_type,occurred_at)).fetchone()
            return {'accepted':True,'administrative_notification':True,'authority_notification':True,'recorded':bool(inserted),'event_type':event_type}
        inserted=conn.execute('''INSERT INTO administrative_email_receipts(provider_event_id,signature_hash,notification_email_id,event_type,occurred_at)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING provider_event_id''',
            (event_id,signature_hash,row['id'],event_type,occurred_at)).fetchone()
        return {'accepted':True,'administrative_notification':True,'recorded':bool(inserted),'event_type':event_type}


def dispatch_new_request_notifications(request_id):
    # No polling worker, history backfill, queue draining, or retry path exists.
    if not enabled():return
    with connection() as conn:
        rows=conn.execute('''SELECT e.*,n.request_id,i.payload->>'organization_name' AS organization_name
          FROM administrative_email_notifications e JOIN operator_notifications n ON n.id=e.notification_id
          JOIN institutional_requests i ON i.id=n.request_id WHERE n.request_id=%s AND e.state='queued' ORDER BY e.id''',(request_id,)).fetchall()
    for candidate in rows:
        identity=candidate['id']
        with connection() as conn:
            row=conn.execute('SELECT * FROM administrative_email_notifications WHERE id=%s FOR UPDATE',(identity,)).fetchone()
            if row['state']!='queued':continue
            allowed,reason=_permitted(conn,row)
            if not allowed:
                conn.execute("UPDATE administrative_email_notifications SET state='blocked',failure_code=%s,completed_at=NOW() WHERE id=%s",(reason,identity));continue
            conn.execute("UPDATE administrative_email_notifications SET state='dispatching' WHERE id=%s",(identity,))
        try:
            if hooklight_mode()=='local_safe':
                from .email_transport import capture_email_in_mailpit
                from .models import LocalEmailCaptureRequest
                m=message(candidate)
                capture_email_in_mailpit(LocalEmailCaptureRequest(delivery_id=identity,to_email=m['to_email'],subject=m['subject'],
                    html_body=m['html_body'],from_name=m['sender_name'],from_email=m['sender_email']),os.getenv('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))
                complete(identity,True,'mailpit:'+str(identity))
            else:
                from .n8n_orchestrator import _post_json
                result=_post_json('hooklight-admin-notification',{'notification_email_id':str(identity)},resource=str(identity))
                if result.get('state') not in {'sent','uncertain','blocked'}:raise ValueError('Incomplete notification result')
        except Exception:
            # A response may be lost after provider acceptance. Never resend.
            complete(identity,False)


def prepare(identity):
    if not enabled() or not live_campaign_mode():raise HTTPException(409,'Las notificaciones administrativas reales están cerradas.')
    with connection() as conn:
        row=conn.execute('''SELECT e.*,n.request_id,i.payload->>'organization_name' AS organization_name
          FROM administrative_email_notifications e JOIN operator_notifications n ON n.id=e.notification_id
          JOIN institutional_requests i ON i.id=n.request_id WHERE e.id=%s FOR UPDATE OF e''',(identity,)).fetchone()
        if not row or row['state']!='dispatching' or row['prepared_at'] is not None:raise HTTPException(409,'Notificación no admitida o ya utilizada.')
        allowed,reason=_permitted(conn,row)
        if not allowed:
            conn.execute("UPDATE administrative_email_notifications SET state='blocked',failure_code=%s,completed_at=NOW() WHERE id=%s",(reason,identity))
            result=None
        else:
            conn.execute('UPDATE administrative_email_notifications SET prepared_at=NOW() WHERE id=%s',(identity,))
            result={**message(row),'notification_email_id':str(identity),
                'completion_capability':issue_orchestration('hooklight-admin-notification-complete',str(identity))}
    if result is None:raise HTTPException(409,'El destinatario administrativo no está autorizado.')
    return result


router=APIRouter()


@router.post('/internal/n8n/admin-notifications/prepare',include_in_schema=False)
def prepare_notification(payload:NotificationReference,x_hooklight_orchestration:str|None=Header(default=None),
        x_hooklight_orchestrated_by:str|None=Header(default=None),x_hooklight_mailgun_credential_id:str|None=Header(default=None)):
    if not campaign_runtime_enabled() or x_hooklight_orchestrated_by!='hooklight-local-orchestrator-v1':raise HTTPException(403)
    require_orchestration(x_hooklight_orchestration,'hooklight-admin-notification',str(payload.notification_email_id))
    if x_hooklight_mailgun_credential_id!=os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID'):raise HTTPException(409,'Credencial incompatible.')
    return prepare(payload.notification_email_id)


@router.post('/internal/n8n/admin-notifications/complete',include_in_schema=False)
def complete_notification(payload:NotificationCompletion,x_hooklight_orchestration:str|None=Header(default=None),x_hooklight_orchestrated_by:str|None=Header(default=None)):
    if not campaign_runtime_enabled() or x_hooklight_orchestrated_by!='hooklight-local-orchestrator-v1':raise HTTPException(403)
    require_orchestration(x_hooklight_orchestration,'hooklight-admin-notification-complete',str(payload.notification_email_id))
    with connection() as conn:
        row=conn.execute('SELECT prepared_at FROM administrative_email_notifications WHERE id=%s',(payload.notification_email_id,)).fetchone()
        if not row or row['prepared_at'] is None:raise HTTPException(409,'No se liberó la notificación.')
    return complete(payload.notification_email_id,payload.accepted,payload.provider_message_id)
