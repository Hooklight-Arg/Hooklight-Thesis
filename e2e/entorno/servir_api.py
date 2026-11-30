"""Inicia la API con uvicorn en Windows cargando antes las DLL de WeasyPrint."""
import os
import sys

if sys.platform == 'win32' and os.environ.get('WEASYPRINT_DLL_DIRECTORIES'):
    import weasyprint  # noqa: F401  (las DLL del renderizador van antes que las de psycopg)

import uvicorn

if __name__ == '__main__':
    uvicorn.run('app.main:app', host='127.0.0.1', port=8010, proxy_headers=False, log_level='warning')
