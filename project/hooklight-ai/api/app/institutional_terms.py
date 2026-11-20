"""Version of the information document acknowledged on institutional intake."""

TERMS_VERSION = '2026-11-19'
TERMS_COOKIE = 'hooklight_institutional_terms'

INDIVIDUAL_DETAIL_CLAUSE = (
    'La organización puede solicitar por escrito a Hooklight el detalle de personas puntuales '
    'para acompañarlas o capacitarlas. Debe indicar el motivo y las personas, correos o áreas '
    'que desea consultar. Hooklight evalúa el pedido y, si corresponde, entrega un informe '
    'individual. El acceso queda registrado y se limita al personal autorizado. La organización '
    'se compromete a usarlo exclusivamente con fines preventivos y formativos y a haber '
    'informado previamente a sus integrantes, tal como declara en la autorización.'
)


def acknowledged_version(cookie):
    return TERMS_VERSION if cookie == TERMS_VERSION else None
