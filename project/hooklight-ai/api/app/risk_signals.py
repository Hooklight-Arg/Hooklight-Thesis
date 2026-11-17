"""Local, deterministic brand checks. No DNS, URL fetching or remote lookup."""
import os
import re
import unicodedata
from difflib import SequenceMatcher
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


def catalog():
    if not os.getenv('HOOKLIGHT_DATABASE_URL'):
        return [], 'unavailable'
    try:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], connect_timeout=2, row_factory=dict_row) as c:
            c.read_only = True
            c.execute("SET LOCAL statement_timeout = '1500ms'")
            rows = c.execute('''SELECT b.id::text,b.canonical_name,b.official_website,b.official_email,
                coalesce(array_agg(a.alias) FILTER (WHERE a.alias IS NOT NULL),'{}') AS aliases
                FROM brand_catalog b LEFT JOIN brand_aliases a ON a.brand_id=b.id
                GROUP BY b.id ORDER BY b.canonical_name''').fetchall()
        return rows, 'available'
    except Exception:
        return [], 'unavailable'


def near_domain(observed, expected):
    # Compare whole hosts, not just substrings. A copied brand token alone is not proof.
    if observed.startswith(expected+'.') or '.'+expected+'.' in observed:
        return True
    a = observed.removeprefix('www.')
    b = expected.removeprefix('www.')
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
    for brand in brands:
        domains = sorted({host(brand.get('official_website') or '').removeprefix('www.'), mailbox_domain(brand.get('official_email') or '')} - {''})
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
        bad_links = [h for h in hosts if (claims_identity or (mentioned and official(sender, domains))) and not official(h, domains)]
        if bad_links:
            add('brand_link_mismatch', f'El mensaje invoca a {brand["canonical_name"]}, pero contiene un enlace a {bad_links[0]}, fuera de sus dominios oficiales.', 25, bad_links[0])
        for observed in sorted(set(hosts + ([sender] if sender else []))):
            if not official(observed, domains) and any(near_domain(observed, d) for d in domains):
                add('lookalike_domain', f'El dominio {observed} se parece al oficial de {brand["canonical_name"]}; podría ser typosquatting.', 50, observed)
    return result
