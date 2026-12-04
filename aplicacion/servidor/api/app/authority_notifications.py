from .platform_settings import runtime_value
"""Automatic, durable authority mail. No recipient or content is accepted from a caller."""
import asyncio
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
import hashlib
import json
import logging
import os

from pydantic import EmailStr, TypeAdapter, ValidationError

from .administrative_notifications import open_local_administrative_transport
from .authority_notification_templates import render
from .campaign_scheduler import LOCAL_TIMEZONE
from .runtime_config import is_local_safe_mode, is_local_live_test_mode, hooklight_mode, production_campaigns_enabled, live_campaign_mode

logger=logging.getLogger(__name__)


def enabled():
    safe=is_local_safe_mode() and runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
    live=(live_campaign_mode()
          and os.getenv('HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED','false')=='true')
    return (safe or live) and os.getenv('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED','true').lower()=='true'


def mailpit_n8n_enabled():
    return (is_local_safe_mode() and runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
            and os.getenv('HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED','false').lower()=='true')


def eligible_context(source):
    if source.get('maintenance_kind'):
        try:TypeAdapter(EmailStr).validate_python(source['authority_email'])
        except (ValidationError,TypeError):return 'invalid_administrative_email'
        return None
    expected_mode='local_live_test' if production_campaigns_enabled() else hooklight_mode()
    if source['execution_mode']!=expected_mode:return 'incompatible_execution_mode'
    if not source['authorization_confirmed'] or source['activation_status']!='authorized':return 'authorization_revoked'
    if source['status'] not in {'scheduled','running','completed'}:return 'campaign_not_active'
    if not source['accepts_aggregate_reporting'] or not source['anonymized_reporting']:return 'aggregate_report_not_authorized'
    if source['authorized_scope']!='simulacion_controlada_de_phishing' or not all(source[k] for k in ('accepts_no_real_credentials','accepts_educational_use','accepts_data_minimization')):return 'institutional_consent_incomplete'
    if (not source['start_date'] or not source['end_date'] or not source['allowed_start_date'] or not source['allowed_end_date']
        or not source['allowed_start_date']<=source['start_date']<=source['end_date']<=source['allowed_end_date']):return 'invalid_authorized_period'
    try:TypeAdapter(EmailStr).validate_python(source['authority_email'])
    except (ValidationError,TypeError):return 'invalid_authority_email'
    if not str(source['organization_name']).strip() or not ' '.join(str(source[k] or '').strip() for k in ('authority_first_name','authority_last_name')).strip():return 'authority_identity_missing'
    return None


def permitted_transport(conn, source):
    if source.get('maintenance_kind'):
        return is_local_safe_mode() and runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
    if is_local_safe_mode():return runtime_value('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
    if not enabled() or not live_campaign_mode():return False
    from .campaign_execution import configuration
    try:configuration()
    except Exception:return False
    if production_campaigns_enabled():return True
    return conn.execute('SELECT hooklight_local_address_authorized(%s) AS allowed',
                        (str(source['authority_email']).strip().lower(),)).fetchone()['allowed']


def context_hash(source):
    # Include configured fields so a change between PDF creation and claim is detected.
    value={**dict(source),'contact':os.getenv('HOOKLIGHT_AUTHORITY_CONTACT','hooklightar@gmail.com')}
    return hashlib.sha256(json.dumps(value,sort_keys=True,default=str,ensure_ascii=False).encode()).hexdigest()


def fields(source):
    def clean(value):
        text=str(value).strip()
        if any(ord(c)<32 or ord(c)==127 for c in text):raise ValueError('Campo institucional con caracteres de control.')
        return text
    brand = source.get('partner_brand') or {}
    partner_name = clean(brand.get('name') or '')
    contact = (brand.get('support_email') or (f'{partner_name} por tu canal habitual' if partner_name else
               os.getenv('HOOKLIGHT_AUTHORITY_CONTACT','').strip() or 'hooklightar@gmail.com'))
    return {'ventana_resultados':str(source.get('results_grace_hours',72)),'organizacion':clean(source['organization_name']),
        'responsable':clean(' '.join(str(source[k] or '').strip() for k in ('authority_first_name','authority_last_name')).strip()),
        'fecha_inicio':source['start_date'].astimezone(LOCAL_TIMEZONE).strftime('%d/%m/%Y'),
        'fecha_fin':source['end_date'].astimezone(LOCAL_TIMEZONE).strftime('%d/%m/%Y'),
        'contacto':clean(contact), 'marca': partner_name}


def sender_name(source):
    partner_name = (source.get('partner_brand') or {}).get('name')
    return f'{partner_name} vía Hooklight' if partner_name else 'Equipo de Hooklight'


def results_pdf(source):
    from .auth import AuthPrincipal
    from .final_report import load_campaign_final_report
    from .pdf_documents import build_authority_results_pdf
    principal=AuthPrincipal('00000000-0000-0000-0000-000000000000','',str(source['organization_id']),source['organization_name'],'analyst',False,'technical')
    report=load_campaign_final_report(source['campaign_id'],principal)
    total=report.metrics['total']
    def rate(metric):
        return next(r for r in total['rates'] if r['metric']==metric and r['unit']=='unique_recipients' and r['population']=='accepted')
    opened,clicked=rate('opened_unique'),rate('clicked_unique')
    # Aggregate projection only. Executed-email examples are already privacy
    # filtered by the report loader; annex labels never include free-text names.
    summary={'sent':total['accepted_deliveries'],'recipients':opened['denominator'],
             'opened':opened['numerator'],'clicked':clicked['numerator'],
             'open_percent':opened['percent'],'click_percent':clicked['percent'],
             'cohort_accredited':True,
             'hooklight_risk_score':getattr(report,'hooklight_risk_score',None),
             'area_segments':getattr(report,'area_segments',()),
             'age_segments':getattr(report,'age_segments',()),
             'reaction_time':report.metrics.get('reaction_time'),
             'individual_clickers':(report.metrics.get('reaction_time') or {}).get('individual_clickers'),
             'authorization_id':str(source['authorization_id']),
             'retention_days':getattr(report,'retention_days',None),
             'sent_emails':getattr(report,'sent_emails',()),
             'request_contact':source.get('partner_brand') or getattr(report, 'request_contact', None),
             'dimension_metrics':report.metrics,
             'research_references':report.metrics.get('research_references',())}
    if getattr(report,'participant_count',0)>0:
        bounced=getattr(report,'unique_bounced_recipients',None)
        if bounced is not None and 0<=bounced<=report.participant_count:
            summary['bounce_percent']=bounced*100/report.participant_count
            summary['unique_bounced']=bounced
            summary['bounce_basis']='Rebotes calculados sobre los destinatarios de la campaña, sin duplicar direcciones.'
    return build_authority_results_pdf(source['organization_name'],source['start_date'],source['end_date'],source['results_closed_at'],summary)


def mime_message(identity, source, rendered, pdf=None):
    message=EmailMessage()
    message['From']=formataddr((sender_name(source),'no-reply@mg.hooklight.org'))
    support = (source.get('partner_brand') or {}).get('support_email')
    if support:
        message['Reply-To'] = str(TypeAdapter(EmailStr).validate_python(support))
    message['To']=str(source['authority_email']).strip().lower()
    message['Subject']=rendered['subject']
    message['Message-ID']=f'<authority-{identity}@hooklight.local>'
    message['X-Hooklight-Administrative-ID']=str(identity)
    message['X-Hooklight-Transport']='mailpit-local-capture'
    message.set_content(rendered['text_body'])
    message.add_alternative(rendered['html_body'],subtype='html')
    if pdf:message.add_attachment(pdf,maintype='application',subtype='pdf',filename='Informe-de-resultados-Hooklight.pdf')
    return message


def process_one(reference_time=None):
    if not enabled():return 'disabled'
    from .campaign_schedule_repository import (sync_authority_notification_jobs,next_authority_notification,
        claim_authority_notification,complete_authority_notification,defer_authority_notification)
    now=reference_time or datetime.now(timezone.utc)
    sync_authority_notification_jobs(now)
    candidate=next_authority_notification(now)
    if candidate is None:return 'idle'
    job,source=candidate
    if eligible_context(source):return 'idle'
    if job['kind']=='results' and (source['pending_execution'] or source['tracking_status']!='closed'):return 'idle'
    digest=context_hash(source)
    try:
        if source.get('maintenance_kind'):
            from .maintenance_notifications import render as render_maintenance
            rendered=render_maintenance(source)
        else:
            rendered=render(job['kind'],fields(source))
        pdf=results_pdf(source) if job['kind']=='results' else None
        if is_local_live_test_mode() or production_campaigns_enabled() or mailpit_n8n_enabled():
            from .administrative_notifications import connection
            from .n8n_orchestrator import _post_json
            with connection() as conn:
                if not permitted_transport(conn,source):return 'idle'
            if mailpit_n8n_enabled():
                # Reuse the LOCAL SMTP preflight before durable admission.
                with open_local_administrative_transport():pass
            if not claim_authority_notification(job,digest,rendered,pdf,now):return 'idle'
            try:
                result=_post_json('hooklight-authority-notification',{'notification_email_id':str(job['id'])},resource=str(job['id']))
                if result.get('state') not in {'sent','uncertain','blocked'}:raise ValueError('Incomplete notification result')
                return result['state']
            except Exception:
                complete_authority_notification(job['id'],False,now)
                return 'uncertain'
        message=mime_message(job['id'],source,rendered,pdf)
        # Opening SMTP performs EHLO/NOOP before a queued job is claimed.
        with open_local_administrative_transport() as smtp:
            if not claim_authority_notification(job,digest,rendered,pdf,now):return 'idle'
            try:
                refused=smtp.send_message(message)
                if refused:raise RuntimeError('Administrative recipient refused')
            except Exception:
                complete_authority_notification(job['id'],False,now)
                return 'uncertain'
            complete_authority_notification(job['id'],True,now)
            return 'sent'
    except Exception:
        # Safe to retry only if the queue entry was never claimed.
        defer_authority_notification(job['id'],now)
        raise


async def run_worker(stop_event):
    while not stop_event.is_set():
        try:result=await asyncio.to_thread(process_one)
        except Exception:
            # Do not print SMTP replies, addresses, PDF content, or source payloads.
            logger.warning('No se completó el ciclo de avisos institucionales. La cola conserva su estado.')
            result='idle'
        try:await asyncio.wait_for(stop_event.wait(),timeout=0.1 if result=='sent' else 30)
        except TimeoutError:continue


# Signed n8n callbacks keep transport ownership in the backend. Mailpit is an
# explicit LOCAL safe opt-in; the external adapter retains its Mailgun gate.
from fastapi import APIRouter, Header, HTTPException
from .administrative_notifications import NotificationReference, NotificationCompletion
from .orchestration_security import require_orchestration, issue_orchestration
router=APIRouter()


@router.post('/internal/n8n/authority-notifications/mailpit',include_in_schema=False)
def capture_via_n8n_mailpit(payload:NotificationReference,x_hooklight_orchestration:str|None=Header(default=None),
        x_hooklight_orchestrated_by:str|None=Header(default=None)):
    """Signed n8n -> API -> Mailpit, matching B10's backend-owned transport."""
    from .administrative_notifications import connection
    from .campaign_schedule_repository import authority_context,complete_authority_notification
    if x_hooklight_orchestrated_by!='hooklight-local-orchestrator-v1':raise HTTPException(403)
    if not enabled() or not mailpit_n8n_enabled():raise HTTPException(409,'El adaptador n8n de Mailpit está cerrado.')
    require_orchestration(x_hooklight_orchestration,'hooklight-authority-notification',str(payload.notification_email_id))
    # Preflight first. Commit the one-time preparation before entering SMTP.
    with open_local_administrative_transport() as smtp:
        with connection() as conn:
            ref=conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s',
                (payload.notification_email_id,)).fetchone()
            if not ref:raise HTTPException(404)
            if ref['kind'] in {'authorization_expiry','operator_digest'}:
                from .maintenance_notifications import context
                source=context(conn,ref,datetime.now(timezone.utc),lock=True)
            else:
                source=authority_context(conn,ref['campaign_id'],ref['authorization_id'],lock=True)
            row=conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s FOR UPDATE',
                (payload.notification_email_id,)).fetchone()
            if row['state']!='dispatching' or row['prepared_at'] is not None:
                raise HTTPException(409,'Aviso no admitido o ya utilizado.')
            if not source or eligible_context(source) or not permitted_transport(conn,source) or row['context_sha256']!=context_hash(source):
                raise HTTPException(409,'El alcance del aviso ya no está autorizado.')
            conn.execute('UPDATE campaign_authority_notifications SET prepared_at=clock_timestamp() WHERE id=%s',(row['id'],))
            rendered={key:row[key] for key in ('subject','text_body','html_body')}
            message=mime_message(row['id'],source,rendered,bytes(row['attachment_pdf']) if row['attachment_pdf'] else None)
        try:
            if smtp.send_message(message):raise RuntimeError('Mailpit refused recipient')
        except Exception:
            complete_authority_notification(row['id'],False,datetime.now(timezone.utc))
            return {'state':'uncertain','transport':'mailpit','orchestrated_by':'n8n'}
        complete_authority_notification(row['id'],True,datetime.now(timezone.utc))
    return {'state':'sent','transport':'mailpit','orchestrated_by':'n8n','notification_email_id':str(row['id'])}


def require_live_adapter(marker):
    if marker!='hooklight-local-orchestrator-v1':raise HTTPException(403)
    if not enabled() or not live_campaign_mode():raise HTTPException(409,'Los avisos externos al responsable están cerrados.')


@router.post('/internal/n8n/authority-notifications/prepare',include_in_schema=False)
def prepare_external(payload:NotificationReference,x_hooklight_orchestration:str|None=Header(default=None),
        x_hooklight_orchestrated_by:str|None=Header(default=None),x_hooklight_mailgun_credential_id:str|None=Header(default=None)):
    import base64
    from .administrative_notifications import connection
    from .campaign_schedule_repository import authority_context
    require_live_adapter(x_hooklight_orchestrated_by)
    require_orchestration(x_hooklight_orchestration,'hooklight-authority-notification',str(payload.notification_email_id))
    if not x_hooklight_mailgun_credential_id or x_hooklight_mailgun_credential_id!=os.getenv('HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID'):raise HTTPException(409,'Credencial incompatible.')
    with connection() as conn:
        ref=conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s',(payload.notification_email_id,)).fetchone()
        if not ref:raise HTTPException(404)
        if ref['kind'] in {'authorization_expiry','operator_digest'}:
            from .maintenance_notifications import context
            source=context(conn,ref,datetime.now(timezone.utc),lock=True)
        else:
            source=authority_context(conn,ref['campaign_id'],ref['authorization_id'],lock=True)
        row=conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s FOR UPDATE',(payload.notification_email_id,)).fetchone()
        if row['state']!='dispatching' or row['prepared_at'] is not None:raise HTTPException(409,'Aviso no admitido o ya utilizado.')
        if not source or eligible_context(source) or not permitted_transport(conn,source) or row['context_sha256']!=context_hash(source):
            conn.execute("UPDATE campaign_authority_notifications SET state='blocked',failure_code='source_or_permission_changed',completed_at=NOW() WHERE id=%s",(row['id'],))
            result=None
        else:
            conn.execute('UPDATE campaign_authority_notifications SET prepared_at=NOW() WHERE id=%s',(row['id'],))
            result={'notification_email_id':str(row['id']),'to_email':row['recipient_email'],'sender_name':sender_name(source),
                'sender_email':'no-reply@mg.hooklight.org','subject':row['subject'],'text_body':row['text_body'],'html_body':row['html_body'],
                'attachment_pdf_base64':base64.b64encode(bytes(row['attachment_pdf'])).decode() if row['attachment_pdf'] else None,
                'completion_capability':issue_orchestration('hooklight-authority-notification-complete',str(row['id']))}
    if result is None:raise HTTPException(409,'El alcance del aviso ya no está autorizado.')
    return result


@router.post('/internal/n8n/authority-notifications/complete',include_in_schema=False)
def complete_external(payload:NotificationCompletion,x_hooklight_orchestration:str|None=Header(default=None),x_hooklight_orchestrated_by:str|None=Header(default=None)):
    from .administrative_notifications import connection
    from .campaign_schedule_repository import complete_authority_notification
    require_live_adapter(x_hooklight_orchestrated_by)
    require_orchestration(x_hooklight_orchestration,'hooklight-authority-notification-complete',str(payload.notification_email_id))
    with connection() as conn:
        row=conn.execute('SELECT prepared_at FROM campaign_authority_notifications WHERE id=%s',(payload.notification_email_id,)).fetchone()
        if not row or row['prepared_at'] is None:raise HTTPException(409,'No se liberó el aviso.')
    accepted=payload.accepted and bool((payload.provider_message_id or '').strip())
    complete_authority_notification(payload.notification_email_id,accepted,datetime.now(timezone.utc),payload.provider_message_id)
    with connection() as conn:return dict(conn.execute('SELECT state,provider_message_id FROM campaign_authority_notifications WHERE id=%s',(payload.notification_email_id,)).fetchone())
