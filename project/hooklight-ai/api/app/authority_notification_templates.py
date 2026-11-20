"""Institutional notices from the campaign authority queue."""

from html import escape

TEMPLATES = {
    'before_start': (
        'Tu campaña empieza mañana',
        'Mañana empieza la simulación de concientización en {organizacion}. Los correos se enviarán según '
        'la programación acordada. Si necesitás ajustar o suspender la actividad, escribinos antes del inicio.',
    ),
    'started': (
        'Tu campaña empezó',
        'Ya comenzó la simulación de concientización en {organizacion}. Durante el período acordado, '
        'las personas y casillas compartidas autorizadas recibirán los correos del ejercicio.',
    ),
    'before_end': (
        'Tu campaña termina pronto',
        'Está por terminar el envío de correos de la simulación en {organizacion}. Después del último envío, '
        'el registro seguirá abierto durante {ventana_resultados} horas para incluir interacciones tardías. '
        'Al cerrar esa ventana, te enviaremos el informe de resultados.',
    ),
    'completed': (
        'Tu campaña terminó',
        'Terminó la simulación en {organizacion} y cerró el registro de resultados. '
        'Recibirás por separado el informe con los resultados generales y propuestas para seguir practicando.',
    ),
    'results': (
        'Informe de resultados',
        'Te adjuntamos el informe en PDF de la simulación en {organizacion}. Incluye los resultados agregados '
        'y recomendaciones para planificar la capacitación. Gracias por acompañar la actividad.',
    ),
}


def render(kind, fields):
    title, intro = TEMPLATES[kind]
    sender = fields.get('marca') or 'Hooklight'
    subject = f"{sender} · {title} · {fields['organizacion']}"
    paragraphs = [
        f"Hola, {fields['responsable']}:",
        intro.format_map(fields),
        f"Período autorizado: del {fields['fecha_inicio']} al {fields['fecha_fin']} (hora de Argentina).",
        'Durante el ejercicio, nadie debe cargar contraseñas, códigos de acceso ni otros datos reales.',
        f"Ante cualquier consulta o inquietud, escribinos a {fields['contacto']}.",
    ]
    signature = 'Equipo de Hooklight'
    academic = 'Proyecto académico de concientización en ciberseguridad.'
    text_body = '\n\n'.join([*paragraphs, signature + '\n' + academic])
    html = '<html lang="es"><body style="font-family:Arial,sans-serif;line-height:1.6;color:#273548">'
    if fields.get('marca'):
        html += f'<p><strong>{escape(sender)}</strong></p>'
    html += ''.join(f'<p>{escape(paragraph)}</p>' for paragraph in paragraphs)
    html += f'<p><strong>{signature}</strong><br><small>{academic}</small></p></body></html>'
    return {'subject': subject, 'text_body': text_body, 'html_body': html}
