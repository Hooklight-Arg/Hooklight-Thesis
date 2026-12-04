"""F2: explicit browser boundary and hashes from shipped sources only."""
import asyncio
import base64
import hashlib
from pathlib import Path

import pytest
from app.security_headers import SecurityHeadersMiddleware, content_policy, headers


def test_policy_hashes_trusted_script_and_style_but_not_untrusted_html(tmp_path):
    script="document.documentElement.dataset.theme='dark';"
    style='color:red'
    (tmp_path/'page.html').write_text(f'<script>{script}</script><p style="{style}">Test</p>',encoding='utf-8')
    policy=content_policy(str(tmp_path))
    for value in (script,style):
        expected=base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()
        assert f"'sha256-{expected}'" in policy
    assert 'unsafe-inline' not in policy and 'unsafe-eval' not in policy
    assert "script-src-attr 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "object-src 'none'" in policy


@pytest.mark.parametrize('environment,enabled,https,expected',[
    ('local','true',True,False),('production','false',True,False),
    ('production','true',False,False),('production','true',True,True)])
def test_hsts_requires_production_explicit_opt_in_and_https(monkeypatch,tmp_path,environment,enabled,https,expected):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT',environment)
    monkeypatch.setenv('HOOKLIGHT_HSTS_ENABLED',enabled)
    assert ('Strict-Transport-Security' in headers(tmp_path,https=https))==expected


@pytest.mark.parametrize('status',[200,401,403,404,422,500])
def test_middleware_secures_responses_and_preserves_token_referrer(status):
    messages=[]
    async def endpoint(scope,receive,send):
        await send({'type':'http.response.start','status':status,'headers':[(b'referrer-policy',b'no-referrer')]})
        await send({'type':'http.response.body','body':b''})
    async def send(message): messages.append(message)
    asyncio.run(SecurityHeadersMiddleware(endpoint)({'type':'http','scheme':'http'},None,send))
    result=dict(messages[0]['headers'])
    assert result[b'referrer-policy']==b'no-referrer'
    assert result[b'x-content-type-options']==b'nosniff'
    assert result[b'x-frame-options']==b'DENY'
    assert b'strict-transport-security' not in result


def test_default_referrer_policy():
    assert headers(Path(__file__).parent)['Referrer-Policy']=='strict-origin-when-cross-origin'


def test_real_app_only_successful_public_intake_logos_allow_caching():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    manifest = client.get('/intake/brand-logos/manifest.json')
    assert manifest.status_code == 200
    assert manifest.headers['cache-control'] == 'no-cache'
    assert manifest.headers['referrer-policy'] == 'no-referrer'

    logo = manifest.json()['arca']['file']
    for path, status, cache in [
        (f'/intake/brand-logos/{logo}', 200, 'no-cache'),
        (f"/intake/brand-logos/{'a' * 20}.png", 404, 'no-store'),
        ('/intake/', 200, 'no-store'),
        ('/intake/intake.css', 200, 'no-store'),
    ]:
        response = client.get(path)
        assert response.status_code == status
        assert response.headers['cache-control'] == cache
        assert response.headers['referrer-policy'] == 'no-referrer'


def test_real_app_unhandled_error_keeps_headers_and_hides_exception():
    from fastapi.testclient import TestClient
    from app.main import app
    async def fail(): raise RuntimeError('private internal detail must never be exported')
    from fastapi.routing import APIRoute
    route=APIRoute('/f2-test-unhandled',fail,methods=['GET'])
    app.router.routes.append(route)
    try:
        response=TestClient(app,raise_server_exceptions=False).get('/f2-test-unhandled')
        assert response.status_code==500
        assert response.headers['x-content-type-options']=='nosniff'
        assert response.headers['x-frame-options']=='DENY'
        assert 'private internal detail' not in response.text
    finally:
        app.router.routes.remove(route)
