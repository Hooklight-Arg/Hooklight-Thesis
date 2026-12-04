"""Local, deterministic brand checks. No DNS, URL fetching or remote lookup."""
import os
import re
import unicodedata
from difflib import SequenceMatcher
from .admin_audit import SYSTEM_ROLE_OPTION
from email.utils import parseaddr
from urllib.parse import urlsplit


def host(value):
    try:
        parsed = urlsplit(value if '://' in value else 'https://' + value)
        return (parsed.hostname or '').rstrip('.').lower().encode('idna').decode('ascii')
    except (ValueError, UnicodeError):
        return ''


def mailbox_domain(value):
    address = parseaddr(value)[1]
    return host(address.rsplit('@', 1)[1]) if '@' in address else ''


def official(observed, domains):
    return bool(observed) and any(observed == d or observed.endswith('.' + d) for d in domains)


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value or '').casefold()
                   if not unicodedata.combining(c))


def brand_domains(brand):
    domains = {host(brand.get('official_website') or '').removeprefix('www.'),
               mailbox_domain(brand.get('official_email') or '')} - {''}
    # Only explicit catalog relationships extend a brand's identity. Never infer
    # a parent domain, regional equivalence or family from the brand's name.
    domains.update(host(d) for d in (brand.get('family_domains') or []))
    domains.discard('')
    return sorted(domains)


def catalog():
    if not os.getenv('HOOKLIGHT_DATABASE_URL'):
        return [], 'unavailable'
    try:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], connect_timeout=2, row_factory=dict_row, options=SYSTEM_ROLE_OPTION) as c:
            c.read_only = True
            c.execute("SET LOCAL statement_timeout = '1500ms'")
            rows = c.execute('''SELECT b.id::text,b.canonical_name,b.official_website,b.official_email,
                ARRAY(SELECT a.alias FROM brand_aliases a WHERE a.brand_id=b.id ORDER BY a.alias) AS aliases,
                m.family_id,
                ARRAY(SELECT d.domain FROM brand_family_domains d
                      WHERE d.family_id=m.family_id AND d.purpose='identity' ORDER BY d.domain) AS family_domains,
                ARRAY(SELECT d.domain FROM brand_family_domains d
                      WHERE d.family_id=m.family_id AND d.purpose='tracking' ORDER BY d.domain) AS tracking_domains
                FROM brand_catalog b LEFT JOIN brand_family_members m ON m.brand_id=b.id
                ORDER BY b.canonical_name''').fetchall()
        return rows, 'available'
    except Exception:
        return [], 'unavailable'


def near_domain(observed, expected):
    # Compare whole hosts, not just substrings. A copied brand token alone is not proof.
    if observed.startswith(expected+'.') or '.'+expected+'.' in observed:
        return True
    a = observed.removeprefix('www.')
    b = expected.removeprefix('www.')
    if a == b:
        return False
    # Separator substitutions, copied roots with an added suffix, and country/
    # commercial-label swaps (bna-com.ar, afip-gob.ar.com, bbva-ar.com).
    # Compare complete labels, not arbitrary brand substrings.
    observed_labels = re.split(r'[.-]', a)
    expected_labels = b.split('.')
    if len(expected_labels) >= 2 and (
        observed_labels[:len(expected_labels)] == expected_labels
        or (len(observed_labels) == len(expected_labels)
            and observed_labels[0] == expected_labels[0]
            and sorted(observed_labels[1:]) == sorted(expected_labels[1:]))
    ):
        return True
    # Ignore a delivery subdomain while retaining the official host's label count.
    a = '.'.join(a.split('.')[-len(b.split('.')):])
    if len(b) < 5 or a == b:
        return False
    # Homoglyph substitutions, one/two edits and transposition, with a similar length.
    try:
        decoded=a.encode('ascii').decode('idna')
    except UnicodeError:
        decoded=a
    folded = normalized(decoded).translate(str.maketrans({'0':'o','1':'l','3':'e','5':'s',
        'а':'a','е':'e','о':'o','р':'p','с':'c','х':'x','у':'y','і':'i','ӏ':'l'}))
    return (folded == b or (abs(len(a)-len(b)) <= 2 and
            SequenceMatcher(None, folded, b).ratio() >= .84))


def brand_reasons(payload, urls, brands):
    from .models import RiskReason
    result = []
    sender = mailbox_domain(payload.sender)
    display = parseaddr(payload.sender)[0]
    display_domain = mailbox_domain(display)
    if not display_domain and '.' in display and ' ' not in display:
        display_domain = host(display)
    if display_domain and sender and display_domain != sender:
        result.append(RiskReason(code='display_domain_mismatch', weight=20,
            description=f'El nombre mostrado indica {display_domain}, pero el remitente real usa {sender}.',
            evidence={'display_domain':display_domain,'observed_domain':sender}))
    text = normalized(f'{display} {payload.subject} {payload.body}')
    hosts = sorted({host(u) for u in urls} - {''})
    # Similarity to another brand is not typosquatting when the observed host
    # belongs to ANY catalog brand. Identity/link mismatch remains brand-specific.
    all_official_domains = {d for brand in brands for d in brand_domains(brand)}
    from .mail_infrastructure import tracking_host
    # Service/authority name followed by a company is evidence even when the
    # brand is absent from the catalog. This is an inference, never an invented
    # official-domain record or a catalog insertion.
    claim = re.match(r'^(?:(?:equipo|departamento|area|mesa)\s+(?:de\s+)?)?(?:seguridad|soporte|security|support)(?:\s+tecnic[oa])?\s*(?:de|de la|[-–—:|])?\s+(.+)$', normalized(display))
    if not claim:
        claim = re.match(r'^(?:equipo|team|departamento)\s+(?:de\s+)?(.+)$', normalized(display))
    candidate = claim[1].strip() if claim else ''
    tokens = [token for token in re.findall(r'[a-z0-9]+',candidate) if token not in
              {'de','la','el','del','seguridad','soporte','tecnico','tecnica','equipo','team','security','support','atencion','cliente','clientes','interno','interna'}]
    known = any(normalized(name) in normalized(display) for brand in brands
                for name in [brand['canonical_name'],*(brand.get('aliases') or [])] if len(name.strip())>=3)
    domain_tokens=re.findall(r'[a-z0-9]+',sender)
    if not known and tokens and len(tokens[0])>=3 and sender and not any(token in domain_tokens for token in tokens if len(token)>=3):
        result.append(RiskReason(code='uncatalogued_brand_claim',weight=30,
            description='El nombre visible combina una empresa con un equipo de seguridad o soporte, pero no se puede relacionar con el dominio remitente.',
            evidence={'observed_domain':sender,'claimed_name':candidate[:120], 'inference':True,'catalog_match':False,
                      'limitation':'No se conoce el dominio oficial; requiere verificación por un canal independiente.'}))
    for brand in brands:
        domains = brand_domains(brand)
        if not domains:
            continue
        names = [brand['canonical_name'], *(brand.get('aliases') or [])]
        def mentions(value):
            return any(len(n.strip()) >= 3 and re.search(r'(?<!\w)' + re.escape(normalized(n)) + r'(?!\w)', value) for n in names)
        mentioned = mentions(text)
        # A newsletter can mention other brands without claiming to be them.
        claims_identity = mentions(normalized(display)) or (
            mentions(normalized(payload.subject)) and any(near_domain(sender, d) for d in domains))
        evidence = {'brand_id':str(brand['id']), 'brand_name':brand['canonical_name'], 'official_domains':domains}
        def add(code, description, weight, observed):
            result.append(RiskReason(code=code, description=description, weight=weight,
                                     evidence={**evidence, 'observed_domain':observed}))
        if claims_identity and sender and not official(sender, domains):
            add('brand_sender_mismatch', f'Posible suplantación de {brand["canonical_name"]}: {sender} no coincide con su dominio oficial ({", ".join(domains)}).', 25, sender)
            if mentions(normalized(display)):
                add('display_brand_mismatch', f'El nombre mostrado invoca a {brand["canonical_name"]}; el dominio real del remitente no coincide.', 15, sender)
        sender_official=official(sender,domains)
        # Published family tracking hosts require an aligned sender; they never
        # become mail roots or grant an exception to unrelated brands.
        family_tracking = set(brand.get('tracking_domains') or [])
        delegated_tracking=[h for h in hosts if sender_official and (
            tracking_host(h,domains) or h in family_tracking)]
        if delegated_tracking:
            result.append(RiskReason(code='marketing_tracking',weight=0,
                description='El remitente usa el dominio oficial de la marca y hay enlaces de un proveedor de seguimiento reconocido; no se consideran por sí solos enlaces ajenos a la marca.',
                evidence={**evidence,'domains':delegated_tracking,'polarity':'informational',
                          'limitation':'Proveedor compartido: esto no garantiza que el destino final sea seguro.'}))
        bad_links = [h for h in hosts if (claims_identity or (mentioned and sender_official)) and not official(h, domains)
                     and h not in delegated_tracking]
        if bad_links:
            add('brand_link_mismatch', f'El mensaje invoca a {brand["canonical_name"]}, pero contiene un enlace a {bad_links[0]}, fuera de sus dominios oficiales.', 25, bad_links[0])
        for observed in sorted(set(hosts + ([sender] if sender else []))):
            if not official(observed, all_official_domains) and any(near_domain(observed, d) for d in domains):
                add('lookalike_domain', f'El dominio {observed} se parece al oficial de {brand["canonical_name"]}; podría ser typosquatting.', 50, observed)
    return result
