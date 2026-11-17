"""Public product descriptions and support contacts for client surfaces."""

import os
from urllib.parse import urlsplit


# Identity matches operator-products.css / operator-products.js.
PRODUCTS = (
    dict(name='Academy', slug='/soluciones/academy.html', color='#b088f9',
         icon='m3 8 9-4 9 4-9 4-9-4 M7 10v5c0 3 10 3 10 0v-5'),
    dict(name='Guard', slug='/soluciones/guard.html', color='#2fbf98',
         icon='m12 3 7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3 M9 12l2 2 4-4'),
    dict(name='Verify', slug='/soluciones/verify.html', color='#4f9bff',
         icon='M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M16 16l5 5'),
)

DIRECT_COPY = (
    ('Convierte lo que aprendiste hoy en práctica: ejercicios cortos para que el equipo gane reflejos.',
     'querés que el próximo simulacro dé mejor.'),
    ('Vigila los correos sospechosos directo en Gmail, sin que nadie tenga que acordarse de mirar.',
     'buscás protección que trabaje sola.'),
    ('Una segunda opinión al instante: el equipo consulta un mensaje dudoso antes de arriesgarse.',
     'querés dar una mano a mano en el día a día.'),
)
PARTNER_COPY = (
    ('Entrená al equipo con ejercicios cortos y guiados. Mejora medición a medición.',
     'viste mucho clic y querés bajarlo.'),
    ('Analiza los correos sospechosos directo en Gmail y avisa antes de que alguien caiga.',
     'querés protección automática en la casilla.'),
    ('Chequeá cualquier mensaje o enlace dudoso en segundos, desde el celu o la compu.',
     'el equipo quiere consultar antes de hacer clic.'),
)


def product_offer(partner=None):
    public_web = os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL', '').strip().rstrip('/')
    try:
        url = urlsplit(public_web)
        valid_base = (url.scheme in {'http', 'https'} and bool(url.hostname)
                      and not url.username and not url.password and not url.query and not url.fragment
                      and not any(char.isspace() for char in public_web))
        # Accessing port also validates malformed port values.
        url.port
    except ValueError:
        valid_base = False
    public_web = public_web if valid_base else ''
    copy = PARTNER_COPY if partner else DIRECT_COPY
    partner = partner or {}
    return {
        'products': tuple(dict(**product, blurb=blurb, ideal=ideal,
                               url=public_web + product['slug'] if public_web else '')
                          for product, (blurb, ideal) in zip(PRODUCTS, copy)),
        'support_email': os.getenv('HOOKLIGHT_AUTHORITY_CONTACT', '').strip() or 'hooklightar@gmail.com',
        'web': public_web,
        'partner_name': partner.get('legal_name'),
        'partner_email': partner.get('support_email'),
    }
