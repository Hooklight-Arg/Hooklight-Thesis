"""Browser policy compiled only from shipped UI sources, never response/user HTML."""
import base64
from functools import lru_cache
import hashlib
from html.parser import HTMLParser
import os
from pathlib import Path
import re


def _hash(text):
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


class _Inline(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.scripts=set(); self.styles=set(); self.attributes=set(); self.tag=None; self.parts=[]

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if attrs.get('style'): self.attributes.add(_hash(attrs['style']))
        if tag in {'style','script'} and not attrs.get('src'):
            self.tag=tag; self.parts=[]

    def handle_data(self, data):
        if self.tag: self.parts.append(data)

    def handle_endtag(self, tag):
        if tag==self.tag:
            (self.scripts if tag=='script' else self.styles).add(_hash(''.join(self.parts)))
            self.tag=None


@lru_cache(maxsize=4)
def content_policy(source, *, allow_external_fonts=True, browser_api_origin=""):
    parser=_Inline()
    for path in sorted(Path(source).rglob('*.html')):
        parser.feed(path.read_text(encoding='utf-8'))
    # Constant attributes in trusted client templates also have exact hashes.
    for path in sorted(Path(source).glob('*.js')):
        text=path.read_text(encoding='utf-8')
        for match in re.finditer(r'\bstyle="([^"\n]*)"',text):
            if '${' not in match[1]: parser.attributes.add(_hash(match[1]))
    scripts=" ".join(sorted(parser.scripts))
    styles=" ".join(sorted(parser.styles))
    attrs=" ".join(sorted(parser.attributes))
    # Explicit sibling origins are required when web and API use separate ports.
    origins=[]
    from urllib.parse import urlsplit
    configured = [os.getenv(key, '') for key in
                  ('HOOKLIGHT_PUBLIC_WEB_BASE_URL','HOOKLIGHT_LOCAL_BASE_URL','HOOKLIGHT_BROWSER_API_ORIGIN')]
    for origin in [*configured, browser_api_origin]:
        value=urlsplit(origin)
        if value.scheme in {'http','https'} and value.netloc and not value.username:
            origins.append(value.scheme+'://'+value.netloc)
    font_styles = " https://fonts.googleapis.com" if allow_external_fonts else ""
    font_hosts = " https://fonts.gstatic.com" if allow_external_fonts else ""
    return '; '.join([
        "default-src 'self'", "base-uri 'self'", "object-src 'none'",
        "frame-ancestors 'none'", "form-action 'self'",
        "script-src 'self' "+scripts, "script-src-attr 'none'",
        "style-src 'self'"+font_styles+" "+styles,
        "style-src-attr 'unsafe-hashes' "+attrs,
        "font-src 'self'"+font_hosts+" data:",
        "img-src 'self' data: blob: https:",
        "connect-src 'self' "+' '.join(sorted(set(origins))),
        "frame-src 'self' blob:", "worker-src 'self' blob:",
    ])


def headers(source, *, https=False, docs_path=None, allow_external_fonts=True, browser_api_origin=""):
    result={
        'X-Content-Type-Options':'nosniff',
        'X-Frame-Options':'DENY',
        'Referrer-Policy':'strict-origin-when-cross-origin',
        'Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()',
        'Content-Security-Policy':content_policy(
            str(source), allow_external_fonts=allow_external_fonts, browser_api_origin=browser_api_origin),
    }
    if docs_path in {'/docs','/redoc','/docs/oauth2-redirect'}:
        # Only the library's constant documentation bootstrap is trusted here.
        # Never derive an allowlist from arbitrary application response HTML.
        from fastapi.openapi.docs import get_swagger_ui_html,get_redoc_html,get_swagger_ui_oauth2_redirect_html
        if docs_path=='/docs':
            document=get_swagger_ui_html(openapi_url='/openapi.json',title='API',oauth2_redirect_url='/docs/oauth2-redirect')
        elif docs_path=='/redoc':
            document=get_redoc_html(openapi_url='/openapi.json',title='API')
        else:
            document=get_swagger_ui_oauth2_redirect_html()
        inline=_Inline();inline.feed(document.body.decode())
        policy=result['Content-Security-Policy']
        policy=policy.replace("script-src 'self' ","script-src 'self' https://cdn.jsdelivr.net "+' '.join(sorted(inline.scripts))+' ')
        policy=policy.replace("style-src 'self' ","style-src 'self' https://cdn.jsdelivr.net "+' '.join(sorted(inline.styles))+' ')
        result['Content-Security-Policy']=policy
    if (https and os.getenv('HOOKLIGHT_ENVIRONMENT')=='production'
            and os.getenv('HOOKLIGHT_HSTS_ENABLED','false').lower()=='true'):
        result['Strict-Transport-Security']='max-age=31536000'
    return result


class SecurityHeadersMiddleware:
    """ASGI boundary covers errors as well as streamed/download responses."""
    def __init__(self, app):
        self.app=app

    async def __call__(self, scope, receive, send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        async def secure(message):
            if message['type']=='http.response.start':
                existing=list(message.get('headers',[]))
                path = scope.get('path', '')
                if path.startswith(('/intake/','/reviews/','/partner/activar','/partner/inscripcion','/operator/recupero','/partner/recupero')):
                    public_logo = message['status'] in {200, 206, 304} and re.fullmatch(
                        r'/intake/brand-logos/(?:manifest\.json|[a-f0-9]{20}\.png)', path,
                    )
                    overrides = [(b'referrer-policy', b'no-referrer')]
                    if not public_logo:
                        overrides.append((b'cache-control', b'no-store'))
                    replaced = {name for name, _ in overrides}
                    existing = [(name, value) for name, value in existing if name.lower() not in replaced]
                    existing.extend(overrides)
                names={k.lower() for k,v in existing}
                for key,value in headers(Path(__file__).with_name('static'),https=scope.get('scheme')=='https',docs_path=scope.get('path')).items():
                    if key.lower().encode() not in names:
                        existing.append((key.lower().encode(),value.encode()))
                message={**message,'headers':existing}
            await send(message)
        await self.app(scope,receive,secure)
