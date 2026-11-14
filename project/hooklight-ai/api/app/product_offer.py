"""Public product descriptions and support contacts for client surfaces."""

import os
from urllib.parse import urlsplit


def product_offer(partner=None):
    public_web = os.getenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL', '').strip().rstrip('/')
    url = urlsplit(public_web)
    partner = partner or {}
    return {
        'products': (
            ('Guard', 'Analiza correos sospechosos desde Gmail.'),
            ('Verify', 'Revisa mensajes y enlaces sospechosos.'),
            ('Academy', 'Ofrece ejercicios para practicar hábitos de seguridad.'),
        ),
        'support_email': 'soporte@hooklight.org',
        'web': public_web if url.scheme in {'http', 'https'} and url.hostname else '',
        'partner_name': partner.get('legal_name'),
        'partner_email': partner.get('support_email'),
    }
