import importlib.util
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.request import Request, urlopen
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

ROOT=Path(__file__).resolve().parents[5]
spec=importlib.util.spec_from_file_location('subscription_public_server',ROOT/'aplicacion/servidor/scripts/serve_public_web.py')
server=importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def test_subscription_page_reuses_current_landing_components_and_form():
    landing=(ROOT/'aplicacion/web/index.html').read_text(encoding='utf-8-sig')
    page=server.subscription_document(landing)
    assert 'data-subscription-page' in page
    assert 'id="resumen-suscripcion"' in page
    assert page.count('id="contact-form"')==1
    assert page.count('id="plan-gratis"')==1
    assert 'id="comparar-planes"' in page and 'id="tramo-pro-50"' in page
    assert 'class="plan-card plan-card-plus" id="plan-plus"' in page
    assert 'href="/hooklight-website.css?' in page and 'src="/plan-state.js?' in page
    assert 'href="/#seguridad"' in page
    # The actual form fields and account component are reused without a second form.
    form=landing[landing.index('<form class="contact-form"'):landing.index('</form>',landing.index('<form class="contact-form"'))+7]
    assert form in page
    assert '<style' not in page and '<style' not in landing


def test_partner_catalog_reuses_commercial_authority(monkeypatch):
    from app import partner_commercial as commercial
    app=FastAPI()
    app.include_router(commercial.router)
    monkeypatch.setitem(commercial.TERMS,'reseller',dict(commission_percent=55,pays_console=True,console_monthly_usd=23))
    result=TestClient(app).get('/v1/plans/partners')
    assert result.status_code==200
    plan=next(row for row in result.json() if row['code']=='reseller')
    assert plan['price_usd']==23 and plan['commission_percent']==55


def test_public_server_get_and_head_serve_complete_plans_page():
    httpd=ThreadingHTTPServer(('127.0.0.1',0),partial(server.SecurePublicHandler,directory=str(ROOT/'aplicacion/web')))
    worker=Thread(target=httpd.serve_forever,daemon=True)
    worker.start()
    try:
        url=f'http://127.0.0.1:{httpd.server_port}/planes?aud=empresa&tramo=50&productos=guard,academy'
        with urlopen(url,timeout=5) as response:
            body=response.read()
            assert response.status==200
            assert b'data-subscription-page' in body and b'id="contact-form"' in body
            assert response.headers['Content-Type'].startswith('text/html')
        with urlopen(Request(url,method='HEAD'),timeout=5) as response:
            assert response.status==200
            assert int(response.headers['Content-Length'])==len(body)
            assert response.read()==b''
    finally:
        httpd.shutdown()
        httpd.server_close()
        worker.join(timeout=5)


@pytest.mark.parametrize('target', ['/planes','/planes/','/planes#plan-gratis',
    '/planes?aud=persona&plan=plus#resumen-suscripcion',
    '/planes?aud=empresa&tramo=50&productos=guard%2Cacademy#resumen-suscripcion',
    '/planes?aud=empresa&plan=pro&tramo=135', '/planes?aud=partner&plan=reseller'])
def test_existing_registration_can_return_to_exact_selection(target):
    from app.self_service import return_target
    assert return_target(target)==target


@pytest.mark.parametrize('target', ['//evil.test/planes?aud=persona&plan=plus',
    'https://evil.test/planes?aud=persona&plan=plus', '/planes?aud=persona&redirect=https://evil.test',
    '/planes?aud=persona&aud=empresa&plan=plus', '/planes?aud=persona&plan=pro',
    '/planes?aud=empresa&tramo=0', '/planes?aud=empresa&tramo=1000001',
    '/planes?aud=persona&plan=sueltos&productos=guard,academy',
    '/planes?aud=partner&productos=guard', '/planes?aud=persona&plan=sueltos',
    '/planes?aud=persona&plan=plus#https://evil.test', '/planes?aud=persona\r\n&plan=plus'])
def test_return_to_plans_does_not_expand_redirect_authority(target):
    from app.self_service import return_target
    assert return_target(target)=='/'
