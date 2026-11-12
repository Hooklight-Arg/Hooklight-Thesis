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


def visual_identity(name):
    key=normalize_brand_name(name or '');key=ALIASES.get(key,key)
    if key not in PROFILES:return None
    cache_key,accent,font,layout=PROFILES[key]
    entries=manifest()
    item=entries.get(cache_key)
    if item is None and key=='microsoft 365':
        item=next((v for k,v in entries.items() if k in {'microsoft','microsoft 365 office','microsoft office 365'}),None)
    if item is None:raise ValueError('Falta el logo cacheado de '+name)
    path=ROOT/item['file']
    if path.parent.resolve()!=ROOT.resolve():raise ValueError('Ruta de logo inválida.')
    data=path.read_bytes();digest=hashlib.sha256(data).hexdigest()
    if digest!=item['sha256'] or not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('El logo cacheado no coincide con su huella.')
    return {'brand':name,'cache_name':item['name'],'logo_file':item['file'],'logo_sha256':digest,
        'source_url':item['source_url'],'accent':accent,'font':font,'layout':layout,
        'typography':'system_font_fallback','profile_version':1,'logo_background':item.get('background','#ffffff'),'functional_scope':FUNCTIONS[key],
        'logo_data_url':'data:image/png;base64,'+base64.b64encode(data).decode()}


def safe_cached_logo(value):
    if not value.startswith('data:image/png;base64,'):return False
    try:data=base64.b64decode(value.split(',',1)[1],validate=True)
    except ValueError:return False
    if len(data)>512*1024:return False
    return hashlib.sha256(data).hexdigest() in {v['sha256'] for v in manifest().values()}


def apply_identity(html,profile):
    if not profile:return html
    accent=profile['accent'];font=profile['font']
    html=re.sub(r'font-family:[^;"\']+',f'font-family:{font},Arial,sans-serif',html,flags=re.I)
    heading=(f'<tr><td style="padding:22px 28px;background:{profile.get("logo_background","#ffffff")};border-top:5px solid {accent};border-bottom:1px solid #e4e8ec">'
        f'<img src="{profile["logo_data_url"]}" alt="{escape(profile["brand"])}" width="120" style="max-width:120px;height:auto">'
        f'<p style="margin:8px 0 0;color:{accent};font-size:18px;font-weight:bold">{escape(profile["brand"])}</p></td></tr>')
    html=re.sub(r'(<table[^>]*style="[^"]*max-width:640px[^"]*"[^>]*>)',lambda m:m[0]+heading,html,count=1,flags=re.I)
    html=re.sub(r'<a href="\{\{TRACKING_LINK\}\}"[^>]*>',
        '<a href="{{TRACKING_LINK}}" style="display:inline-block;background:'+accent+';color:#ffffff;padding:12px 20px;text-decoration:none;border-radius:4px;font-weight:bold">',html)
    return html


def trace(profile):return {k:v for k,v in (profile or {}).items() if k!='logo_data_url'}
