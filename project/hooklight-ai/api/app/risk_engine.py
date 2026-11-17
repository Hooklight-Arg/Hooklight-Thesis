import re
import unicodedata
from ipaddress import ip_address
from urllib.parse import urlparse

from .models import EmailAnalysisRequest, EmailAnalysisResponse, RiskReason

SHORTENERS = {
    "bit.ly",
    "tinyurl.com",
    "t.co",
    "goo.gl",
    "ow.ly",
    "is.gd",
    "cutt.ly",
    "rebrand.ly",
}

URGENT_TERMS = [
    "urgente",
    "ultimo aviso",
    "suspendida",
    "suspendido",
    "bloqueada",
    "bloqueado",
    "verificar ahora",
    "accion requerida",
    "vence hoy",
]

SENSITIVE_TERMS = [
    "contrasena",
    "password",
    "token",
    "codigo de seguridad",
    "tarjeta",
    "dni",
    "cuil",
    "cuit",
    "clave",
    "pin",
]

ACTION_TERMS = [
    "revisa el aviso",
    "revise el aviso",
    "ingresa al enlace",
    "ingrese al enlace",
    "haga clic",
    "confirma ahora",
    "confirme ahora",
    "actualiza ahora",
    "actualice ahora",
    "accede ahora",
    "acceda ahora",
    "descarga el archivo",
    "descargue el archivo",
]

TRUSTED_IDENTITY_TERMS = [
    "mesa de ayuda",
    "soporte tecnico",
    "equipo de seguridad",
    "administrador",
    "recursos humanos",
]

DANGEROUS_EXTENSIONS = (
    ".html",
    ".htm",
    ".exe",
    ".scr",
    ".js",
    ".vbs",
    ".bat",
    ".cmd",
    ".ps1",
    ".docm",
    ".xlsm",
    ".zip",
    ".rar",
)

URL_RE = re.compile(r"https?://[^\s<>'\"]+", re.IGNORECASE)

CATEGORY_LIMITS = {'content': 75, 'identity': 70, 'destination': 70,
                   'transport': 15, 'attachments': 65, 'metadata': 15, 'general': 5, 'ai': 20}
CATEGORY_CODES = {
    'content': {'urgent_language', 'sensitive_request', 'action_link', 'credential_action', 'trusted_identity'},
    'identity': {'sender_domain_social_engineering', 'display_domain_mismatch', 'brand_sender_mismatch',
                 'display_brand_mismatch', 'lookalike_domain', 'mixed_script_domain', 'deceptive_subdomain', 'internationalized_domain'},
    'destination': {'short_url', 'ip_url', 'brand_link_mismatch', 'link_text_mismatch', 'url_userinfo', 'redirector_unwrapped'},
    'transport': {'no_https'},
    'attachments': {'dangerous_attachment', 'active_attachment', 'double_extension_attachment', 'bidi_attachment'},
    'metadata': {'reply_to_mismatch', 'reply_to_alignment', 'sender_link_alignment'},
    'general': {'links_present'}, 'ai': {'ai_reinforcement'},
}


def cap_categories(reasons):
    totals = {category: 0 for category in CATEGORY_LIMITS}
    output = []
    for reason in sorted(reasons, key=lambda item: -item.weight):
        category = next((name for name, codes in CATEGORY_CODES.items() if reason.code in codes), 'content')
        weight = max(0, min(reason.weight, CATEGORY_LIMITS[category] - totals[category]))
        totals[category] += weight
        output.append(reason.model_copy(update={'weight': weight, 'evidence': {
            **reason.evidence, 'category': category, 'original_weight': reason.weight,
            'category_maximum': CATEGORY_LIMITS[category],
        }}))
    return output, totals


def normalized_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value or "")
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn").lower()


def extract_urls(body: str, explicit_links: list[str]) -> list[str]:
    urls = set(explicit_links or [])
    urls.update(URL_RE.findall(body or ""))
    web_urls = []
    for url in urls:
        try:
            parsed = urlparse(url)
            if parsed.scheme.lower() in {"http", "https"} and parsed.hostname:
                web_urls.append(url)
        except ValueError:
            continue
    return sorted(web_urls)


def sender_domain(sender: str) -> str:
    from .risk_signals import mailbox_domain
    return mailbox_domain(sender)


def score_to_level(score: int) -> str:
    if score >= 75:
        return "Critico"
    if score >= 50:
        return "Alto"
    if score >= 25:
        return "Medio"
    return "Bajo"


def level_to_action(level: str) -> str:
    return {
        "Bajo": "No se detectaron señales de riesgo relevantes. Puede continuar con normalidad.",
        "Medio": "Se detectaron algunas señales. Se recomienda verificar el remitente antes de abrir enlaces o adjuntos.",
        "Alto": "Se recomienda no interactuar con este correo.",
        "Critico": "Se recomienda no interactuar con este correo: no abra sus enlaces ni adjuntos y no responda.",
    }[level]


def _rules_email_risk(payload: EmailAnalysisRequest) -> EmailAnalysisResponse:
    text = normalized_text(f"{payload.subject} {payload.body}")
    sender_text = normalized_text(payload.sender)
    from .email_evidence import unwrap_url
    urls = sorted({unwrap_url(url)[0] for url in extract_urls(
        payload.body, [*payload.links, *(link.href for link in payload.link_details)])})
    reasons: list[RiskReason] = []

    def add(code: str, description: str, weight: int) -> None:
        reasons.append(RiskReason(code=code, description=description, weight=weight))

    if any(term in text for term in URGENT_TERMS):
        add("urgent_language", "El mensaje usa lenguaje de urgencia o presion temporal.", 15)

    if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) for term in SENSITIVE_TERMS):
        add("sensitive_request", "El mensaje menciona datos sensibles o credenciales.", 25)

    domain = sender_domain(payload.sender)
    if domain and any(word in domain for word in ["seguridad", "soporte", "validacion"]):
        add("sender_domain_social_engineering", "El dominio del remitente usa palabras que buscan parecer confiables.", 10)

    if urls:
        add("links_present", "El correo contiene enlaces que deben revisarse antes de hacer clic.", 5)

    if urls and any(term in text for term in ACTION_TERMS):
        add("action_link", "El mensaje solicita realizar una accion desde un enlace.", 20)

    # Preserve strong credential-collection detection when repeated URLs are
    # deduplicated. Mere mentions (including preventive warnings) do not qualify.
    sensitive_pattern = r"(?<!\w)(?:" + "|".join(re.escape(term) for term in SENSITIVE_TERMS) + r")(?!\w)"
    request_pattern = r"\b(?:confirmar|confirme|escriba|informe|compartir|comparta|entregue|actualice)\b.{0,80}" + sensitive_pattern
    explicit_request = any(
        re.search(request_pattern, clause) and not re.search(r"\b(?:no|nunca|jamas|evite)\b", clause)
        for clause in re.split(r"[.!?;\n]", text)
    )
    if explicit_request and {"sensitive_request", "action_link"} <= {reason.code for reason in reasons}:
        add("credential_action", "El mensaje solicita entregar o confirmar datos sensibles mediante un enlace de acción.", 15)

    if any(term in sender_text for term in TRUSTED_IDENTITY_TERMS):
        add("trusted_identity", "El remitente visible usa una identidad interna o de confianza.", 10)

    # One contribution per host; many links cannot dominate the other signals.
    link_signals = {code: {} for code in ("short_url", "no_https", "ip_url")}
    for url in urls:
        parsed = urlparse(url)
        from .risk_signals import host as domain_host
        host = domain_host(url)
        if host in SHORTENERS:
            link_signals["short_url"].setdefault(host, set()).add(url)
        if parsed.scheme.lower() == "http":
            link_signals["no_https"].setdefault(host, set()).add(url)
        try:
            ip_address(host)
        except ValueError:
            pass
        else:
            link_signals["ip_url"].setdefault(host, set()).add(url)

    for code, unit, cap, singular, plural in (
        ("no_https", 10, 15, "enlace usa una conexión sin HTTPS", "enlaces usan una conexión sin HTTPS"),
        ("short_url", 15, 20, "enlace oculta su destino con un acortador", "enlaces ocultan su destino con acortadores"),
        ("ip_url", 20, 25, "enlace usa una dirección IP en lugar de un dominio", "enlaces usan direcciones IP en lugar de dominios"),
    ):
        domains = sorted(link_signals[code])
        if not domains:
            continue
        count = sum(len(values) for values in link_signals[code].values())
        reasons.append(RiskReason(code=code, weight=min(cap, unit * len(domains)),
            description=f"{count} {singular if count == 1 else plural} ({', '.join(domains)}).",
            evidence={"domains": domains, "link_count": count, "domain_count": len(domains), "maximum_weight": cap}))

    suspicious_attachments = [
        name for name in payload.attachments if name.lower().endswith(DANGEROUS_EXTENSIONS)
    ]
    if suspicious_attachments:
        add(
            "dangerous_attachment",
            "El correo incluye adjuntos con extensión riesgosa: " + ", ".join(sorted({"." + n.rsplit(".", 1)[-1].lower() for n in suspicious_attachments})),
            25,
        )

    score = min(100, sum(reason.weight for reason in reasons))
    level = score_to_level(score)
    advice = [level_to_action(level)]

    return EmailAnalysisResponse(
        risk_level=level,
        risk_score=score,
        reasons=reasons,
        suggested_action=level_to_action(level),
        preventive_advice=advice,
    )

def analyze_email_risk(payload):
    from .risk_signals import catalog, brand_reasons
    from .analysis_reinforcement import reinforce
    from .email_evidence import metadata_reasons, unwrap_url
    result = _rules_email_risk(payload)
    brands, status = catalog()
    urls = extract_urls(payload.body, [*payload.links, *(link.href for link in payload.link_details)])
    destinations = sorted({unwrap_url(url)[0] for url in urls})
    reasons, categories = cap_categories([
        *result.reasons, *brand_reasons(payload, destinations, brands), *metadata_reasons(payload, urls, brands)])
    score = min(100, sum(r.weight for r in reasons))
    level = score_to_level(score)
    result = result.model_copy(update={'reasons':reasons,'risk_score':score,'rules_score':score,
        'risk_level':level,'suggested_action':level_to_action(level),'catalog_status':status,
        'category_scores': categories, 'category_limits': CATEGORY_LIMITS})
    result = reinforce(result, payload)
    # Brand checks and AI can raise the final level. Advice follows that final level.
    action = level_to_action(result.risk_level)
    return result.model_copy(update={
        'engine_version': 'rules-20261117-p4.2', 'suggested_action': action,
        'preventive_advice': [action],
        'reasons': sorted(result.reasons, key=lambda reason: -reason.weight),
        'category_scores': {**categories, 'ai': min(20, max(0, result.risk_score - score))},
        'metadata_status': {
            'link_text': 'provided' if payload.link_details else 'unavailable',
            'reply_to': 'provided' if payload.reply_to else 'unavailable',
            'spf_dkim_dmarc': 'unavailable_from_gmail_dom',
        },
    })
