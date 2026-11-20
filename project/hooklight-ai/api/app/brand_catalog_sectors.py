"""Display sectors shared by the consent forms and the operator catalog."""

from .brand_matching import normalize_brand_name


_SECTORS_BY_GROUP = {
    "Bancos": ("Bancos", "Bancario y financiero"),
    "Billeteras y pagos": ("Billeteras y pagos",),
    "Organismos públicos": (
        "Organismos públicos", "Organismo público", "Gobierno y servicios públicos", "Contable e impositivo",
    ),
    "Seguros y ART": ("Seguros y ART", "Seguros", "Riesgos del trabajo (ART)"),
    "Correo y logística": ("Correo y logística", "Logística y correo"),
    "Servicios públicos y energía": (
        "Servicios públicos y energía", "Servicios públicos", "Energía", "Energía y combustibles",
    ),
    "Telecomunicaciones": ("Telecomunicaciones",),
    "Salud y obras sociales": ("Salud y obras sociales",),
    "Turismo y transporte": (
        "Turismo y transporte", "Transporte / turismo", "Turismo", "Turismo / movilidad", "Turismo / transporte",
    ),
    "Entretenimiento y suscripciones": (
        "Entretenimiento y suscripciones", "Entretenimiento / streaming", "Entretenimiento / suscripciones",
    ),
    "Redes sociales y mensajería": (
        "Redes sociales y mensajería", "Tecnología / mensajería", "Tecnología / redes sociales",
    ),
    "Educación": ("Educación",),
    "Herramientas de trabajo": (
        "Herramientas de trabajo", "Inteligencia artificial", "Tecnología / servicios digitales",
        "Tecnología y correo electrónico",
    ),
    "Comercio y tiendas en línea": (
        "Comercio y tiendas en línea", "Comercio electrónico", "Comercio electrónico / delivery",
        "Gastronomía / retail", "Indumentaria / retail", "Salud / retail", "Supermercados y retail",
        "Tecnología / retail",
    ),
}
_GROUP_BY_SECTOR = {
    normalize_brand_name(sector): group
    for group, sectors in _SECTORS_BY_GROUP.items()
    for sector in sectors
}

# Correcciones del corte 3c mientras las fichas conservan sus sectores mixtos.
# Se condicionan al sector anterior para respetar una reclasificación posterior.
_SECTOR_CORRECTIONS = {
    "935474df-df84-48f5-9dc3-761bf1346de9": ("gobierno y servicios publicos", "Servicios públicos y energía"),
    "6173f5d4-5383-4243-81fe-899223d9693d": ("bancario y financiero", "Billeteras y pagos"),
    "461b04cd-2090-49d1-91f7-b614adb7da18": ("bancario y financiero", "Billeteras y pagos"),
    "eb5a9a2b-34b5-48fb-8e25-400d4c8111e1": ("bancario y financiero", "Billeteras y pagos"),
    "78d82425-28c3-4f7f-a309-e144ebec6f8e": ("bancario y financiero", "Billeteras y pagos"),
    "cfcf1758-384c-45fd-a8fd-a7bfadfc9f3f": ("bancario y financiero", "Billeteras y pagos"),
    "30baf2de-d794-4c66-a396-c33bb5894208": ("bancario y financiero", "Billeteras y pagos"),
    "04624e67-48df-4cf6-b9a7-228549d18dfd": ("bancario y financiero", "Billeteras y pagos"),
}


def catalog_group(sector: str | None, brand_id: object = None) -> str:
    key = normalize_brand_name(sector or "")
    correction = _SECTOR_CORRECTIONS.get(str(brand_id))
    if correction and key == correction[0]:
        return correction[1]
    return _GROUP_BY_SECTOR.get(key, "Otros")
