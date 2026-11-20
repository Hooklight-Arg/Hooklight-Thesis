"""Printable individual campaign report, based on the institutional design."""

from collections import Counter
from io import BytesIO
from statistics import median
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf_documents import LINE, MUTED, NAVY, ORANGE

TZ = ZoneInfo('America/Argentina/Buenos_Aires')
BLUE = colors.HexColor('#2453A4')
TEAL = colors.HexColor('#086E61')
PAPER = colors.HexColor('#F4F7FB')
WIDTH = 507
FOOTER = 'Uso exclusivamente preventivo y formativo, según los términos aceptados por la organización. No reenviar.'
BODY = ParagraphStyle('individual-body', fontName='Helvetica', fontSize=9, leading=12, textColor=NAVY)
SMALL = ParagraphStyle('individual-small', parent=BODY, fontSize=8, leading=10)
TITLE = ParagraphStyle('individual-title', parent=BODY, fontName='Helvetica-Bold', fontSize=23, leading=27)
HEADING = ParagraphStyle('individual-heading', parent=BODY, fontName='Helvetica-Bold', fontSize=11, leading=14,
                         spaceBefore=9, spaceAfter=4, keepWithNext=True)
CELL_HEAD = ParagraphStyle('individual-cell-head', parent=SMALL, textColor=colors.white, fontName='Helvetica-Bold')
TABLE_HEADING = ParagraphStyle('individual-table-heading', parent=HEADING, keepWithNext=False)

PRACTICE = {
    'urgency': ('pausa-ante-urgencia', 'Hacé una pausa cuando el correo apure una decisión.'),
    'domain': ('verificar-remitente', 'Comprobá el dominio del remitente antes de responder.'),
    'sender': ('verificar-remitente', 'Comprobá quién escribió por un canal que ya conozcas.'),
    'link': ('verificar-enlaces', 'Ingresá desde el sitio habitual o la aplicación conocida.'),
    'credentials': ('proteger-datos', 'Evitá compartir claves o códigos de acceso por un pedido recibido.'),
    'attachment': ('adjuntos-seguros', 'Confirmá por otro canal antes de abrir un archivo inesperado.'),
}
ORIGIN = {'declared': 'Declarada', 'deduced': 'Deducida', 'internal': 'Interna',
          'declarada': 'Declarada', 'deducida': 'Deducida'}
DIFFICULTY = {'baja': 'Baja', 'media': 'Media', 'alta': 'Alta'}


def _p(text, style=BODY):
    return Paragraph(escape(str(text or '')), style)


def _date(value, *, time=True):
    if not value:
        return 'Sin registro'
    return value.astimezone(TZ).strftime('%d/%m/%Y %H:%M' if time else '%d/%m/%Y')


def _duration(seconds):
    if seconds is None:
        return 'Sin datos'
    if seconds < 60:
        return f'{round(seconds)} s'
    if seconds < 3600:
        return f'{round(seconds / 60)} min'
    hours, remainder = divmod(round(seconds / 60), 60)
    return f'{hours} h {remainder:02} min'


def _percent(value):
    return 'Sin datos' if value is None else f'{value:.1f}'.rstrip('0').rstrip('.').replace('.', ',') + ' %'


def _table(headers, rows, widths, *, compact=False):
    style = ParagraphStyle('individual-compact', parent=SMALL, fontSize=7.5, leading=8.5) if compact else SMALL
    padding = 1.5 if compact else 5
    cells = [[_p(value, CELL_HEAD) for value in headers]]
    cells.extend([_p(value, style) for value in row] for row in rows)
    table = Table(cells, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [PAPER, colors.white]),
        ('LINEBELOW', (0, 1), (-1, -1), 0.35, LINE),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), padding),
        ('BOTTOMPADDING', (0, 0), (-1, -1), padding),
    ]))
    return table


def _summary(received, opened, clicked, delay, area_median):
    entries = [('Correos recibidos', received), ('Abrió', opened), ('Hizo clic', clicked),
               ('Tiempo hasta el clic', _duration(delay))]
    heading = ParagraphStyle('individual-kpi-head', parent=SMALL, alignment=TA_CENTER)
    value = ParagraphStyle('individual-kpi-value', parent=heading, fontName='Helvetica-Bold', fontSize=17, leading=20)
    table = Table([[_p(label, heading) for label, _ in entries], [_p(str(number), value) for _, number in entries],
                   ['', '', '', _p('Mediana del área ' + _duration(area_median), heading) if area_median is not None else '']],
                  colWidths=[WIDTH / 4] * 4)
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), PAPER),
                               ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    return table


def _comparison(person_rate, area_rate, total_rate):
    bars = [('Persona', person_rate), ('Organización', total_rate)]
    if area_rate is not None:
        bars.insert(1, ('Su área', area_rate))
    graph = Drawing(240, 75)
    for index, (label, value) in enumerate(bars):
        y = 61 - index * 19
        graph.add(String(0, y, label, fillColor=NAVY, fontName='Helvetica', fontSize=8))
        graph.add(Rect(70, y - 1, 110, 8, fillColor=PAPER, strokeColor=None))
        if value:
            graph.add(Rect(70, y - 1, 1.1 * value, 8, fillColor=ORANGE if index == 0 else BLUE, strokeColor=None))
        graph.add(String(186, y, _percent(value), fillColor=NAVY, fontName='Helvetica', fontSize=8))
    return graph


def _evolution(history):
    graph = Drawing(240, 75)
    graph.add(Line(16, 15, 232, 15, strokeColor=LINE))
    positions = []
    for index, point in enumerate(history):
        x = 22 + index * 200 / (len(history) - 1)
        value = point['clicks'] / point['received']
        positions.append((x, 17 + 38 * value))
        graph.add(String(x, 3, point['end_date'].astimezone(TZ).strftime('%d/%m/%y'), textAnchor='middle',
                         fillColor=MUTED, fontName='Helvetica', fontSize=7))
        graph.add(String(x, 27 + 38 * value, f"{point['clicks']}/{point['received']}", textAnchor='middle',
                         fillColor=NAVY, fontName='Helvetica', fontSize=8))
    for (x, y), (next_x, next_y) in zip(positions, positions[1:]):
        graph.add(Line(x, y, next_x, next_y, strokeColor=ORANGE, strokeWidth=1.7))
    for x, y in positions:
        graph.add(Circle(x, y, 3.3, fillColor=ORANGE, strokeColor=None))
    return graph


def _timeline(index, email):
    graph = Drawing(WIDTH, 29)
    graph.add(String(0, 15, f'Correo {index}', fillColor=NAVY, fontName='Helvetica-Bold', fontSize=8))
    graph.add(Line(68, 16, 373, 16, strokeColor=LINE, strokeWidth=1.5))
    for x, label, key, color in ((69, 'Recibió', 'sent_at', BLUE),
                                  (221, 'Abrió', 'opened_at', TEAL),
                                  (373, 'Hizo clic', 'clicked_at', ORANGE)):
        value = email[key]
        graph.add(Circle(x, 16, 3, strokeColor=color, fillColor=color if value else colors.white))
        graph.add(String(x + 8, 19, label, fontName='Helvetica', fontSize=8, fillColor=NAVY))
        graph.add(String(x + 8, 6, _date(value), fontName='Helvetica', fontSize=7.7, fillColor=MUTED))
    return graph


def _practice_rows(emails):
    from .academy_service import LESSONS

    lessons = {lesson['slug']: lesson for lesson in LESSONS}
    observed = Counter(category for email in emails for category in email['categories'])
    clicked = Counter(category for email in emails if email['clicked_at'] for category in email['categories'])
    rows = []
    used = set()
    ranked = sorted(PRACTICE, key=lambda key: (not clicked[key], not observed[key]))
    for key in ranked:
        lesson_id, advice = PRACTICE[key]
        if lesson_id in used:
            continue
        used.add(lesson_id)
        lesson = lessons[lesson_id]
        if clicked[key]:
            priority, reason = 'Alta', 'Se registró un clic en un correo con esta señal.'
        elif observed[key]:
            priority, reason = 'Bien', 'No se registraron clics en los correos con esta señal.'
        else:
            priority, reason = 'Media', 'Práctica preventiva para la próxima campaña.'
        rows.append((priority, advice, reason, f"Academy · {lesson['title']} ({lesson['duration_minutes']} min)"))
        if len(rows) == 3:
            break
    return rows


def render(campaign, person, emails, history, *, total_rate, area_rate, area_median, reason, reference,
           actor, generated_at, brand=None):
    stream = BytesIO()
    recorded_opens = sum(bool(email['opened_at']) for email in emails)
    clicks = sum(bool(email['clicked_at']) for email in emails)
    delays = [email['delay'] for email in emails if email['delay'] is not None]
    received = len(emails)
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=38, rightMargin=38, topMargin=32, bottomMargin=37,
                            title=f"Informe individual · {person['name']}", author='Hooklight')

    def footer(canvas, document):
        canvas.setStrokeColor(LINE)
        canvas.line(44, 30, 551, 30)
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(44, 19, FOOTER)
        canvas.drawRightString(551, 19, str(document.page))

    brand_name = brand['name'] + ' vía Hooklight' if brand else 'Hooklight'
    headline = Table([
        [_p('Informe individual · Confidencial', SMALL), _p(brand_name, SMALL)],
        [_p(person['name'], TITLE), _p(campaign['organization'])],
        [_p(' · '.join(filter(None, (person['area'], person['role'], person['site'])))),
         _p(campaign['name'], SMALL)],
        [_p(person['email'], SMALL), _p(f"{_date(campaign['start_date'], time=False)} al {_date(campaign['end_date'], time=False)}", SMALL)],
    ], colWidths=[300, 207])
    headline.setStyle(TableStyle([('LINEBELOW', (0, -1), (-1, -1), 1.5, ORANGE),
                                   ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    statement = (f'Se registró un clic en 1 de {received} correos.' if clicks == 1
                 else f'Se registraron clics en {clicks} de {received} correos.' if clicks
                 else 'No se registraron clics en los correos recibidos.')
    story = [headline, Spacer(1, 8),
             _p(f'Pedido · {reason}', SMALL), _p(f'Referencia · {reference}', SMALL),
             _p(f'Generado por {actor} · {_date(generated_at)} (hora de Argentina)', SMALL),
             _p('En resumen', HEADING),
             _summary(received, recorded_opens, clicks, median(delays) if delays else None, area_median),
             _p(statement + ' No se capturó ningún dato ingresado por la persona.'),
             _p('Porcentaje de los correos que recibieron un clic', HEADING)]
    comparison = _comparison(100 * clicks / received if received else None, area_rate, total_rate)
    if history and received:
        progression = _evolution([*history, {'end_date': campaign['end_date'], 'received': received, 'clicks': clicks}])
        story.append(Table([[comparison, [_p('Evolución · clics sobre correos recibidos', SMALL), progression]]],
                           colWidths=[252, 255]))
    else:
        story.append(comparison)
    compact = received > 8
    if not compact:
        story.append(_p('Línea de tiempo · hora de Argentina', HEADING))
        story.extend(_timeline(index, email) for index, email in enumerate(emails, 1))
    rows = []
    for index, email in enumerate(emails, 1):
        origin = ORIGIN.get(email['origin'], 'Origen sin registro')
        difficulty = DIFFICULTY.get(campaign['difficulty'], 'Sin registro')
        signals = ' / '.join(email['signals']) or 'Sin señales registradas'
        action = ' · '.join(filter(None, (
            f"Abrió {_date(email['opened_at'])}" if email['opened_at'] else '',
            f"Hizo clic {_date(email['clicked_at'])}" if email['clicked_at'] else '',
        ))) or 'Sin aperturas ni clics registrados'
        row = (
            f"{index}. {email['subject'] or 'Asunto sin registro'} · {email['brand'] or 'Marca sin registro'} ({origin})",
            f"{email['kind'] or 'Tipo sin registro'} · Dificultad {difficulty} · {signals}",
            action,
        )
        if compact:
            row = (*row[:2], f"{_date(email['sent_at'])} / {_date(email['opened_at'])} / {_date(email['clicked_at'])}")
        rows.append(row)
    heading = 'Correo por correo y línea de tiempo · hora de Argentina' if compact else 'Correo por correo'
    timeline = 'Recibió / Abrió / Hizo clic' if compact else 'Qué hizo'
    story.extend([CondPageBreak(48), _p(heading, TABLE_HEADING), _table(('Correo y marca', 'Tipo y señales', timeline), rows,
                                               [165, 164, 178] if compact else [175, 194, 138], compact=compact),
                  _p('Qué le conviene practicar', HEADING),
                  _table(('Prioridad', 'Qué reforzar', 'Por qué', 'Práctica sugerida'), _practice_rows(emails), [55, 151, 156, 145])])
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
