"""Defensive evidence from submitted metadata only; no DNS or network requests."""
import re
import json
import unicodedata
from email.utils import parseaddr
from urllib.parse import parse_qs, urlsplit

from .models import RiskReason
from .risk_signals import host, mailbox_domain, official


def fingerprint_metadata(payload):
    if not payload.reply_to and not payload.link_details:
        return ()  # preserve legacy fingerprints when no new metadata is given
    return ('guard-metadata-v2:' + json.dumps({
        'reply_to': payload.reply_to,
        'link_details': [link.model_dump() for link in payload.link_details],
    }, ensure_ascii=False, sort_keys=True, separators=(',', ':')),)


def web_url(value):
    try:
        parsed = urlsplit(value)
        return parsed if parsed.scheme.lower() in {'http', 'https'} and parsed.hostname else None
    except (ValueError, TypeError):
        return None


def unwrap_url(value):
    """Decode at most five allowlisted redirectors; never follow remote redirects."""
    current = value
    chain = []
    seen = set()
    for _ in range(5):
        parsed = web_url(current)
        if not parsed or current in seen:
            break
        seen.add(current)
        hostname = host(current)
        query = parse_qs(parsed.query)
        target = ''
        if hostname in {'www.google.com', 'google.com', 'mail.google.com'} and parsed.path == '/url':
            target = (query.get('q') or query.get('url') or [''])[0]
        elif hostname.endswith('.safelinks.protection.outlook.com') or hostname == 'safelinks.protection.outlook.com':
            target = (query.get('url') or [''])[0]
        elif hostname == 'urldefense.proofpoint.com' and parsed.path == '/v2/url':
            encoded = (query.get('u') or [''])[0].replace('_', '/')
            target = re.sub(r'-([A-Fa-f0-9]{2})', lambda m: chr(int(m[1], 16)), encoded)
        if not web_url(target):
            break
        chain.append(hostname)
        current = target
    return current, chain


def visible_host(text):
    """Only an explicitly displayed web address/domain asserts a destination."""
    value = (text or '').strip().strip('<>')
    if re.fullmatch(r'https?://[^\s]+', value, re.I):
        return host(unwrap_url(value)[0])
    if re.fullmatch(r'(?:www\.)?[\w\u0080-\uffff-]+(?:\.[\w\u0080-\uffff-]+)+(?:/[^\s]*)?', value):
        return host(value)
    return ''


def domain_matches(observed, expected):
    return observed == expected or observed.endswith('.' + expected)


def aligned(sender, target, brands):
    # Conservative without a public suffix list: no guessed eTLD+1, shared suffix
    # or parent-domain inference. A catalog can explicitly supply a common root.
    if not sender or not target:
        return False
    if domain_matches(target, sender):
        return True
    for brand in brands:
        roots = [host(brand.get('official_website') or ''), mailbox_domain(brand.get('official_email') or '')]
        if any(root and official(sender, [root]) and official(target, [root]) for root in roots):
            return True
    return False


def decoded_domain(value):
    try:
        return value.encode('ascii').decode('idna')
    except UnicodeError:
        return value


def mixed_script_label(value):
    for label in decoded_domain(value).split('.'):
        scripts = set()
        for char in label:
            name = unicodedata.name(char, '')
            for script in ('LATIN', 'CYRILLIC', 'GREEK'):
                if script in name:
                    scripts.add(script)
        if 'LATIN' in scripts and scripts & {'CYRILLIC', 'GREEK'}:
            return True
    return False


def metadata_reasons(payload, urls, brands):
    result = []

    def add(code, description, weight, **evidence):
        result.append(RiskReason(code=code, description=description, weight=weight, evidence=evidence))

    sender = mailbox_domain(payload.sender)
    from .mail_infrastructure import temporary_host, tracking_host
    official_roots = sorted({host(brand.get('official_website') or '').removeprefix('www.')
        for brand in brands if official(sender,[host(brand.get('official_website') or '').removeprefix('www.')])} - {''})
    targets = sorted({host(unwrap_url(url)[0]) for url in urls} - {''})
    reply = mailbox_domain(payload.reply_to)
    if reply and sender and not aligned(sender, reply, brands):
        add('reply_to_mismatch', 'Reply-To usa un dominio diferente del remitente; por sí solo no prueba fraude.', 15,
            observed_domain=reply, sender_domain=sender)
    elif reply and sender:
        add('reply_to_alignment', 'Reply-To pertenece al mismo dominio o a un dominio oficial relacionado.', 0,
            polarity='favorable', observed_domain=reply)

    for link in payload.link_details:
        if not web_url(link.href):
            continue
        target, chain = unwrap_url(link.href)
        shown = visible_host(link.text)
        actual = host(target)
        expected_tracking = (tracking_host(actual,official_roots) and any(official(shown,[root]) for root in official_roots))
        if shown and actual and not domain_matches(actual, shown) and not expected_tracking:
            add('link_text_mismatch', f'El enlace muestra {shown}, pero su destino real es {actual}.', 55,
                displayed_domain=shown, observed_domain=actual, redirector_domains=chain)

    roots = {sender, visible_host(parseaddr(payload.sender)[0])}
    roots.update(visible_host(link.text) for link in payload.link_details)
    for brand in brands:
        roots.update([host(brand.get('official_website') or ''), mailbox_domain(brand.get('official_email') or '')])
    roots.discard('')
    observed = sorted(set(targets + [sender, reply]) - {''})
    temporary = sorted({target for target in targets if temporary_host(target)})
    if temporary:
        add('temporary_hosting', 'Un enlace apunta a un servicio de túnel o alojamiento temporal, que oculta la infraestructura final del sitio.',55,
            domains=temporary,limitation='La infraestructura temporal también tiene usos legítimos; no prueba fraude por sí sola.')
    if payload.sender_verification == 'gmail_verified':
        add('gmail_verified_sender', 'Gmail mostró una marca de remitente verificado en la cabecera del mensaje seleccionado.',0,
            polarity='favorable', source='gmail_header_dom',
            limitation='Observación del cliente, no validación criptográfica de Hooklight; no descarta una cuenta comprometida.')
    for domain in observed:
        if mixed_script_label(domain):
            add('mixed_script_domain', f'El dominio {domain} mezcla alfabetos que pueden ocultar una suplantación.', 55,
                observed_domain=domain, unicode_domain=decoded_domain(domain))
        elif 'xn--' in domain:
            add('internationalized_domain', f'Dominio internacionalizado: {domain} ({decoded_domain(domain)}). No implica fraude por sí solo.', 0,
                observed_domain=domain, polarity='informational')
        embedded = next((root for root in sorted(roots) if root != domain and
                         (domain.startswith(root + '.') or '.' + root + '.' in domain) and not domain_matches(domain, root)), None)
        if embedded:
            add('deceptive_subdomain', f'El dominio {domain} incluye {embedded} como subdominio, fuera del sitio esperado.', 55,
                observed_domain=domain, expected_domain=embedded)

    wrappers = set()
    for url in urls:
        _, chain = unwrap_url(url)
        wrappers.update(chain)
        parsed = web_url(url)
        if parsed and (parsed.username or parsed.password):
            add('url_userinfo', 'Un enlace incluye una identidad antes de @ que no es el dominio de destino.', 50,
                observed_domain=host(url))
    if wrappers:
        add('redirector_unwrapped', 'Redireccionadores reconocidos: se evaluó el destino decodificado, sin visitar el enlace.', 0,
            redirector_domains=sorted(wrappers), polarity='informational')

    if sender and targets and all(aligned(sender, target, brands) for target in targets):
        add('sender_link_alignment', 'Los destinos de los enlaces coinciden con el dominio del remitente o sus dominios oficiales.', 0,
            polarity='favorable', domains=targets, sender_domain=sender,
            limitation='La alineación no autentica al remitente ni descarta una cuenta comprometida.')

    deceptive, executable, unicode_names = set(), set(), set()
    safe_extensions = r'(?:pdf|docx?|xlsx?|jpe?g|png|txt|rtf)'
    active_extensions = r'(?:exe|scr|com|cpl|msi|js|jse|vbs|vbe|bat|cmd|ps1|hta|lnk|iso|img|docm|xlsm)'
    for raw in payload.attachments:
        name = unicodedata.normalize('NFKC', raw).strip().lower()
        if re.search(r'[\u202a-\u202e\u2066-\u2069]', name):
            unicode_names.add('bidi')
        clean = re.sub(r'[\u202a-\u202e\u2066-\u2069]', '', name).rstrip(' .')
        if re.search(r'\.' + active_extensions + r'$', clean):
            executable.add('.' + clean.rsplit('.', 1)[-1])
        if re.search(r'\.' + safe_extensions + r'\s*\.\s*(?:[^.]+\.)?' + active_extensions + r'$', clean):
            deceptive.add('.' + clean.rsplit('.', 1)[-1])
    if executable:
        add('active_attachment', 'Adjunto ejecutable, acceso directo o documento con contenido activo: ' + ', '.join(sorted(executable)) + '.', 55,
            extensions=sorted(executable))
    if deceptive:
        add('double_extension_attachment', 'Un adjunto aparenta un documento o imagen, pero termina con una extensión activa.', 55,
            extensions=sorted(deceptive))
    if unicode_names:
        add('bidi_attachment', 'Un adjunto contiene controles de dirección de texto que pueden ocultar su extensión real.', 55)
    return result
