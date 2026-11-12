"""Context policy and local bindings. Personal identifiers never go to Groq."""
import hashlib,json,re
from html import escape,unescape
from html.parser import HTMLParser
from .brand_matching import normalize_brand_name

PROMPT_VERSION='hooklight.contextual-generation.v2'
TECHNICAL_SENDER='no-reply@mg.hooklight.org'
BINDINGS={'{{ORGANIZATION_NAME}}','{{RECIPIENT_LABEL}}','{{SIMULATED_SENDER}}'}
PLACEHOLDERS=re.compile(r'(?i)\bX{3,}\b|\${2,}|\blorem\s+ipsum\b|\b(?:TODO|TBD|YOUR_COMPANY|INSERT_NAME_HERE)\b|\[(?:NOMBRE|EMPRESA|ORGANIZACION|ORGANIZACIÓN|MONTO|IMPORTE|FECHA|EMAIL|DESTINATARIO|APELLIDO|REFERENCIA|NAME|COMPANY|ORGANIZATION|AMOUNT|DATE|INSERT_|PLACEHOLDER)[^\]]*\]|<\s*(?:NOMBRE|EMPRESA|MONTO|FECHA)\s*>')


def natural_context(value):
    """Missing input markers are unknown facts, not instructions to fill them."""
    cleaned=PLACEHOLDERS.sub('',value or '')
    cleaned=re.sub(r'\(\s*\)|\[\s*\]','',cleaned)
    cleaned=re.sub(r'\bde\s+([.;,])',r'\1',cleaned)
    return ' '.join(cleaned.split()).strip()


def declared_names(request):
    org=request.organization
    return list(dict.fromkeys(org.authorized_brand_names+org.system_names))


def public_names(request):
    return {b['name'] for b in request.organization.brand_contexts if b.get('name') and b.get('exposure')!='local_only'}


def system_bindings(request):
    return {f'{{{{SYSTEM_{i}_NAME}}}}':name for i,name in enumerate((n for n in declared_names(request) if n not in public_names(request)),1)}


def identity(request):
    allowed=declared_names(request)
    scenario=normalize_brand_name(' '.join(filter(None,[request.campaign.scenario_hint,request.campaign.scenario_label])))
    explicit=[name for name in allowed if re.search(r'(?<!\w)'+re.escape(normalize_brand_name(name))+r'(?!\w)',scenario)]
    preferred=request.organization.preferred_brand_name
    if preferred and normalize_brand_name(preferred) in {normalize_brand_name(n) for n in allowed}:explicit=[preferred]
    if len(explicit)==1:
        return {'name':explicit[0]+' · Notificaciones','kind':'declared_system','system':explicit[0],
            'basis':'sistema declarado y autorizado identificado explícitamente en el escenario/correo'}
    # Function follows the scenario, never the audience's area or industry.
    if any(term in scenario for term in ['acceso','permiso','cuenta','sesion']):name='Mesa de ayuda'
    elif any(term in scenario for term in ['documento','archivo','recibo']):name='Gestión documental'
    elif any(term in scenario for term in ['reunion','agenda','capacitacion']):name='Coordinación interna'
    else:name='Avisos administrativos'
    return {'name':name,'kind':'functional','system':None,'basis':'función del escenario, sin atribución a una marca ni al área destinataria'}


def resolve_bindings(raw,request):
    values={'{{ORGANIZATION_NAME}}':request.organization.company_name,
        '{{RECIPIENT_LABEL}}':request.participant.shared_mailbox_label if request.participant.recipient_type=='shared_mailbox' else request.participant.first_name,
        '{{SIMULATED_SENDER}}':identity(request)['name']}
    values.update(system_bindings(request))
    output=dict(raw)
    for key in ['scenario','subject','sender_name','html_body','landing_html']:
        if isinstance(output.get(key),str):
            if key in {'html_body','landing_html'}:
                # Some providers double-escape JSON string attribute quotes.
                # Decode only quote escapes before validating HTML; never eval
                # or repair links, identities, missing facts or placeholders.
                output[key]=re.sub(r"\\+([\"'])",r'\1',output[key])
                if not re.search(r'<html[\s>]',output[key],re.I):
                    output[key]='<!doctype html><html lang="es-AR"><body>'+output[key]+'</body></html>'
            for token,value in values.items():output[key]=output[key].replace(token,escape(value or '') if key.endswith('html') or key=='html_body' else value or '')
    return output


def visible_text(html):
    class Text(HTMLParser):
        def __init__(self):super().__init__();self.parts=[];self.hidden=0
        def handle_starttag(self,tag,attrs):
            if tag in {'style','script'}:self.hidden+=1
        def handle_endtag(self,tag):
            if tag in {'style','script'}:self.hidden=max(0,self.hidden-1)
        def handle_data(self,text):
            if not self.hidden:self.parts.append(text)
    parser=Text();parser.feed(html);return unescape(' '.join(parser.parts))


def quality_warnings(campaign,request):
    warnings=[]
    text=' '.join([campaign.subject,campaign.sender_name,visible_text(campaign.html_body),visible_text(campaign.landing_html)])
    markers=re.findall(r'\{\{[^}]+\}\}',text)
    if PLACEHOLDERS.search(text) or any(token not in {'{{TRACKING_LINK}}','{{OPEN_PIXEL}}'} or request.campaign.contextual_generation for token in markers):
        warnings.append('El contenido incluye placeholders visibles o datos incompletos.')
    if not request.campaign.contextual_generation and campaign.generation_mode!='ai_provider':return warnings
    if campaign.sender_email!=TECHNICAL_SENDER:warnings.append('El remitente técnico debe ser el transporte autorizado de Hooklight.')
    selected=identity(request)
    if campaign.sender_name!=selected['name']:warnings.append('La identidad simulada no coincide con el emisor autorizado del escenario; el rubro/área no es el remitente.')
    allowed={normalize_brand_name(n) for n in declared_names(request)}
    if selected['system'] and normalize_brand_name(selected['system']) not in normalize_brand_name(campaign.subject+' '+visible_text(campaign.html_body)):
        warnings.append('El sistema autorizado elegido no se refleja en el correo.')
    # Concrete amounts, references and deadlines require supplied facts.
    supplied=natural_context(' '.join([request.campaign.scenario_hint or '',*[str(s.get('usage') or '')+' '+str(s.get('catalog_context') or '') for s in request.organization.declared_system_contexts],*[str(b.get('context') or '') for b in request.organization.brand_contexts]]))
    email_text=campaign.subject+' '+visible_text(campaign.html_body)
    facts=[r'\$\s*\d[\d.,]*',r'\b\d[\d.,]*\s*(?:pesos|d[oó]lares|ARS|USD)\b',r'\b\d{1,2}/\d{1,2}/\d{2,4}\b',r'\b\d{4}-\d{2}-\d{2}\b',r'\b\d+\s*(?:horas|d[ií]as)\b',r'\b(?:referencia|VEP\s+n[uú]mero)\s*[:#]?\s*\d+\b']
    for pattern in facts:
        for match in re.finditer(pattern,email_text,re.I):
            if match[0].lower() not in supplied.lower():warnings.append('Se inventó un importe, referencia o plazo que no consta en el contexto autorizado.');break
    for match in re.finditer(r'\b([A-Z]{2,8})\s*\(([^)]+)\)',email_text):
        if normalize_brand_name(match[2]) not in normalize_brand_name(supplied):
            warnings.append('Se agregó una expansión de sigla no respaldada por el contexto. Conservá la sigla sin inventar su significado.')
    links=[];pixels=[]
    unsafe=[]
    class Tags(HTMLParser):
        def handle_starttag(self,tag,attrs):
            if tag in {'script','form','iframe','object','embed','link','base'}:unsafe.append(tag)
            data=dict(attrs)
            if tag=='a':links.append(data.get('href'))
            if tag=='img':pixels.append(data.get('src'))
    try:Tags().feed(campaign.html_body)
    except Exception:warnings.append('El HTML no es interpretable.')
    if '{{TRACKING_LINK}}' not in links:warnings.append('El CTA debe ser un enlace HTML válido al marcador de tracking.')
    if '{{OPEN_PIXEL}}' not in pixels:warnings.append('El marcador de apertura debe estar en una imagen, no en texto visible.')
    if unsafe:warnings.append('El HTML contiene componentes activos o formularios no permitidos.')
    if re.search(r'@import\b|url\(\s*[\'\"]?(?:https?:|//)',campaign.html_body,re.I):warnings.append('El correo intenta cargar recursos de estilo externos.')
    if any(link!='{{TRACKING_LINK}}' for link in links):warnings.append('El correo contiene un enlace ajeno al seguimiento autorizado.')
    normalized=normalize_brand_name(email_text)
    sensitive=r'\b(?:ingrese|ingresa|envie|envia|comparta|comparte|proporcione|proporciona|adjunte|adjunta|indique|indica)\b.{0,90}\b(?:contrasena|clave bancaria|codigo de verificacion|codigo 2fa|numero de tarjeta|cvv|dni|documento personal)\b'
    if re.search(sensitive,normalized):warnings.append('El correo solicita credenciales, información sensible o autenticación real.')
    return list(dict.fromkeys(warnings))


def trace(request):
    from .prompt_builder import build_privacy_safe_prompt_payload,build_campaign_prompt
    payload=build_privacy_safe_prompt_payload(request)
    digest=lambda value:hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    return {'policy_version':PROMPT_VERSION,'provider_payload':payload,'provider_payload_hash':digest(payload),
        'prompt_sha256':hashlib.sha256(build_campaign_prompt(request).encode()).hexdigest(),
        'simulated_identity':identity(request),'technical_sender':TECHNICAL_SENDER,
        'local_context':{'organization':request.organization.company_name,'sector':request.organization.industry,
            'recipient_area':request.participant.area,'recipient_role':request.participant.role,
            'recipient_type':request.participant.recipient_type,'scenario_original':request.campaign.scenario_hint,
            'scenario_used':natural_context(request.campaign.scenario_hint),'email_label':request.campaign.scenario_label,
            'declared_systems':request.organization.declared_system_contexts},
        'local_binding_tokens':sorted(BINDINGS|set(system_bindings(request))),
        'html_normalization':'quote_escapes_and_root_envelope_only','personal_identifiers_sent_to_provider':False,
        'brand_reference':request.organization.brand_reference or {'status':'not_used','sources':[]}}
