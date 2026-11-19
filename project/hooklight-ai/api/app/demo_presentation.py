"""Public names for the fixed synthetic demonstration identities."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

from starlette.responses import Response


DEMO_CAMPAIGNS = {
    'defensa-' + row['key']: (row['alias'], row['title'])
    for row in json.loads(Path(__file__).with_name('demo_campaigns.json').read_text(encoding='utf-8'))
}
INTERNAL_IDS = {alias: key for key, (alias, _) in DEMO_CAMPAIGNS.items()}
CAMPAIGN_SEGMENT = re.compile(r'(?<=/campaigns/)[^/]+')
PUBLIC_ROUTES = ('/v1/operator/', '/v1/partner/', '/v1/platform/', '/v1/auth/', '/v1/account/')

_LABELS = {
    'Operador de defensa': 'Operador de demostración',
    'Seed sintético de defensa': 'Datos de demostración',
    'Archivo lógico de pruebas previo a defensa': 'Archivo de pruebas previo a la demostración',
    'Archivo lógico de datos de prueba para defensa': 'Archivo de datos de prueba previo a la demostración',
    'Organización sintética del lote de defensa': 'Organización de demostración',
    'Partner sintético revisado para la defensa': 'Partner de demostración revisado',
    'Cliente sintético de defensa': 'Cliente de demostración',
    'Lote sintético de defensa': 'Lote de demostración',
    'Datos sintéticos de defensa': 'Datos de demostración',
    'Evidencia sintética de defensa': 'Evidencia de demostración',
    'Cierre de medición sintética para defensa': 'Cierre de la medición de demostración',
    'Historial sintético de defensa': 'Historial de demostración',
    'datos sintéticos de defensa': 'datos de demostración',
    'datos de defensa': 'datos de demostración',
    'organizaciones para la defensa': 'organizaciones para la demostración',
    'defense-seed-20261106-v1': 'demo-seed-20261106-v1',
    'defense-seed-20261118-v2': 'demo-seed-20261118-v2',
    'operador.defensa@example.com': 'operador.demo@example.com',
    'laura.perez.defensa@example.com': 'laura.perez.demo@example.com',
}
_PUBLIC_VALUES = {key: alias for key, (alias, _) in DEMO_CAMPAIGNS.items()} | _LABELS
_LEGACY_VALUES = re.compile('|'.join(re.escape(key) for key in _PUBLIC_VALUES))


def internal_campaign_id(value):
    return INTERNAL_IDS.get(value, value)


def demo_label(text):
    return _LEGACY_VALUES.sub(lambda match: _PUBLIC_VALUES[match[0]], text)


def project_demo_identity(value):
    if isinstance(value, str):
        return demo_label(value)
    if isinstance(value, list):
        return [project_demo_identity(item) for item in value]
    if isinstance(value, dict):
        return {demo_label(key): project_demo_identity(item) for key, item in value.items()}
    return value


async def campaign_identity_boundary(request, call_next):
    """Resolve public paths before normal routing and scope checks."""
    path = request.scope['path']
    if not path.startswith(PUBLIC_ROUTES):
        return await call_next(request)

    real_path = CAMPAIGN_SEGMENT.sub(lambda match: internal_campaign_id(match[0]), path)
    if real_path != path:
        request.scope['path'] = real_path
        request.scope['raw_path'] = real_path.encode('utf-8')

    params = parse_qsl(request.scope['query_string'].decode('utf-8'), keep_blank_values=True)
    resolved = [(key, internal_campaign_id(value) if key in {'campaign_id', 'campaign'} else value)
                for key, value in params]
    if resolved != params:
        request.scope['query_string'] = urlencode(resolved).encode('ascii')

    response = await call_next(request)
    for name in ('content-disposition', 'location'):
        if name in response.headers:
            response.headers[name] = demo_label(response.headers[name])
    media_type = response.headers.get('content-type', '').partition(';')[0]
    if media_type not in {'application/json', 'text/csv'}:
        return response

    body = b''.join([chunk async for chunk in response.body_iterator])
    if b'defen' in body and media_type == 'application/json':
        projected = project_demo_identity(json.loads(body))
        body = json.dumps(projected, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    elif b'defen' in body:
        body = demo_label(body.decode('utf-8')).encode('utf-8')
    result = Response(body, status_code=response.status_code, background=response.background)
    result.raw_headers = [(key, value) for key, value in response.raw_headers if key != b'content-length']
    result.headers['content-length'] = str(len(body))
    return result
