"""Read only executed revisions; emit non-interactive, privacy-filtered text.

Raw delivery payloads and roster identifiers stay inside this module and never
enter the template context. Content without matching immutable evidence is omitted.
"""
from html import unescape
from html.parser import HTMLParser
import re
import unicodedata
from urllib.parse import urlsplit


def folded(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value).casefold()) if not unicodedata.combining(c))


class Redactor:
    def __init__(self, identities=()):
        values = sorted({unescape(str(v)).strip() for v in identities if v and len(str(v).strip()) >= 2}, key=len, reverse=True)
        self.names = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(v) for v in values) + r')(?!\w)', re.I) if values else None

    def __call__(self, value):
        text = unescape(str(value or ''))
        if self.names:
            text = self.names.sub('[dato personal omitido]', text)
        text = re.sub(r'\b[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}\b', '[dirección omitida]', text)
        text = re.sub(r'https?://[^\s<>]+', '[enlace de simulación]', text, flags=re.I)
        text = re.sub(r'\{\{[^}]+\}\}', '[dato de la simulación]', text)
        text = re.sub(r'\b[0-9a-f]{8}-[0-9a-f-]{27,}\b', '[identificador omitido]', text, flags=re.I)
        text = re.sub(r'(?<!\w)\+?\d[\d ()-]{6,}\d(?!\w)', '[número omitido]', text)
        return text


def domain_only(value):
    try:
        parsed = urlsplit(value if '://' in value else 'https://' + value.rsplit('@', 1)[-1])
        host = parsed.hostname
        if parsed.scheme not in {'http', 'https'} or not host:
            return None
        # Tracking URLs sometimes encode an address or token in a hostname.
        if any(len(part) > 32 for part in host.split('.')) or re.search(r'[0-9a-f]{20,}', host, re.I):
            return None
        return host
    except ValueError:
        return None


CATEGORIES = (
    ('sender', 'Remitente', ('sender', 'remitente', 'suplant', 'spoof')),
    ('domain', 'Dominio', ('domain', 'dominio', 'typosquatting')),
    ('urgency', 'Urgencia', ('urgent', 'urgenc', 'urgency', 'amenaza', 'presion', 'bloqueo')),
    ('link', 'Enlace', ('link', 'enlace', 'url', 'destino')),
)


def registered_signals(metadata, redact):
    signals, categories = [], set()
    descriptions = list(metadata.get('risk_signals') or ()) + list(metadata.get('signal_codes') or ())
    research = metadata.get('research_evidence') or {}
    for adaptation in research.get('adaptations', ()):
        if adaptation.get('action') == 'recreated':
            descriptions.append(adaptation.get('explanation') or adaptation.get('feature_key', ''))
    for raw in descriptions:
        if not isinstance(raw, str) or not raw.strip():
            continue
        text = folded(raw)
        found = [(key, title) for key, title, words in CATEGORIES if any(word in text for word in words)]
        categories.update(key for key, _ in found)
        title = ' / '.join(title for _, title in found) or 'Señal registrada'
        if re.fullmatch(r'[a-z][a-z0-9_]+', raw) and '_' in raw:
            if not found:
                continue  # No invented translation for an unknown specialist code.
            description = 'Señal registrada en la revisión: ' + title.lower() + '.'
        else:
            description = redact(raw)
        entry = dict(title=title, description=description)
        if entry not in signals:
            signals.append(entry)
    return signals, categories


class EmailText(HTMLParser):
    def __init__(self, redact, categories):
        super().__init__(convert_charrefs=True)
        self.redact, self.categories = redact, categories
        self.blocks, self.current = [], []
        self.hidden = []
        self.link_depth = 0

    def flush(self):
        if self.current:
            self.blocks.append(self.current)
            self.current = []

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'head', 'iframe', 'object', 'svg', 'form'}:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in {'p', 'div', 'li', 'br', 'h1', 'h2', 'h3', 'h4', 'tr'}:
            self.flush()
        if tag == 'a':
            self.link_depth += 1
            host = domain_only(dict(attrs).get('href', ''))
            if host:
                self.current.append(dict(text=' [destino: ' + self.redact(host) + '] ', mark='link' in self.categories or 'domain' in self.categories))

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag == 'a':
            self.link_depth = max(0, self.link_depth-1)
        if tag in {'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'tr'}:
            self.flush()

    def handle_data(self, value):
        if self.hidden or not value.strip():
            return
        text = self.redact(value.strip())
        mark = self.link_depth > 0 and 'link' in self.categories
        if 'urgency' in self.categories and re.search(r'urgent|urgenc|bloque|plazo|antes de|inmediat|vence', folded(text)):
            mark = True
        self.current.append(dict(text=text + ' ', mark=mark))


def project_email(content, metadata, identities=(), *, label):
    redact = Redactor(identities)
    signals, categories = registered_signals(metadata or {}, redact)
    parsed = EmailText(redact, categories)
    parsed.feed(content.get('html_body', ''))
    parsed.close()
    parsed.flush()
    host = domain_only(content.get('sender_email', ''))
    return dict(label=label, sender_name=redact(content.get('sender_name')),
        sender_email='[casilla]@' + redact(host) if host else '[dirección omitida]',
        sender_mark=bool(categories & {'sender', 'domain'}),
        subject=redact(content.get('subject')), subject_mark='urgency' in categories,
        blocks=parsed.blocks, signals=signals)


def load_sent_report_emails(cursor, principal, campaign_id):
    from .campaign_metrics import _rows
    from .campaign_manifest_schedule import schedule_hash
    from .domain_contracts import Artifact, document_hash
    rows = _rows(cursor, '''WITH scope AS (
        SELECT id,organization_id,COALESCE(results_closed_at,results_close_at) AS observed_until
        FROM campaigns WHERE id=%s AND organization_id=%s::uuid
        ), variant_clicks AS (
        SELECT v.organization_id,v.campaign_id,v.email_id,v.revision_id,
          COUNT(DISTINCT v.user_id) AS click_users
        FROM campaign_event_attribution v JOIN scope c
          ON (v.organization_id,v.campaign_id)=(c.organization_id,c.id)
        WHERE v.event_type='click' AND v.event_at<=c.observed_until
        GROUP BY v.organization_id,v.campaign_id,v.email_id,v.revision_id
        ) SELECT DISTINCT d.email_id::text,d.revision_number,
        a.document AS artifact,a.content_hash,u.payload,u.payload_hash,
        r.generation_info->'artifacts'->draft.artifact_id::text AS metadata,
        COALESCE(clicks.click_users,0) AS click_users
        FROM campaign_delivery_attribution d
        JOIN scope c ON (d.organization_id,d.campaign_id)=(c.organization_id,c.id)
        JOIN campaign_deliveries cd ON (cd.organization_id,cd.campaign_id,cd.id)=(d.organization_id,d.campaign_id,d.delivery_id)
        JOIN campaign_execution_units u ON (u.organization_id,u.campaign_id,u.id,u.delivery_id)=(cd.organization_id,cd.campaign_id,cd.execution_unit_id,cd.id)
        JOIN ai_campaign_drafts draft ON (draft.organization_id,draft.campaign_id,draft.id)=(cd.organization_id,cd.campaign_id,cd.draft_id)
        JOIN campaign_email_artifacts a ON (a.organization_id,a.campaign_id,a.revision_id,a.id)=(d.organization_id,d.campaign_id,d.revision_id,draft.artifact_id)
        JOIN campaign_email_revisions r ON (r.organization_id,r.campaign_id,r.email_id,r.id)=(d.organization_id,d.campaign_id,d.email_id,d.revision_id)
        LEFT JOIN variant_clicks clicks ON (clicks.organization_id,clicks.campaign_id,clicks.email_id,clicks.revision_id)=
          (d.organization_id,d.campaign_id,d.email_id,d.revision_id)
        WHERE d.attribution='explicit'
          AND d.status='sent' AND u.state='sent'
        ORDER BY d.email_id::text,d.revision_number''', (campaign_id, principal.organization_id))
    if not rows:
        return ()
    people = _rows(cursor, '''SELECT name,first_name,last_name,email FROM participants
        WHERE organization_id=%s::uuid''', (principal.organization_id,))
    identities = [value for row in people for value in row.values() if value]
    result, variants = [], set()
    sent_variants = {(row['email_id'], row['revision_number']) for row in rows}
    for row in rows:
        try:
            artifact = Artifact.model_validate(row['artifact'])
            if document_hash('artifact', artifact) != row['content_hash']:
                continue  # Includes retired/redacted evidence: never reconstruct it.
            if schedule_hash('execution_payload', row['payload']) != row['payload_hash']:
                continue
            content = artifact.content.model_dump(mode='json')
            if content != row['payload'].get('content'):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        email = project_email(content, row.get('metadata'), [*identities, str(artifact.recipient.address)],
            label='Ejemplo del correo enviado')
        variants.add((row['email_id'], row['revision_number']))
        result.append((row.get('click_users'), email))
    if not result or variants!=sent_variants or (len(variants)>1 and any(count is None for count,_ in result)):
        return ()  # No claim about the most-clicked variant without attribution.
    count, email = max(result, key=lambda item: item[0] if item[0] is not None else -1)
    return ({**email, 'variant_count': len(variants), 'click_users':count},)
