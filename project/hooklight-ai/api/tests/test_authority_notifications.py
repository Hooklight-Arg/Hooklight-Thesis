from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app import authority_notifications as notifications
from app import campaign_schedule_repository as repository
from app.authority_notification_templates import TEMPLATES, render
from app.campaign_scheduler import authority_notification_window, LOCAL_TIMEZONE


NOW=datetime(2027,2,10,12,tzinfo=timezone.utc)


def source():
    return dict(organization_id=uuid4(),campaign_id='synthetic-notices',authorization_id=uuid4(),status='scheduled',activation_status='authorized',
        start_date=NOW+timedelta(days=1,hours=-2),end_date=NOW+timedelta(days=7,hours=14),execution_mode='local_safe',
        results_closed_at=None,tracking_status='open',organization_name='Cooperativa Ejemplo',authority_email='autoridad@example.org',
        authority_first_name='Ana',authority_last_name='Ejemplo',authorization_confirmed=True,accepts_aggregate_reporting=True,
        anonymized_reporting=True,authorized_scope='simulacion_controlada_de_phishing',accepts_no_real_credentials=True,
        accepts_educational_use=True,accepts_data_minimization=True,allowed_start_date=NOW,allowed_end_date=NOW+timedelta(days=10),
        last_sent_at=None,pending_execution=False)


@pytest.mark.parametrize('kind',['before_start','before_end'])
def test_reminder_is_nine_argentina_on_previous_calendar_day(kind):
    data=source()
    due,expires=authority_notification_window(kind,data['start_date'],data['end_date'])
    date=data['start_date'] if kind=='before_start' else data['end_date']
    assert due.astimezone(LOCAL_TIMEZONE).date()==date.astimezone(LOCAL_TIMEZONE).date()-timedelta(days=1)
    assert due.astimezone(LOCAL_TIMEZONE).hour==9
    assert expires<=date


def test_final_report_waits_for_both_actual_send_grace_and_accredited_close():
    data=source();last=NOW
    assert authority_notification_window('results',data['start_date'],data['end_date'],last,None)==(None,None)
    assert authority_notification_window('results',data['start_date'],data['end_date'],None,NOW)==(None,None)
    assert authority_notification_window('results',data['start_date'],data['end_date'],last,NOW)[0]==last+timedelta(hours=72)
    assert authority_notification_window('results',data['start_date'],data['end_date'],last,NOW+timedelta(days=4))[0]==NOW+timedelta(days=4)


@pytest.mark.parametrize('setting,value',[('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED','false'),('HOOKLIGHT_ENVIRONMENT','production'),('HOOKLIGHT_EMAIL_TRANSPORT','mailgun'),('HOOKLIGHT_EMAIL_TRANSPORT','disabled')])
def test_switches_fail_closed_before_database(monkeypatch,setting,value):
    for key,item in dict(HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='true',HOOKLIGHT_ENVIRONMENT='local',HOOKLIGHT_EMAIL_TRANSPORT='mailpit',HOOKLIGHT_MODE='local_safe').items():monkeypatch.setenv(key,item)
    monkeypatch.setenv(setting,value)
    monkeypatch.setattr(repository,'sync_authority_notification_jobs',lambda _:pytest.fail('Must not access DB'))
    assert notifications.process_one()=='disabled'


@pytest.mark.parametrize('field,value',[('authorization_confirmed',False),('activation_status','revoked'),('status','cancelled'),('accepts_aggregate_reporting',False),('authority_email','invalid'),('allowed_end_date',NOW),('authorized_scope','other')])
def test_invalid_or_revoked_source_is_never_admitted(field,value):
    data=source();data[field]=value
    assert notifications.eligible_context(data) is not None


@pytest.mark.parametrize('kind',TEMPLATES)
def test_narration_only_substitutes_documented_fields_and_escapes_html(kind):
    fields=dict(organizacion='<Organización & Hijos>',responsable='Ana Ejemplo',fecha_inicio='11/02/2027',
                fecha_fin='17/02/2027',contacto='contacto@example.org',ventana_resultados='72')
    message=render(kind,fields)
    assert TEMPLATES[kind][1].format_map(fields) in message['text_body']
    assert 'Ante cualquier consulta o inquietud, escribinos' in message['text_body']
    assert 'nadie debe cargar contraseñas' in message['text_body']
    assert 'Equipo de Hooklight\nProyecto académico' in message['text_body']
    assert '{{' not in message['subject']+message['text_body']
    assert '<Organización' not in message['html_body'] and '&lt;Organización &amp; Hijos&gt;' in message['html_body']
    assert 'TRACKING' not in message['html_body']
    if kind=='results':assert 'Te adjuntamos el informe en PDF' in message['text_body']


def test_partner_brand_and_support_are_used_for_the_notice():
    data=source()
    data['partner_brand']={'name':'Norte & Sur','support_email':'apoyo@example.org'}
    rendered=render('before_end',notifications.fields(data))
    message=notifications.mime_message(uuid4(),data,rendered)
    assert 'Norte & Sur vía Hooklight' in str(message['From'])
    assert message['Reply-To']=='apoyo@example.org'
    assert rendered['subject'].startswith('Norte & Sur ·')
    assert 'Norte &amp; Sur' in rendered['html_body']


def setup_worker(monkeypatch,kind='before_start'):
    monkeypatch.setattr(notifications,'enabled',lambda:True)
    data=source();job={'id':uuid4(),'kind':kind,'state':'queued'};calls=[]
    monkeypatch.setattr(repository,'sync_authority_notification_jobs',lambda _:None)
    monkeypatch.setattr(repository,'next_authority_notification',lambda _:(job,data) if job['state']=='queued' else None)
    def claim(*args):
        calls.append('claim');job['state']='dispatching';return True
    def complete(identity,accepted,at):
        calls.append('complete');job['state']='sent' if accepted else 'uncertain'
    monkeypatch.setattr(repository,'claim_authority_notification',claim)
    monkeypatch.setattr(repository,'complete_authority_notification',complete)
    monkeypatch.setattr(repository,'defer_authority_notification',lambda *_:calls.append('defer'))
    @contextmanager
    def transport():
        calls.append('preflight')
        yield SimpleNamespace(send_message=lambda message:calls.append(message) or {})
    monkeypatch.setattr(notifications,'open_local_administrative_transport',transport)
    return job,data,calls


def test_transport_preflight_precedes_claim_and_only_authority_gets_fixed_message(monkeypatch):
    job,data,calls=setup_worker(monkeypatch)
    assert notifications.process_one(NOW)=='sent'
    assert calls[:2]==['preflight','claim']
    message=calls[2]
    assert message['To']=='autoridad@example.org'
    assert message['X-Hooklight-Administrative-ID']==str(job['id'])
    assert message['X-Hooklight-Delivery-ID'] is None
    assert not list(message.iter_attachments())
    assert notifications.process_one(NOW)=='idle'


def test_final_email_carries_generated_pdf_as_mime_attachment(monkeypatch):
    job,data,calls=setup_worker(monkeypatch,'results');data['tracking_status']='closed'
    monkeypatch.setattr(notifications,'results_pdf',lambda _:b'%PDF-synthetic-report')
    assert notifications.process_one(NOW)=='sent'
    attachments=list(calls[2].iter_attachments())
    assert len(attachments)==1
    assert attachments[0].get_content_type()=='application/pdf'
    assert attachments[0].get_payload(decode=True)==b'%PDF-synthetic-report'


@pytest.mark.parametrize('kind', TEMPLATES)
def test_worker_uses_each_lifecycle_template_for_the_claimed_job(monkeypatch, kind):
    _, data, calls = setup_worker(monkeypatch, kind)
    data['tracking_status'] = 'closed' if kind in {'completed', 'results'} else 'open'
    monkeypatch.setattr(notifications, 'results_pdf', lambda _: b'%PDF-synthetic-report')
    assert notifications.process_one(NOW) == 'sent'
    message = calls[2]
    assert TEMPLATES[kind][0] in str(message['Subject'])
    assert bool(list(message.iter_attachments())) == (kind == 'results')


def test_preflight_failure_leaves_queue_unclaimed(monkeypatch):
    job,_,calls=setup_worker(monkeypatch)
    @contextmanager
    def unavailable():
        raise OSError('SMTP unavailable')
        yield
    monkeypatch.setattr(notifications,'open_local_administrative_transport',unavailable)
    with pytest.raises(OSError):notifications.process_one(NOW)
    assert job['state']=='queued' and calls==['defer']


def test_transport_ambiguity_is_terminal_and_never_resent(monkeypatch):
    job,_,calls=setup_worker(monkeypatch)
    def fail(message):raise TimeoutError('Provider may have accepted')
    @contextmanager
    def uncertain():yield SimpleNamespace(send_message=fail)
    monkeypatch.setattr(notifications,'open_local_administrative_transport',uncertain)
    assert notifications.process_one(NOW)=='uncertain'
    assert notifications.process_one(NOW)=='idle'
    assert calls==['claim','complete']


def test_pdf_failure_cannot_send_an_unattached_results_message(monkeypatch):
    job,data,calls=setup_worker(monkeypatch,'results');data['tracking_status']='closed'
    def fail(_):raise ValueError('PDF unavailable')
    monkeypatch.setattr(notifications,'results_pdf',fail)
    with pytest.raises(ValueError):notifications.process_one(NOW)
    assert job['state']=='queued' and calls==['defer']


def test_pdf_projection_excludes_identifiers_titles_and_free_text(monkeypatch):
    PdfReader=pytest.importorskip('pypdf').PdfReader
    data=source();data['results_closed_at']=NOW+timedelta(days=12)
    rates=[{'metric':metric,'unit':'unique_recipients','population':'accepted','numerator':count,'denominator':4,'percent':count*25.0} for metric,count in [('opened_unique',3),('clicked_unique',2)]]
    report=SimpleNamespace(campaign_name='Persona Secreta ana@example.org',metrics={'total':{'accepted_deliveries':16,'rates':rates},'emails':[{'name':'Persona Secreta'}],'research_references':[{'summary':'PRIVATE-RAW-NOTE'}]})
    monkeypatch.setattr('app.final_report.load_campaign_final_report',lambda *_:report)
    content=notifications.results_pdf(data)
    text='\n'.join(page.extract_text() for page in PdfReader(BytesIO(content)).pages)
    for private in ['Persona Secreta','ana@example.org','PRIVATE-RAW-NOTE',data['campaign_id']]:assert private not in text
    assert str(data['authorization_id']) in text  # Institutional authorization, explicitly requested on the cover.
    assert 'Cooperativa Ejemplo' in text and '75%' in text and '50%' in text


def test_external_authority_adapter_requires_its_own_explicit_switch(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_MODE','local_live_test')
    monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailgun');monkeypatch.setenv('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED','true')
    monkeypatch.delenv('HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED',raising=False)
    assert notifications.enabled() is False
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED','true')
    assert notifications.enabled() is True


def test_external_worker_passes_only_persisted_reference_to_signed_orchestrator(monkeypatch):
    from app import administrative_notifications,n8n_orchestrator
    job,data,calls=setup_worker(monkeypatch)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_MODE','local_live_test')
    monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailgun');data['execution_mode']='local_live_test'
    @contextmanager
    def connection():yield object()
    monkeypatch.setattr(administrative_notifications,'connection',connection)
    monkeypatch.setattr(notifications,'permitted_transport',lambda *_:True)
    def post(path,payload,resource):
        assert path=='hooklight-authority-notification'
        assert payload=={'notification_email_id':str(job['id'])} and resource==str(job['id'])
        job['state']='sent';return {'state':'sent'}
    monkeypatch.setattr(n8n_orchestrator,'_post_json',post)
    assert notifications.process_one(NOW)=='sent'
    assert calls==['claim']


def test_external_callbacks_are_closed_and_reject_arbitrary_content():
    from fastapi.testclient import TestClient
    from app.main import app
    client=TestClient(app);identity={'notification_email_id':str(uuid4())}
    assert client.post('/internal/n8n/authority-notifications/prepare',json=identity).status_code==403
    assert client.post('/internal/n8n/authority-notifications/prepare',json={**identity,'to_email':'forged@example.org'}).status_code==422
    assert client.post('/internal/n8n/authority-notifications/prepare',json=identity,headers={'X-Hooklight-Orchestrated-By':'hooklight-local-orchestrator-v1'}).status_code==409


def test_importable_provider_workflow_is_inactive_and_carries_binary_pdf():
    import json
    from pathlib import Path
    root=Path(__file__).resolve().parents[3]/'workflows/import-disabled'
    workflow=json.loads((root/'Workflow 13 - Hooklight Authority Campaign Notifications.json').read_text(encoding='utf-8'))
    assert workflow['active'] is False
    assert all(not node.get('retryOnFail',False) for node in workflow['nodes'])
    code=next(node for node in workflow['nodes'] if node['type']=='n8n-nodes-base.code')
    assert "mimeType:'application/pdf'" in code['parameters']['jsCode']
    send=next(node for node in workflow['nodes'] if node['type']=='n8n-nodes-base.mailgun')
    assert 'report' in send['parameters']['attachments']
