from datetime import datetime,timedelta,timezone
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app import scheduled_maintenance as jobs
from app import maintenance_notifications as mail
from app import intake_drafts


@pytest.mark.parametrize('path',[
    '/internal/retention/anonymize-expired','/internal/drafts/cleanup-abandoned',
    '/internal/authorizations/expiry-notices','/internal/operator/pending-digest'])
def test_cron_endpoints_require_private_credential_before_database(monkeypatch,path):
    app=FastAPI();app.include_router(jobs.router);client=TestClient(app)
    monkeypatch.setattr(jobs,'connection',lambda:pytest.fail('Unauthorized DB access'))
    monkeypatch.delenv('HOOKLIGHT_MAINTENANCE_TOKEN_FILE',raising=False)
    monkeypatch.delenv('HOOKLIGHT_MAINTENANCE_TOKEN',raising=False)
    assert client.post(path).status_code==503
    monkeypatch.setenv('HOOKLIGHT_MAINTENANCE_TOKEN','test-maintenance-token-with-at-least-32-bytes')
    assert client.post(path).status_code==403
    assert client.post(path,headers={'X-Hooklight-Maintenance-Token':'wrong'}).status_code==403


def test_anonymization_uses_owner_entry_point_with_server_clock(monkeypatch):
    statements=[]
    class Conn:
        def __enter__(self):return self
        def __exit__(self,*_):return False
        def execute(self,query,params=None):
            statements.append((query,params))
            return self
        def fetchone(self):return {'result':{'anonymized_campaigns':0,'deferred_campaigns':0}}
    monkeypatch.setenv('HOOKLIGHT_MAINTENANCE_TOKEN','test-maintenance-token-with-at-least-32-bytes')
    monkeypatch.setattr(jobs,'is_local_environment',lambda:False)
    monkeypatch.setattr(jobs,'connection',lambda:Conn())
    app=FastAPI();app.include_router(jobs.router);client=TestClient(app)
    r=client.post('/internal/retention/anonymize-expired',headers={'X-Hooklight-Maintenance-Token':'test-maintenance-token-with-at-least-32-bytes'})
    assert r.status_code==200 and r.json()=={'anonymized_campaigns':0,'deferred_campaigns':0}
    assert statements[-1]==('SELECT hooklight_run_retention_maintenance() AS result',None)
    assert not any('hooklight_anonymize_expired' in q for q,_ in statements)


@pytest.mark.parametrize('value',['0','-1','not-days','36501'])
def test_invalid_configuration_does_not_silently_change_retention(monkeypatch,value):
    monkeypatch.setenv('HOOKLIGHT_DRAFT_RETENTION_DAYS',value)
    with pytest.raises(ValueError):intake_drafts.retention_days()


def test_draft_mail_uses_configured_days_without_including_participants(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DRAFT_RETENTION_DAYS','30')
    msg=intake_drafts.draft_message({'responsible_email':'authority@example.org'},'private-code')
    assert '30 días' in msg.get_content()


def test_expiry_narration_escapes_organization_and_never_grants_renewal():
    source={'maintenance_kind':'authorization_expiry','organization_name':'<Org & Uno>',
            'allowed_end_date':datetime(2027,2,8,2,tzinfo=timezone.utc),
            'renewal_instruction':'Solicite su enlace privado.'}
    result=mail.render(source)
    assert '07/02/2027' in result['text_body']
    assert 'nueva autorización' in result['text_body']
    assert '&lt;Org &amp; Uno&gt;' in result['html_body']
    assert '<Org' not in result['html_body']


def test_digest_contains_counts_and_short_list_without_tracking():
    result=mail.render({'maintenance_kind':'operator_digest','counts':dict(request=2,intake=1,renewal=3,scope=4),
        'items':[dict(name='<Cooperativa>',kind='request')],'operator_url':'http://127.0.0.1:8010/operator/'})
    assert 'actualización: 3' in result['text_body']
    assert 'Renovaciones: 3' in result['text_body'] and 'alcance: 4' in result['text_body']
    assert '&lt;Cooperativa&gt;' in result['html_body']
    assert 'TRACKING' not in result['html_body']


def test_daily_workflow_is_private_inactive_and_uses_argentina_timezone():
    path=Path(__file__).resolve().parents[4]/'n8n/flujos/Workflow 14 - Hooklight Scheduled Maintenance.json'
    workflow=json.loads(path.read_text(encoding='utf-8'))
    assert workflow['active'] is False
    assert workflow['settings']['timezone']=='America/Argentina/Buenos_Aires'
    requests=[n for n in workflow['nodes'] if n['type']=='n8n-nodes-base.httpRequest']
    assert len(requests)==4
    assert all(n['parameters']['genericAuthType']=='httpHeaderAuth' for n in requests)
    assert all(n['retryOnFail'] for n in requests)
    assert all('sendBody' not in n['parameters'] for n in requests)
