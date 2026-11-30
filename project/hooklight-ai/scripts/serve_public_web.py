"""Serve the public UI with the same security policy as the API.

Image entrypoint: python /app/serve_public_web.py --directory /web --port 8765
"""
import argparse
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import os
import re
from urllib.parse import urlsplit
from app.security_headers import headers


VIDEO_RANGE = re.compile(r"bytes=([0-9]{0,19})-([0-9]{0,19})", re.IGNORECASE)
DEFAULT_SITE_ORIGIN = "https://hooklight.org"


def subscription_document(landing):
    """Reuse the current landing components, never a second version of their markup."""
    prefix = landing[:landing.index('  <main id="contenido">')]
    plans = landing[landing.index('    <section class="plans-section"'):landing.index('    <section class="security-section"')]
    start = landing.index('    <section class="contact-section"')
    contact = landing[start:landing.index('    </section>', start) + len('    </section>')]
    footer = landing[landing.index('  <footer'):]
    summary = '''<article class="plan-card" id="resumen-suscripcion" aria-labelledby="subscription-title" tabindex="-1">
      <div class="plan-name-row"><h3 id="subscription-title">Tu selección</h3><span class="plan-audience" data-subscription-audience></span></div>
      <p data-subscription-description role="status">Cargando tu selección…</p>
      <p class="plan-price"><span class="plan-price-main" data-subscription-price>Cargando…</span><span class="plan-billing" data-subscription-period></span></p>
      <ul data-subscription-details></ul>
      <p data-subscription-comparison hidden></p>
      <aside class="addon-recommendation" data-subscription-advice hidden><p></p><a class="plan-card-cta" data-subscription-upgrade href="/planes">Ver plan recomendado</a></aside>
      <button class="plan-card-cta" type="button" data-product-signup="/planes#plan-gratis" aria-haspopup="dialog" aria-controls="product-account-dialog" aria-expanded="false" data-subscription-signup hidden>Crear cuenta gratis</button>
      <a class="plan-card-cta" href="#contacto" data-subscription-contact hidden>Continuar con el alta</a>
      <a class="plan-card-cta" href="#planes">Cambiar opciones</a>
    </article>'''
    plans = plans.replace('<p class="plans-note">', summary + '\n        <p class="plans-note">')
    document = prefix + '  <main id="contenido">\n' + plans + contact + '\n  </main>\n' + footer
    document = document.replace('<body>', '<body data-subscription-page>')
    document = document.replace('data-product-signup="/#plan-gratis"', 'data-product-signup="/planes#plan-gratis"')
    document = document.replace('<title>Hooklight | Detectá riesgos antes de actuar</title>', '<title>Elegí tu plan | Hooklight</title>')
    document = document.replace('href="https://hooklight.org/"', 'href="https://hooklight.org/planes"')
    document = document.replace('content="https://hooklight.org/"', 'content="https://hooklight.org/planes"')
    document = document.replace('content="Hooklight | Detectá riesgos antes de actuar"', 'content="Elegí tu plan | Hooklight"')
    # The same relative assets must work at both /planes and /planes/.
    document = re.sub(r'\b(src|href)="(?![a-zA-Z][a-zA-Z0-9+.-]*:|/|#|\?)([^\"]+)"', r'\1="/\2"', document)
    for anchor in ('inicio', 'seguridad', 'preguntas', 'solucion'):
        document = document.replace(f'href="#{anchor}"', f'href="/#{anchor}"')
    return document


def public_site_origin():
    origin = os.getenv("HOOKLIGHT_PUBLIC_SITE_ORIGIN", DEFAULT_SITE_ORIGIN).strip().rstrip("/")
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.path or parsed.query or
            parsed.fragment or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", parsed.netloc)):
        raise ValueError("HOOKLIGHT_PUBLIC_SITE_ORIGIN must be a public HTTPS origin")
    return origin


class SecurePublicHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        # Browsers request individual ranges when seeking in an MP4.
        self.video_bytes_left = None
        if urlsplit(self.path).path in {'/planes', '/planes/'}:
            landing = Path(self.directory) / 'index.html'
            if landing.is_file():
                return self.site_document(landing, HTTPStatus.OK,
                    data=subscription_document(landing.read_text(encoding='utf-8-sig')).encode())
        path = Path(self.translate_path(self.path))
        if path.is_dir() and urlsplit(self.path).path.endswith("/"):
            path /= "index.html"
        if path.is_file() and (path.suffix.lower() == ".html" or path.name in {"robots.txt", "sitemap.xml"}):
            return self.site_document(path, HTTPStatus.OK)

        byte_range = VIDEO_RANGE.fullmatch(self.headers.get('Range', ''))
        if (self.command != 'GET' or not byte_range or self.headers.get('If-Range')
                or self.headers.get('If-Modified-Since')):
            return super().send_head()
        first, last = byte_range.groups()
        if path.suffix.lower() != '.mp4' or not (first or last):
            return super().send_head()
        try:
            video = path.open('rb')
        except OSError:
            return super().send_head()

        info = os.fstat(video.fileno())
        size = info.st_size
        start = int(first) if first else max(size - int(last), 0)
        end = min(int(last), size - 1) if first and last else size - 1
        if start > end:
            video.close()
            self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
            self.send_header('Content-Range', f'bytes */{size}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None

        video.seek(start)
        self.video_bytes_left = end - start + 1
        self.send_response(HTTPStatus.PARTIAL_CONTENT)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(self.video_bytes_left))
        self.send_header('Last-Modified', self.date_time_string(info.st_mtime))
        self.end_headers()
        return video

    def site_document(self, path, status, data=None):
        data = (path.read_bytes() if data is None else data).replace(DEFAULT_SITE_ORIGIN.encode(), public_site_origin().encode())
        self.send_response(status)
        self.send_header("Content-Type", f"{self.guess_type(path)}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return BytesIO(data)

    def send_error(self, code, message=None, explain=None):
        missing = Path(self.directory) / "404.html"
        if code == HTTPStatus.NOT_FOUND and missing.is_file():
            with self.site_document(missing, code) as content:
                if self.command != "HEAD":
                    self.copyfile(content, self.wfile)
            return
        super().send_error(code, message, explain)

    def copyfile(self, source, outputfile):
        if self.video_bytes_left is None:
            return super().copyfile(source, outputfile)
        while self.video_bytes_left > 0:
            chunk = source.read(min(self.video_bytes_left, 64 * 1024))
            if not chunk:
                break
            outputfile.write(chunk)
            self.video_bytes_left -= len(chunk)

    def end_headers(self):
        public_https=os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL','').startswith('https://')
        host = self.headers.get("Host") if hasattr(self, "headers") else None
        local_web = (
            not public_https and os.getenv("HOOKLIGHT_ENVIRONMENT", "local").strip().lower() == "local"
            and host in {"127.0.0.1:8765", "localhost:8765"}
        )
        browser_api_origin = "http://127.0.0.1:8010" if local_web else ""
        for key,value in headers(Path(self.directory), https=public_https, allow_external_fonts=False,
                                 browser_api_origin=browser_api_origin).items():
            self.send_header(key,value)
        super().end_headers()


if __name__=='__main__':
    public_site_origin()
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',default='/web')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--bind',default='0.0.0.0')
    args=parser.parse_args()
    ThreadingHTTPServer((args.bind,args.port),partial(SecurePublicHandler,directory=args.directory)).serve_forever()
