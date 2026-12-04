"""Only project-cached PNGs may be embedded by the local renderer."""
import base64
import hashlib
import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from .brand_matching import normalize_brand_name

ROOT=Path(__file__).parent/'static'/'brand-logos'
# Explicit composition profiles. System-font fallbacks keep emails self-contained.
PROFILES={
 'arca':('arca','#0072bb','Arial','administrative'),
 'banco galicia':('banco galicia','#fa6400','Arial','administrative'),
 'bbva argentina':('bbva argentina','#004481','Arial','administrative'),
 'microsoft 365':('microsoft 365','#0078d4','Segoe UI','document'),
 'mercado pago':('mercado pago','#009ee3','Arial','notification'),
 'edemsa':('edemsa','#007fff','Arial','service'),
 'personal':('personal','#00b8ed','Arial','service'),
 'movistar argentina':('movistar argentina','#019df4','Arial','service'),
}
ALIASES={'afip':'arca','galicia':'banco galicia','bbva':'bbva argentina','movistar':'movistar argentina','office 365':'microsoft 365','microsoft':'microsoft 365'}
FUNCTIONS={
 'arca':'Consulta de una comunicación tributaria administrativa. No es un aviso interno de recursos humanos ni de reintegro de viáticos.',
 'banco galicia':'Consulta de una comunicación bancaria para la gestión operativa de la organización, sin pagos, cambios de datos ni autenticación.',
 'bbva argentina':'Consulta de una comunicación bancaria dirigida a la organización, sin pedir actualizar información de cuentas.',
 'microsoft 365':'Aviso de documentación de trabajo compartida o comunicación del servicio de colaboración, sin solicitar acceso o autenticación.',
 'mercado pago':'Consulta de una comunicación del servicio de cobros del comercio, sin solicitar cambiar datos bancarios ni realizar pagos.',
 'edemsa':'Consulta de una comunicación sobre el servicio eléctrico del establecimiento, sin facturas, importes, cortes ni pagos inventados.',
 'personal':'Consulta de una comunicación del servicio de telefonía o conectividad de la organización, sin políticas internas de viáticos ni documentos de recursos humanos.',
 'movistar argentina':'Consulta de una comunicación del servicio de telefonía o conectividad de la organización, sin atribuir a la marca decisiones internas de la empresa.'}


@lru_cache(maxsize=1)
def manifest():return json.loads((ROOT/'manifest.json').read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def catalog_profiles():
    return json.loads((ROOT.parent.parent/'brand_visual_profiles.json').read_text(encoding='utf-8'))['profiles']


def header_foreground(background):
    values=[int(background[i:i+2],16)/255 for i in (1,3,5)]
    luminance=sum((v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4)*w for v,w in zip(values,(.2126,.7152,.0722)))
    return '#ffffff' if luminance<.18 else '#27313b'


def visual_identity(name):
    key=normalize_brand_name(name or '');key=ALIASES.get(key,key)
    cache_key=PROFILES[key][0] if key in PROFILES else key
    entries=manifest()
    if cache_key not in entries and key not in PROFILES:
        matches=[k for k,v in entries.items() if normalize_brand_name(v['name'])==key]
        if len(matches)==1:cache_key=matches[0]
    item=entries.get(cache_key)
    if item is None and key=='microsoft 365':
        cache_key,item=next(((k,v) for k,v in entries.items() if k in {'microsoft','microsoft 365 office','microsoft office 365'}),(cache_key,None))
    if item is None:
        if key in PROFILES:raise ValueError('Falta el logo cacheado de '+name)
        return None
    profile=catalog_profiles().get(cache_key)
    if profile is None or profile['logo_sha256']!=item['sha256']:raise ValueError('Falta el perfil visual verificado de '+name)
    path=ROOT/item['file']
    if path.parent.resolve()!=ROOT.resolve():raise ValueError('Ruta de logo inválida.')
    data=path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if digest!=item['sha256'] or not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('El logo cacheado no coincide con su huella.')
    return {'cache_name':item['name'],'logo_file':item['file'],'logo_sha256':digest,
        **profile,'brand':name,'source_url':item['source_url'],
        'typography':'system_font_fallback','profile_version':2,'logo_background':item.get('background','#ffffff'),
        'header_foreground':header_foreground(item.get('background','#ffffff')),
        'functional_scope':FUNCTIONS.get(key,profile['functional_scope']),
        'logo_data_url':'data:image/png;base64,'+base64.b64encode(data).decode()}


def safe_cached_logo(value):
    if not value.startswith('data:image/png;base64,'):return False
    try:data=base64.b64decode(value.split(',',1)[1],validate=True)
    except ValueError:return False
    if len(data)>512*1024:return False
    return hashlib.sha256(data).hexdigest() in {v['sha256'] for v in manifest().values()}


def apply_identity(html,profile):
    if not profile:return html
    accent=profile['accent'];font=profile['font'];layout=profile['layout']
    html=re.sub(r'font-family:[^;"\']+',f'font-family:{font},Arial,sans-serif',html,flags=re.I)
    logo=(f'<img src="{profile["logo_data_url"]}" alt="{escape(profile["brand"])}" width="{profile["logo_width"]}" '
        f'style="max-width:100px;height:auto">')
    name=escape(profile['brand']);surface=profile['surface'];button=profile['button_background']
    background=profile.get('logo_background','#ffffff');foreground=profile['header_foreground']
    identity=f'<p style="margin:10px 0 0;color:{foreground};font-size:22px;font-weight:bold">{name}</p>'
    treatments={
        'formal':f'padding:26px 28px;background:{background};border-top:6px solid {accent};border-bottom:1px solid #d9e2ef',
        'institutional':f'padding:22px 28px;background:{background};border-bottom:4px solid {accent}',
        'commerce':f'padding:25px 28px;background:{background};border-top:10px solid {accent}',
        'card':f'padding:26px 28px;background:{background};border-bottom:7px solid {surface}',
        'digital':f'padding:22px 28px;background:{background};border-left:6px solid {accent}',
        'service':f'padding:22px 28px;background:{background};border-bottom:6px solid {accent}',
    }
    if layout in {'commerce','digital','service'}:
        content=f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td>{logo}</td><td align="right" style="padding:0 0 0 12px;color:{foreground};font-size:21px;font-weight:bold">{name}</td></tr></table>'
    else:content=logo+identity
    heading=f'<tr><td style="{treatments[layout]}">{content}</td></tr>'
    # Replace the renderer's sender row; avoid a duplicate generic header.
    container=re.search(r'<table[^>]*style="[^"]*max-width:640px[^"]*"[^>]*>',html,re.I)
    if not container:raise ValueError('La composición no usa una plantilla de correo reconocida.')
    html=html[:container.end()]+re.sub(r'^\s*<tr>.*?</tr>',lambda m:heading,html[container.end():],count=1,flags=re.S)
    html=html.replace('background:#f3f5f7',f'background:{surface}').replace('background:#eef1f4',f'background:{surface}')
    radius='20px' if layout=='card' else '0' if layout in {'formal','institutional'} else '4px'
    action=(f'color:{profile["link_color"]};font-weight:bold;text-decoration:underline;padding:10px 0' if layout=='institutional' else
        f'display:inline-block;background:{button};color:{profile["button_foreground"]};padding:14px 22px;text-decoration:none;border-radius:{radius};font-weight:bold')
    html=re.sub(r'<a href="\{\{TRACKING_LINK\}\}"[^>]*>',
        '<a href="{{TRACKING_LINK}}" style="'+action+'">',html)
    return html


def trace(profile):return {k:v for k,v in (profile or {}).items() if k!='logo_data_url'}


def delivery_logos(html,base_url):
    """Serve verified cached PNGs from this runtime; no data-URI email dependency.

    Only the delivery renderer calls this after validating the approved original.
    Asset URLs contain no recipient identifiers and do not register an open.
    """
    urls=set();entries=manifest()
    by_hash={v['sha256']:v for v in entries.values()}
    def replace(match):
        value=match[2]
        if not safe_cached_logo(value):raise ValueError('Logo de entrega no verificado.')
        digest=hashlib.sha256(base64.b64decode(value.split(',',1)[1],validate=True)).hexdigest()
        filename=by_hash[digest]['file']
        if not re.fullmatch(r'[a-f0-9]{20}\.png',filename):raise ValueError('Ruta de logo inválida.')
        url=base_url+'/intake/brand-logos/'+filename;urls.add(url)
        return 'src='+match[1]+url+match[1]
    return re.sub(r'\bsrc=(["\'])(data:image/png;base64,[^"\']+)\1',replace,html,flags=re.I),urls
