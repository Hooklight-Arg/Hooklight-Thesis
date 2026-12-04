"""Los errores que ve una persona (401/403/429) salen en español."""
import re
from pathlib import Path

import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

APP = Path(__file__).resolve().parents[2] / 'app'
INGLES = re.compile(r"""detail\s*=\s*f?["'](?![^"']*[áéíóúñ])[^"']*\b(is|are|not|required|invalid|allowed|expired|failed|must|cannot|Too many)\b[^"']*["']""")


def test_no_http_error_detail_in_english_in_auth_and_rate_limits():
    for archivo in ('auth.py', 'rate_limit.py', 'main.py', 'self_service.py', 'entitlements.py', 'login_lockout.py'):
        hallados = [m.group(0) for m in INGLES.finditer((APP / archivo).read_text(encoding='utf-8'))]
        assert hallados == [], f'{archivo}: {hallados}'


def test_public_rate_limit_answers_429_in_spanish():
    from app.rate_limit import rate_limit
    app = FastAPI()
    limite = rate_limit(namespace='qa-mensajes', limit=1, window_seconds=60)

    @app.get('/x', dependencies=[Depends(limite)])
    def x():
        return {'ok': True}

    cliente = TestClient(app)
    assert cliente.get('/x').status_code == 200
    r = cliente.get('/x')
    assert r.status_code == 429 and int(r.headers['Retry-After']) > 0
    assert r.json()['detail'] == 'Demasiados pedidos seguidos. Esperá un momento y volvé a intentar.'


@pytest.mark.parametrize('dependencia', ['require_operator_manage_access', 'require_platform_admin_access'])
def test_forbidden_role_answers_in_spanish(dependencia):
    from fastapi import HTTPException
    from app import auth
    from app.auth import AuthPrincipal
    analyst = AuthPrincipal('u', 'a@example.com', 'org', 'Org', 'analyst', True)
    auth_require = auth.require_authenticated_user
    auth.require_authenticated_user = lambda authorization=None: analyst
    try:
        with pytest.raises(HTTPException) as error:
            getattr(auth, dependencia)('Bearer x')
    finally:
        auth.require_authenticated_user = auth_require
    assert error.value.status_code == 403
    assert re.search(r'[áéíóúñ]|Tu rol|Esta acción', error.value.detail)

