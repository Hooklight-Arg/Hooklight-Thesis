"""Inicia la API con uvicorn en Windows cargando antes las DLL de WeasyPrint.

Solo en QA nativo: si HOOKLIGHT_QA_RUNNER_TOKEN está definida, los frenos por IP (app.rate_limit) dejan pasar
los pedidos que traen la cabecera X-Hooklight-QA-Runner con ese token (lista blanca del runner de pruebas).
Los demás pedidos (y las pruebas que verifican los frenos, que no mandan la cabecera) siguen limitados igual.
No modifica el producto: envuelve la fábrica rate_limit antes de que la API la importe.
"""
import hmac
import os
import sys

if sys.platform == 'win32' and os.environ.get('WEASYPRINT_DLL_DIRECTORIES'):
    import weasyprint  # noqa: F401  (las DLL del renderizador van antes que las de psycopg)

import uvicorn


def lista_blanca_del_runner(token: str) -> None:
    from fastapi import Request
    from app import rate_limit as rl
    original = rl.rate_limit
    esperado = token.encode()

    def rate_limit(**opciones):
        dependencia = original(**opciones)

        def con_lista_blanca(request: Request) -> None:
            recibido = request.headers.get('x-hooklight-qa-runner', '').encode()
            if recibido and hmac.compare_digest(recibido, esperado):
                return None
            return dependencia(request)
        return con_lista_blanca

    rl.rate_limit = rate_limit
    for nombre, opciones in {
        'limit_auth_exchange': dict(namespace='oidc-exchange', limit=10, window_seconds=300),
        'limit_local_login': dict(namespace='local-login', limit=10, window_seconds=300),
        'limit_email_analysis': dict(namespace='email-analysis', limit=30, window_seconds=60),
        'limit_verify_consultation': dict(namespace='verify-consultation', limit=10, window_seconds=60),
        'limit_intake_submission': dict(namespace='intake-submission', limit=10, window_seconds=300),
        'limit_participants_parse': dict(namespace='participants-parse', limit=15, window_seconds=300),
        'limit_brands_match': dict(namespace='brands-match', limit=30, window_seconds=60),
    }.items():
        if hasattr(rl, nombre):
            setattr(rl, nombre, rate_limit(**opciones))


if __name__ == '__main__':
    token = os.environ.get('HOOKLIGHT_QA_RUNNER_TOKEN', '')
    if token and os.environ.get('HOOKLIGHT_ENVIRONMENT') == 'local':
        lista_blanca_del_runner(token)
    uvicorn.run('app.main:app', host='127.0.0.1', port=8010, proxy_headers=False, log_level='warning')
