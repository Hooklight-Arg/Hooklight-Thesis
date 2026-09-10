import re
import unicodedata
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
IP_HOST_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def normalized_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value or "")
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn").lower()


def extract_urls(body: str, explicit_links: list[str]) -> list[str]:
    urls = set(explicit_links or [])
    urls.update(URL_RE.findall(body or ""))
    return sorted(urls)


def sender_domain(sender: str) -> str:
    if "@" not in sender:
        return ""
    return sender.split("@", 1)[1].strip().lower().strip(">")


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
        "Bajo": "Permitir con monitoreo normal.",
        "Medio": "Advertir al usuario antes de interactuar.",
        "Alto": "Enviar a revision del administrador o equipo de seguridad.",
        "Critico": "Poner en cuarentena recomendada y avisar al administrador.",
    }[level]


def analyze_email_risk(payload: EmailAnalysisRequest) -> EmailAnalysisResponse:
    text = normalized_text(f"{payload.subject} {payload.body}")
    sender_text = normalized_text(payload.sender)
    urls = extract_urls(payload.body, payload.links)
    reasons: list[RiskReason] = []

    def add(code: str, description: str, weight: int) -> None:
        reasons.append(RiskReason(code=code, description=description, weight=weight))

    if any(term in text for term in URGENT_TERMS):
        add("urgent_language", "El mensaje usa lenguaje de urgencia o presion temporal.", 15)

    if any(term in text for term in SENSITIVE_TERMS):
        add("sensitive_request", "El mensaje menciona datos sensibles o credenciales.", 25)

    domain = sender_domain(payload.sender)
    if domain and any(word in domain for word in ["seguridad", "soporte", "validacion"]):
        add("sender_domain_social_engineering", "El dominio del remitente usa palabras que buscan parecer confiables.", 10)

    if urls:
        add("links_present", "El correo contiene enlaces que deben revisarse antes de hacer clic.", 5)

    if urls and any(term in text for term in ACTION_TERMS):
        add("action_link", "El mensaje solicita realizar una accion desde un enlace.", 20)

    if any(term in sender_text for term in TRUSTED_IDENTITY_TERMS):
        add("trusted_identity", "El remitente visible usa una identidad interna o de confianza.", 10)

    for url in urls:
        parsed = urlparse(url)
        host = (parsed.netloc or "").lower().split(":", 1)[0]
        if host in SHORTENERS:
            add("short_url", f"El enlace usa acortador de URL: {host}.", 15)
        if parsed.scheme != "https":
            add("no_https", f"El enlace no usa HTTPS: {url}.", 10)
        if IP_HOST_RE.match(host):
            add("ip_url", f"El enlace usa una IP directa en vez de un dominio: {host}.", 20)

    suspicious_attachments = [
        name for name in payload.attachments if name.lower().endswith(DANGEROUS_EXTENSIONS)
    ]
    if suspicious_attachments:
        add(
            "dangerous_attachment",
            "El correo incluye adjuntos con extension riesgosa: " + ", ".join(suspicious_attachments),
            25,
        )

    score = min(100, sum(reason.weight for reason in reasons))
    level = score_to_level(score)
    advice = [
        "No responder con datos personales o credenciales.",
        "No abrir enlaces ni adjuntos si el origen no esta verificado.",
        "Validar el pedido por un canal oficial alternativo.",
    ]
    if level in {"Alto", "Critico"}:
        advice.append("Reportar el correo al area de seguridad o administrador.")

    return EmailAnalysisResponse(
        risk_level=level,
        risk_score=score,
        reasons=reasons,
        suggested_action=level_to_action(level),
        preventive_advice=advice,
    )
