"""Bounded public style observations, never a copy of an email or remote instructions."""
from collections import Counter
from datetime import datetime,timezone
from html.parser import HTMLParser
from html import escape
import hashlib,http.client,ipaddress,json,os,re,socket,time
from urllib.parse import urlsplit,urljoin,urlunsplit
from .brand_matching import normalize_brand_name
from .generation_context import identity,public_names,declared_names

POLICY='hooklight.public-brand-style.v1'
MAX_BYTES=512*1024
_cache={}
# Trust seeds validate provenance; they never authorize recipients or brand use.
OFFICIAL={
 'arca':(['arca.gob.ar','afip.gob.ar'],['https://www.arca.gob.ar/DomicilioFiscalElectronico/','https://www.arca.gob.ar/']),
 'afip':(['arca.gob.ar','afip.gob.ar'],['https://www.arca.gob.ar/DomicilioFiscalElectronico/']),
 'banco macro':(['macro.com.ar'],['https://www.macro.com.ar/']),
 'bbva':(['bbva.com.ar'],['https://www.bbva.com.ar/']),
 'bbva argentina':(['bbva.com.ar'],['https://www.bbva.com.ar/']),
 'sancor seguros':(['sancorseguros.com.ar'],['https://www.sancorseguros.com.ar/']),
 'microsoft':(['microsoft.com'],['https://www.microsoft.com/es-ar/microsoft-365/']),
 'microsoft outlook':(['microsoft.com'],['https://www.microsoft.com/es-ar/microsoft-365/outlook/email-and-calendar-software-microsoft-outlook']),
 'microsoft 365':(['microsoft.com'],['https://www.microsoft.com/es-ar/microsoft-365/']),
 'banco nacion':(['bna.com.ar'],['https://www.bna.com.ar/']),
 'atm mendoza':(['atm.mendoza.gov.ar'],['https://atm.mendoza.gov.ar/']),
}
VOCABULARY=['aviso','notificación','comunicación','consulta','trámite','comprobante','gestión','servicio','documento','cobertura','domicilio fiscal','equipo']


class ReferenceError(RuntimeError):pass


def validate_url(url,roots):
    p=urlsplit(url)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.query or p.fragment or p.port not in {None,443}:
        raise ReferenceError('untrusted_url')
    host=p.hostname.encode('idna').decode('ascii').lower()
    if host.endswith('.') or any(c in url for c in '\r\n\\') or not any(host==r or host.endswith('.'+r) for r in roots):
        raise ReferenceError('untrusted_host')
    try:ipaddress.ip_address(host)
    except ValueError:pass
    else:raise ReferenceError('literal_ip')
    if any(term in p.path.lower() for term in ['login','signin','oauth','authenticate']):raise ReferenceError('authentication_page')
    return p,host


def public_addresses(host):
    addresses=sorted({r[4][0] for r in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)})
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):raise ReferenceError('non_public_address')
    return addresses


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,address):super().__init__(host,timeout=3);self.address=address
    def connect(self):
        # Pin validated DNS result; a second DNS lookup cannot rebind to LOCAL.
        raw=socket.create_connection((self.address,443),timeout=self.timeout)
        try:self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
        except Exception:raw.close();raise


def fetch_public(url,roots,kind='html',*,timeout_seconds=5):
    deadline=time.monotonic()+timeout_seconds
    for attempt in range(3):
        if time.monotonic()>deadline:raise ReferenceError('deadline')
        p,host=validate_url(url,roots);address=public_addresses(host)[0]
        conn=PinnedHTTPS(host,address)
        conn.timeout=min(6,timeout_seconds)
        try:
            conn.request('GET',p.path or '/',headers={'User-Agent':'Hooklight-public-style-reference/1.0','Accept':'text/html,text/css','Accept-Encoding':'identity'})
            response=conn.getresponse()
            if response.status in {301,302,303,307,308}:
                url=urljoin(url,response.getheader('Location',''));validate_url(url,roots);continue
            content_type=response.getheader('Content-Type','').split(';')[0].lower()
            expected=({'text/html','application/xhtml+xml'} if kind=='html' else
                {'application/rss+xml','application/atom+xml','application/xml','text/xml','text/html'} if kind=='feed' else {'text/css'})
            if response.status!=200 or content_type not in expected:raise ReferenceError('non_public_document')
            if response.getheader('Content-Encoding','identity').lower() not in {'','identity'}:raise ReferenceError('unexpected_content_encoding')
            if int(response.getheader('Content-Length','0') or '0')>MAX_BYTES:raise ReferenceError('oversize')
            chunks=[];size=0
            while size<=MAX_BYTES:
                if time.monotonic()>deadline:raise ReferenceError('deadline')
                chunk=response.read1(min(65536,MAX_BYTES+1-size))
                if not chunk:break
                chunks.append(chunk);size+=len(chunk)
            body=b''.join(chunks)
            if len(body)>MAX_BYTES:raise ReferenceError('oversize')
            charset=re.search(r'charset=([\w-]+)',response.getheader('Content-Type',''))
            text=body.decode(charset[1] if charset else 'utf-8',errors='replace')
            return {'url':url,'text':text,'sha256':hashlib.sha256(body).hexdigest(),'content_type':content_type}
        finally:conn.close()
    raise ReferenceError('redirect_limit')


class PublicPage(HTMLParser):
    def __init__(self):super().__init__();self.hidden=0;self.in_title=False;self.title=[];self.text=[];self.tags=Counter();self.css=[]
    def handle_starttag(self,tag,attrs):
        self.tags[tag]+=1;data=dict(attrs)
        if tag in {'script','style','noscript','form'}:self.hidden+=1
        if tag=='title':self.in_title=True
        if tag=='link' and 'stylesheet' in (data.get('rel') or '').lower() and data.get('href'):self.css.append(data['href'])
    def handle_endtag(self,tag):
        if tag in {'script','style','noscript','form'}:self.hidden=max(0,self.hidden-1)
        if tag=='title':self.in_title=False
    def handle_data(self,value):
        if self.in_title:self.title.append(value)
        if not self.hidden:self.text.append(value)


def extract_style(documents,brand):
    tags=Counter();vocabulary=Counter();colors=Counter();fonts=[];tone=Counter();sources=[];accepted_pages=0
    for doc in documents:
        page=PublicPage()
        if doc['content_type']!='text/css':page.feed(doc['text'])
        visible=normalize_brand_name(' '.join(page.text))
        if doc['content_type']!='text/css' and (len(visible)<80 or re.search(r'just a moment|access denied|captcha|verify.*human|sign in|iniciar sesion',' '.join(page.title),re.I)):
            continue
        if doc['content_type']!='text/css':accepted_pages+=1;tags.update(page.tags)
        for word in VOCABULARY:
            if normalize_brand_name(word) in visible:vocabulary[word]+=1
        tone['voseo']+=sum(visible.count(v) for v in ['consulta','accede','ingresa'])
        tone['formal']+=sum(visible.count(v) for v in ['consulte','acceda','ingrese'])
        for color in re.findall(r'#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b',doc['text']):
            color=color.lower()
            if len(color)==4:color='#'+''.join(c*2 for c in color[1:])
            if color not in {'#000000','#ffffff','#eeeeee','#cccccc','#333333','#666666','#999999'}:colors[color]+=1
        for font in ['Arial','Helvetica','Segoe UI','Verdana','Tahoma']:
            if font.lower() in doc['text'].lower() and font not in fonts:fonts.append(font)
        sources.append({'url':doc['url'],'title':' '.join(' '.join(page.title).split()[:10])[:100] or 'Recurso de estilo público',
            'sha256':doc['sha256'],'content_type':doc['content_type'],'trust':'official_domain_or_reviewed_catalog'})
    if not accepted_pages:raise ReferenceError('no_reliable_public_page')
    profile={'institution_name':brand,'tone': 'formal' if tone['formal']>tone['voseo'] else 'directo y claro',
        'vocabulary':[w for w,_ in vocabulary.most_common(10)],
        'visual':{'observed_palette':[c for c,_ in colors.most_common(4)],'observed_system_fonts':fonts,
            'observed_header':bool(tags['header']),'observed_sections':bool(tags['section'] or tags['h2']),
            'observed_buttons':bool(tags['button']),'observed_footer':bool(tags['footer'])},
        'official_domains':sorted({urlsplit(d['url']).hostname for d in sources}),
        'reference_scope':'rasgos de páginas públicas; no es una plantilla de email oficial verificada',
        'original_composition':['encabezado tipográfico de identidad','bloque de contexto y aviso original','CTA único de Hooklight','firma y pie breve'],
        'render_policy':'hooklight.original-email-layout.v1',
        'remote_logos_fonts_or_assets':False,'copied_message_content':False}
    return profile,sources


def get_reference(request):
    brand=identity(request)['system']
    result={'policy_version':POLICY,'brand':brand,'status':'unavailable','profile':None,'sources':[]}
    if os.getenv('HOOKLIGHT_BRAND_REFERENCES_ENABLED','false')!='true':return {**result,'status':'disabled'}
    authorized={normalize_brand_name(name) for name in request.organization.authorized_brand_names}
    if not brand or normalize_brand_name(brand) not in authorized or brand not in public_names(request) or brand not in declared_names(request):return {**result,'status':'not_applicable'}
    system=next((s for s in request.organization.declared_system_contexts if s.get('name')==brand),{})
    policy=OFFICIAL.get(normalize_brand_name(brand))
    if policy:roots,seeds=policy
    elif system.get('catalog_review_status')=='approved' and system.get('catalog_confidence')=='high':
        root=urlsplit(system.get('official_website') or '').hostname
        if not root:return {**result,'reason':'no_trusted_source'}
        roots=[root];seeds=[]
    else:return {**result,'reason':'no_trusted_source'}
    urls=[]
    for url in [*seeds,system.get('official_source'),system.get('official_website'),system.get('visual_source')]:
        if not url or url in urls:continue
        try:validate_url(url,roots)
        except (ReferenceError,ValueError):continue
        urls.append(url)
    key=hashlib.sha256(json.dumps([brand,roots,urls],sort_keys=True).encode()).hexdigest()
    cached=_cache.get(key)
    if cached and time.monotonic()<cached[0]:return json.loads(json.dumps(cached[1]))
    documents=[];attempts=[];deadline=time.monotonic()+9
    for url in urls[:2]:
        if time.monotonic()>deadline:break
        try:documents.append(fetch_public(url,roots));attempts.append({'url':url,'result':'available'})
        except Exception:attempts.append({'url':url,'result':'unavailable_or_blocked'})
    if documents and time.monotonic()<deadline:
        page=PublicPage();page.feed(documents[0]['text'])
        for css in page.css[:1]:
            p=urlsplit(urljoin(documents[0]['url'],css));url=urlunsplit(p._replace(query='',fragment=''))
            if not p.path.lower().endswith('.css'):continue
            try:documents.append(fetch_public(url,roots,'css'))
            except Exception:pass
    result={**result,'checked_at':datetime.now(timezone.utc).isoformat(),'attempts':attempts}
    if documents:
        try:profile,sources=extract_style(documents,brand);result.update(status='available',profile=profile,sources=sources)
        except ReferenceError:pass
    _cache[key]=(time.monotonic()+(900 if result['status']=='available' else 60),result)
    if len(_cache)>128:_cache.pop(next(iter(_cache)))
    return json.loads(json.dumps(result))


def apply_public_style(campaign,request):
    """Own email composition using observed traits; no remote HTML/assets reused."""
    reference=request.organization.brand_reference
    if not reference or reference.get('status')!='available':return campaign
    visual=reference['profile']['visual']
    palette=visual.get('observed_palette') or []
    # A pale page background is not an appropriate CTA color with white text.
    def readable_accent(color):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}',color):return False
        rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
        linear=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb]
        luminance=sum(c*w for c,w in zip(linear,(.2126,.7152,.0722)))
        return 1.05/(luminance+.05)>=4.5
    accent=next((c for c in palette if readable_accent(c)),'#172c45')
    font=(visual.get('observed_system_fonts') or ['Arial'])[0]
    match=re.search(r'<body\b[^>]*>(.*?)</body>',campaign.html_body,re.I|re.S)
    if not match:return campaign
    body=match[1]
    # Add inline CTA presentation without replacing any link/content.
    body=re.sub(r'<a\b([^>]*)>',lambda m:'<a'+re.sub(r'\sstyle\s*=\s*("[^"]*"|\'[^\']*\')','',m[1],flags=re.I)+
        f' style="display:inline-block;background:{accent};color:#ffffff;padding:12px 22px;border-radius:4px;text-decoration:none;font-weight:600">',body,flags=re.I)
    header=escape(reference['brand'])
    organization=escape(request.organization.company_name)
    html=f'''<!doctype html><html lang="es-AR"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:28px 12px;background:#f3f5f7;font-family:{font},sans-serif;color:#27313b">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center">
<table role="presentation" width="640" cellspacing="0" cellpadding="0" style="width:100%;max-width:640px;background:#ffffff;border:1px solid #e2e6eb">
<tr><td style="padding:22px 28px;border-top:6px solid {accent};border-bottom:1px solid #e2e6eb;font-size:25px;font-weight:700;color:{accent}">{header}</td></tr>
<tr><td style="padding:16px 28px 0;font-size:12px;color:#66717d">{organization}</td></tr>
<tr><td style="padding:18px 28px 28px;font-size:15px;line-height:1.6">{body}</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid #e2e6eb;font-size:12px;color:#66717d">{escape(campaign.sender_name)}</td></tr>
</table></td></tr></table></body></html>'''
    return campaign.model_copy(update={'html_body':html})
