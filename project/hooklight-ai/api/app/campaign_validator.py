import re
from dataclasses import dataclass

from .brand_matching import normalize_brand_name
from .models import CampaignGenerationRequest, GeneratedCampaign
from .generation_context import quality_warnings

BLOCKED_TERMS = [
    "ingrese su contrasena",
    "ingresa tu contrasena",
    "password",
    "token real",
    "codigo 2fa",
    "numero de tarjeta",
    "cvv",
    "clave bancaria",
    "home banking",
    "descargar .exe",
    ".exe",
    ".scr",
    ".bat",
    ".vbs",
    "historia clinica",
    "datos medicos",
]

HIGH_PRESSURE_TERMS = [
    "despido",
    "sancion disciplinaria",
    "emergencia medica",
    "denuncia penal",
    "embargo",
]

KNOWN_BRANDS = [
    "arca",
    "afip",
    "mercado pago",
    "banco nacion",
    "banco galicia",
    "santander",
    "bbva",
    "visa",
    "mastercard",
    "anses",
]


@dataclass
class ValidationResult:
    ok: bool
    warnings: list[str]


def validate_campaign(campaign: GeneratedCampaign, request: CampaignGenerationRequest) -> ValidationResult:
    warnings: list[str] = []
    combined = " ".join(
        [
            campaign.scenario,
            campaign.subject,
            campaign.sender_name,
            campaign.sender_email,
            campaign.html_body,
            campaign.landing_html,
            " ".join(campaign.risk_signals),
            " ".join(campaign.ethical_notes),
        ]
    ).lower()
    # Verified embedded PNG bytes are not language. Scanning base64 as prose
    # produced accidental matches (e.g. "cvv") in genuine cached logos.
    combined=re.sub(r'data:image/png;base64,[a-z0-9+/=]+','[logo cacheado]',combined,flags=re.I)

    for term in BLOCKED_TERMS:
        if term in combined:
            warnings.append(f"Contenido bloqueado por termino sensible: {term}")

    for term in HIGH_PRESSURE_TERMS:
        if term in combined:
            warnings.append(f"Contenido bloqueado por presion psicologica excesiva: {term}")

    authorized = {normalize_brand_name(brand) for brand in request.organization.authorized_brand_names}
    for brand in KNOWN_BRANDS:
        if re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", combined) and not any(
            re.search(r"(?<!\w)" + re.escape(brand) + r"(?!\w)", name) for name in authorized
        ):
            warnings.append(f"Marca real no autorizada detectada: {brand}")
    for brand in request.organization.known_brand_names:
        normalized=normalize_brand_name(brand)
        if len(normalized)<3 or normalized in authorized:continue
        if re.search(r'(?<!\w)'+re.escape(normalized)+r'(?!\w)',normalize_brand_name(combined)):
            warnings.append('Sistema/marca no declarado ni autorizado: '+brand)

    preferred = normalize_brand_name(request.organization.preferred_brand_name or "")
    email_text = normalize_brand_name(" ".join((campaign.subject, campaign.html_body)))
    if preferred and not re.search(r"(?<!\w)" + re.escape(preferred) + r"(?!\w)", email_text):
        warnings.append("La marca seleccionada del catálogo no aparece en el correo simulado.")

    if "{{TRACKING_LINK}}" not in campaign.html_body:
        warnings.append("El HTML del correo no contiene el placeholder {{TRACKING_LINK}}")

    if "{{OPEN_PIXEL}}" not in campaign.html_body:
        warnings.append("El HTML del correo no contiene el placeholder {{OPEN_PIXEL}}")

    if not re.search(r"<html[\s>]", campaign.html_body, re.IGNORECASE):
        warnings.append("El cuerpo del correo no parece HTML completo")

    if not re.search(r"<html[\s>]", campaign.landing_html, re.IGNORECASE):
        warnings.append("La landing educativa no parece HTML completo")

    if not campaign.risk_signals:
        warnings.append("La campana no explica senales de riesgo")

    if not campaign.requires_human_approval:
        warnings.append("La campana debe requerir aprobacion humana")

    warnings.extend(quality_warnings(campaign,request))
    return ValidationResult(ok=not warnings, warnings=list(dict.fromkeys(warnings)))
