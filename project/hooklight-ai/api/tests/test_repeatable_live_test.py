import pytest
from fastapi.testclient import TestClient
from fastapi.responses import Response
from app.main import app
from app import live_test, local_delivery_worker, public_tracking_gateway
from test_operator_api import operator_headers


def test_client_cannot_access_live_controls_or_internal_data():
    client=TestClient(app)
    headers=operator_headers('analyst')
    for route in ['/v1/operator/live-tests/other/preview','/v1/operator/audit','/v1/operator/intakes','/v1/operator/overview','/v1/operator/campaigns/other/drafts']:
        assert client.get(route,headers=headers).status_code==403
    for action in ['generate','approve','send','client-session']:
        assert client.post('/v1/operator/live-tests/other/'+action,headers=headers,json={}).status_code==403


def test_outside_allowlist_rejected_before_database(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_LIVE_TEST_ALLOWLIST','authorized@example.com')
    monkeypatch.setattr(live_test,'database',lambda *_: pytest.fail('Must reject before DB'))
    r=TestClient(app).post('/v1/operator/live-tests',headers=operator_headers('platform_admin'),json={'recipient_email':'other@example.com','confirmation':'PREPARAR SIN ENVIAR'})
    assert r.status_code==409


@pytest.mark.parametrize('mode,enabled,selected',[('local_safe','true','new'),('local_live_test','false','new'),('local_live_test','true','wrong')])
def test_worker_fail_closed_before_live_claim(monkeypatch,mode,enabled,selected):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setenv('HOOKLIGHT_MODE',mode)
    monkeypatch.setenv('HOOKLIGHT_EMAIL_TRANSPORT','mailgun')
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL','not-contacted')
    monkeypatch.setenv('HOOKLIGHT_LIVE_TEST_SEND_ENABLED',enabled)
    monkeypatch.setenv('HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID',selected)
    monkeypatch.setattr(local_delivery_worker,'_require_campaign_scope',lambda *_: None)
    monkeypatch.setattr(local_delivery_worker,'_claim_next_live_test_delivery',lambda *_: pytest.fail('No reservation allowed'))
    with pytest.raises(RuntimeError): local_delivery_worker.process_next_orchestrated_delivery('new','org')


@pytest.mark.parametrize('enabled,confirmation,hash_value',[(False,'ENVIAR 1 CORREO REAL A authorized@example.com','a'*64),(True,'wrong','a'*64),(True,'ENVIAR 1 CORREO REAL A authorized@example.com','b'*64)])
def test_send_requires_all_gates_and_exact_review(monkeypatch,enabled,confirmation,hash_value):
    monkeypatch.setattr(live_test,'preview_test',lambda *_: {'send_enabled':enabled,'preview_hash':'a'*64,'content':{'recipient':'authorized@example.com'}})
    monkeypatch.setattr(live_test,'orchestrate_delivery',lambda *_: pytest.fail('No send allowed'))
    response=TestClient(app).post('/v1/operator/live-tests/new/send',headers=operator_headers('platform_admin'),json={'preview_hash':hash_value,'confirmation':confirmation})
    assert response.status_code in (409,422)


def test_gateway_denies_everything_except_exact_tracking_and_webhook(monkeypatch):
    public_tracking_gateway._requests.clear()
    seen=[]
    monkeypatch.setattr(public_tracking_gateway,'forward',lambda path,body=None: seen.append((path,body)) or Response('ok'))
    client=TestClient(public_tracking_gateway.app)
    for route in ['/operator/','/v1/auth/local-login','/internal/n8n/operator/campaigns/new/deliver','/docs','/openapi.json','/health/ready','/track/local/preview']:
        assert client.get(route).status_code in (404,405)
    url='/track/local/11111111-1111-4111-8111-111111111111/click'
    assert client.get(url+'?sig=invalid').status_code==404
    assert client.get(url+'?sig='+'a'*43).status_code==200
    assert client.post('/webhooks/mailgun',json={'signature':'synthetic'}).status_code==200
    assert client.post('/webhooks/mailgun',content=b'x'*65537,headers={'Content-Type':'application/json'}).status_code==413
    assert len(seen)==2
    assert all(not path.startswith('/internal') for path,_ in seen)


def test_gateway_rate_limit():
    public_tracking_gateway._requests.clear()
    client=TestClient(public_tracking_gateway.app)
    for _ in range(120): assert client.get('/blocked').status_code==404
    assert client.get('/blocked').status_code==429
    public_tracking_gateway._requests.clear()


def test_public_preflight_requires_live_mode_fresh_signature(monkeypatch):
    import time
    from fastapi import HTTPException
    timestamp=int(time.time());nonce='a'*32
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setenv('HOOKLIGHT_MODE','local_live_test')
    sig=live_test.preflight_signature(timestamp,nonce)
    assert live_test.public_preflight(timestamp,nonce,sig)['challenge']==nonce
    for ts,signature in [(timestamp-120,sig),(timestamp,'invalid')]:
        with pytest.raises(HTTPException):live_test.public_preflight(ts,nonce,signature)
    monkeypatch.setenv('HOOKLIGHT_MODE','local_safe')
    with pytest.raises(HTTPException):live_test.public_preflight(timestamp,nonce,sig)


def test_unreachable_tunnel_blocks_before_arming(monkeypatch):
    monkeypatch.setattr(live_test,'preview_test',lambda *_: {'send_enabled':True,'preview_hash':'a'*64,'content':{'recipient':'authorized@example.com'}})
    monkeypatch.setattr(live_test,'tracking_base_url',lambda:'https://qa.trycloudflare.com')
    def unavailable(*args,**kwargs):raise TimeoutError()
    monkeypatch.setattr(live_test.urllib.request,'urlopen',unavailable)
    monkeypatch.setattr(live_test,'database',lambda *_:pytest.fail('No reservation without a live origin'))
    response=TestClient(app).post('/v1/operator/live-tests/new/send',headers=operator_headers('platform_admin'),json={'preview_hash':'a'*64,'confirmation':'ENVIAR 1 CORREO REAL A authorized@example.com'})
    assert response.status_code==409
