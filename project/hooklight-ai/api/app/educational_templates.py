"""Repository-owned email HTML; provider supplies typed text and block order only."""
import hashlib
import re
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal
from pydantic import Field,field_validator,model_validator
from .domain_contracts import Contract
from .generation_context import PLACEHOLDERS

TEMPLATES=('notification','administrative','document','service')
VERSION=1
ROOT=Path(__file__).parent/'email_templates'


def text_policy(value):
    if PLACEHOLDERS.search(value) or re.search(r'https?://|www\.|javascript:|data:|\b[^\s@]+@[^\s@]+\.[^\s@]+\b|\x00|[\r\n]',value,re.I):
        raise ValueError('Texto con relleno, enlaces o controles no permitidos.')
    markers=re.findall(r'\{\{[^}]+\}\}',value)
    if any(m not in {'{{ORGANIZATION_NAME}}','{{RECIPIENT_LABEL}}','{{SIMULATED_SENDER}}'} and not re.fullmatch(r'\{\{SYSTEM_\d+_NAME\}\}',m) for m in markers):
        raise ValueError('Marcador de contenido no permitido.')
    return value


class EmailBlock(Contract):
    kind: Literal['paragraph','notice','list','heading']
    text: str = Field(default='',max_length=1200)
    items: tuple[str,...] = Field(default=(),max_length=5)
    _safe=field_validator('text')(text_policy)

    @model_validator(mode='after')
    def meaningful(self):
        for value in self.items:text_policy(value)
        if self.kind=='list':
            if not self.items or any(not i.strip() for i in self.items):raise ValueError('Lista vacía.')
        elif not self.text.strip() or self.items:raise ValueError('Bloque sin texto o contenido incoherente.')
        return self


class EducationalEmail(Contract):
    template_id: Literal['notification','administrative','document','service']
    subject: str = Field(min_length=1,max_length=240)
    preheader: str = Field(default='',max_length=240)
    greeting: str = Field(min_length=1,max_length=200)
    blocks: tuple[EmailBlock,...] = Field(min_length=1,max_length=8)
    cta_label: str = Field(min_length=1,max_length=120)
    footer: str = Field(min_length=1,max_length=300)
    risk_signals: tuple[str,...] = Field(min_length=1,max_length=8)
    _safe=field_validator('subject','preheader','greeting','cta_label','footer')(text_policy)

    @field_validator('risk_signals')
    @classmethod
    def signals(cls,values):
        for value in values:text_policy(value)
        if any(not v.strip() for v in values):raise ValueError('Señal vacía.')
        if any('{{' in v for v in values):raise ValueError('Las señales públicas no contienen identificadores de personas u organizaciones.')
        return values


def template_hash(template_id):
    if template_id not in TEMPLATES:raise ValueError('Plantilla desconocida.')
    return hashlib.sha256((ROOT/(template_id+'.html')).read_bytes()).hexdigest()


def render_email(content,sender):
    content=EducationalEmail.model_validate(content)
    html=(ROOT/(content.template_id+'.html')).read_text(encoding='utf-8')
    blocks=[]
    for block in content.blocks:
        if block.kind=='list':blocks.append('<ul>'+''.join('<li>'+escape(i)+'</li>' for i in block.items)+'</ul>')
        elif block.kind=='notice':blocks.append('<p style="padding:14px;border:1px solid #d9e2ef;background:#eef1f4">'+escape(block.text)+'</p>')
        elif block.kind=='heading':blocks.append('<h2 style="font-size:18px;margin:18px 0 10px">'+escape(block.text)+'</h2>')
        else:blocks.append('<p>'+escape(block.text)+'</p>')
    replacements={'subject':escape(content.subject),'sender':escape(sender),'preheader':escape(content.preheader),
        'greeting':escape(content.greeting),'blocks':''.join(blocks),'cta':escape(content.cta_label),'footer':escape(content.footer)}
    # One pass: generated text cannot create another template substitution.
    html=re.sub(r'\{\{(subject|sender|preheader|greeting|blocks|cta|footer)\}\}',lambda m:replacements[m[1]],html)
    validate_safe_email(html,allow_bindings=True)
    return html


def validate_safe_email(html,*,allow_bindings=False,tracking_link='{{TRACKING_LINK}}',open_pixel='{{OPEN_PIXEL}}',cached_logo_urls=()):
    tags={'html','head','meta','title','body','table','tbody','thead','tr','td','th','p','div','span','h1','h2','h3','ul','ol','li','a','img','br','hr','strong','b','em'}
    attributes={'lang','charset','style','role','width','height','cellpadding','cellspacing','align','alt','href','src','title'}
    properties={'margin','margin-top','margin-bottom','padding','border','border-top','border-bottom','border-left','border-radius','background',
        'background-color','font-family','font-size','font-weight','line-height','color','text-decoration','display','width','height','max-width','opacity','text-align'}
    links=[];images=[]
    class SafeHTML(HTMLParser):
        def handle_comment(self, data):
            raise ValueError('Comentarios HTML no permitidos.')

        def handle_decl(self, decl):
            if decl.strip().lower() != 'doctype html':
                raise ValueError('Declaración HTML no permitida.')

        def unknown_decl(self, data):
            raise ValueError('Declaración HTML no permitida.')

        def handle_pi(self, data):
            raise ValueError('Instrucción HTML no permitida.')

        def handle_starttag(self,tag,attrs):
            if tag not in tags:raise ValueError('Componente HTML no permitido: '+tag)
            names=[key for key,value in attrs]
            if len(names)!=len(set(names)):raise ValueError('Atributos duplicados.')
            for key,value in attrs:
                if key not in attributes or value is None:raise ValueError('Atributo no permitido: '+key)
                if key=='href':
                    if tag!='a' or value!=tracking_link:raise ValueError('Link ajeno a Hooklight.')
                    links.append(value)
                if key=='src':
                    from .brand_visual_identity import safe_cached_logo
                    if tag!='img' or (value!=open_pixel and value not in cached_logo_urls and not safe_cached_logo(value)):
                        raise ValueError('Sólo se permiten el píxel y logos cacheados verificados.')
                    if value==open_pixel:images.append(value)
                if key=='style':
                    if re.search(r'url\s*\(|@|expression|\\|[<>]',value,re.I):raise ValueError('CSS activo/remoto no permitido.')
                    for declaration in value.split(';'):
                        if declaration.strip() and declaration.split(':',1)[0].strip().lower() not in properties:raise ValueError('Propiedad CSS no permitida.')
                if key=='charset' and (tag!='meta' or value.lower()!='utf-8'):raise ValueError('Meta no permitida.')
            if tag=='meta' and set(names)!={'charset'}:raise ValueError('Meta no permitida.')
        def handle_startendtag(self,tag,attrs):self.handle_starttag(tag,attrs)
    SafeHTML().feed(html)
    if links!=[tracking_link] or images!=[open_pixel]:raise ValueError('Se requiere un CTA y un píxel controlados.')
    if not allow_bindings:
        if any(m not in {tracking_link,open_pixel} for m in re.findall(r'\{\{[^}]+\}\}',html)):
            raise ValueError('Identidad sin resolver.')
    return True
