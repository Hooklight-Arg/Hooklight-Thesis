"""Fixed institutional narration. Only the five documented fields are replaced."""
from html import escape
import re

TEMPLATES = {
 'started': (
  'Comenzó la simulación de {{organizacion}}',
  '''Estimado/a {{responsable}}:

La campaña de simulación autorizada por {{organizacion}} comenzó. Los correos simulados se enviarán conforme a la programación aprobada, dentro del período del {{fecha_inicio}} al {{fecha_fin}}.

La actividad tiene fines educativos y preventivos. No se solicitan credenciales reales ni datos bancarios.

Consultas: {{contacto}}.

Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.'''),
 'completed': (
  'Finalizó la simulación de {{organizacion}}',
  '''Estimado/a {{responsable}}:

La campaña de simulación autorizada por {{organizacion}} finalizó y sus resultados quedaron cerrados. El período autorizado fue del {{fecha_inicio}} al {{fecha_fin}}.

El informe de resultados se remite por separado, con información agregada y anonimizada.

Consultas: {{contacto}}.

Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.'''),
 'before_start': (
  'Inicio de la simulación de concientización autorizada por {{organizacion}}',
  '''Estimado/a {{responsable}}:

Por medio de la presente le informamos que la simulación controlada de phishing autorizada por {{organizacion}} dará comienzo conforme al detalle que se indica a continuación.

Período autorizado

- Inicio: {{fecha_inicio}}, a partir de las 07:00 h (hora de la República Argentina).
- Finalización: {{fecha_fin}}, hasta las 23:00 h.
- El registro de aperturas e interacciones continuará hasta setenta y dos (72) horas posteriores al último envío, momento en que se procederá al cierre de los resultados.

Durante dicho período, las personas y casillas comprendidas en la autorización recibirán correos simulados con fines exclusivamente educativos y preventivos. Se reitera que en ningún caso se solicitarán credenciales reales, códigos de autenticación, datos bancarios ni información ajena a la finalidad autorizada.

En caso de que la información consignada resulte correcta, no se requiere acción alguna de su parte: la actividad se ejecutará conforme a lo autorizado.

Si usted deseara suspender o posponer la simulación, podrá hacerlo con anterioridad a la fecha de inicio comunicándose a {{contacto}}.

Quedamos a su entera disposición ante cualquier consulta.

Atentamente,
Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.'''),
 'before_end': (
  'Próxima finalización de la simulación autorizada por {{organizacion}}',
  '''Estimado/a {{responsable}}:

Nos dirigimos a usted a fin de informarle que la simulación de concientización correspondiente a {{organizacion}} se encuentra próxima a su finalización.

- Finalización de los envíos: {{fecha_fin}}, a las 23:00 h (hora de la República Argentina).
- Durante las setenta y dos (72) horas posteriores al último envío se continuará registrando la actividad, a efectos de cerrar adecuadamente los resultados.

Una vez cerrados los resultados, le será remitido por este mismo medio el informe correspondiente, con las métricas de la simulación presentadas de forma agregada y anonimizada, sin atribución a personas individuales.

Ante cualquier consulta, podrá comunicarse a {{contacto}}.

Atentamente,
Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.'''),
 'results': (
  'Informe de resultados de la simulación autorizada por {{organizacion}}',
  '''Estimado/a {{responsable}}:

Por medio de la presente le hacemos llegar el informe de resultados correspondiente a la simulación de concientización realizada para {{organizacion}}, cuyo período autorizado comprendió del {{fecha_inicio}} al {{fecha_fin}}.

El informe contiene las métricas de la actividad (aperturas, clics e indicadores de concientización asociados), presentadas de forma agregada y anonimizada, de conformidad con lo oportunamente autorizado.

Se adjunta a la presente el informe en formato PDF.

Agradecemos la confianza depositada en Hooklight y quedamos a su disposición ante cualquier consulta relativa a los resultados.

Atentamente,
Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.''')
}


def render(kind, fields):
    def replace(template, html=False):
        return re.sub(r'{{(organizacion|responsable|fecha_inicio|fecha_fin|contacto)}}',
                      lambda match: escape(fields[match[1]]) if html else fields[match[1]], template)
    subject, body = TEMPLATES[kind]
    hours=int(fields.get('ventana_resultados',72))
    if hours!=72:body=body.replace('setenta y dos (72)',str(hours))
    # Escape data before adding fixed presentation markup. No tracking or remote assets.
    html = '<html lang="es"><body style="font-family:Arial,sans-serif;line-height:1.6;color:#273548">'
    for paragraph in body.split('\n\n'):
        presentation=paragraph.replace('{{organizacion}}','<strong>{{organizacion}}</strong>')
        if paragraph=='Período autorizado':presentation='<strong>'+paragraph+'</strong>'
        if kind=='results':presentation=presentation.replace('agregada y anonimizada','<strong>agregada y anonimizada</strong>')
        presentation=presentation.replace('Equipo de Hooklight — Proyecto académico de concientización en ciberseguridad.',
            '<strong>Equipo de Hooklight</strong> — <em>Proyecto académico de concientización en ciberseguridad.</em>')
        value=replace(presentation,html=True)
        if paragraph.startswith('- '):
            html += '<ul>'+''.join('<li>'+line[2:]+'</li>' for line in value.splitlines())+'</ul>'
        else:
            html += '<p>'+value.replace('\n','<br>')+'</p>'
    html += '</body></html>'
    return {'subject':replace(subject),'text_body':replace(body),'html_body':html}
