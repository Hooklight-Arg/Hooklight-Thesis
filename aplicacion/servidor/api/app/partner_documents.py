"""B4 · Documentos del Programa de Partners: Términos (página y PDF) y constancia de inscripción.

Reutiliza la plantilla de los documentos institucionales de Hooklight (pdf_documents.py): mismos
colores, encabezado, tablas de datos y pie. El texto de los Términos vive solo acá, así la página y
el PDF no se separan nunca.
"""
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .pdf_documents import LINE, MUTED, NAVY, ORANGE, _details_table

TERMS_VERSION = '2026-11-26'
ARGENTINA = ZoneInfo('America/Argentina/Buenos_Aires')

TERMS_LEAD = ('El presente documento establece las condiciones del vínculo entre Hooklight y la empresa que se '
              'incorpora como partner. Debe leerse antes de enviar la inscripción; al aceptarlo, la empresa declara '
              'conocerlo y aceptarlo en su totalidad.')

# (título, párrafos, destacado)
TERMS_SECTIONS = [
    ('1. Objeto', [
        'Regular la incorporación de la empresa al Programa de Partners de Hooklight, que la habilita a ofrecer y '
        'operar simulaciones controladas de phishing con fines de concientización (Simulator) a las organizaciones '
        'de su cartera, y a referir los demás productos de Hooklight.'], False),
    ('2. Productos y alcance', [
        'El partner opera Simulator para sus clientes desde su panel de partner, con las mismas reglas, controles y '
        'aprobaciones que aplica la plataforma. Guard, Verify y Academy los comercializa y opera Hooklight: el '
        'partner los refiere a sus clientes y percibe una comisión por las contrataciones que origine. El partner no '
        'instala, modifica ni revende la plataforma por fuera de lo previsto en este documento.'], False),
    ('3. Comisión', [
        'Por Simulator, que el partner opera para su cartera, el partner define el precio a sus clientes; su ganancia '
        'surge de ese margen y Hooklight no le abona comisión por esas ventas.',
        'Por Guard, Verify y Academy referidos por el partner, Hooklight abona una comisión del 20 % sobre el importe '
        'que efectivamente pague el cliente referido, ya sea en plan mensual o anual, de forma recurrente mientras se '
        'mantenga la contratación. La comisión se liquida mensualmente.'], True),
    ('4. Obligaciones del partner', [
        'El partner se compromete a utilizar la plataforma y la marca Hooklight solo dentro del alcance autorizado; a '
        'obtener de cada cliente, antes de cada simulación, la autorización institucional mediante el formulario de '
        'Hooklight; a no comprometer la seguridad ni la reputación de Hooklight ni de sus clientes; a mantener '
        'personales las cuentas de su equipo; y a tratar la información de sus clientes de manera confidencial y solo '
        'para la finalidad acordada.'], False),
    ('5. Límites éticos y de seguridad', [
        'Las simulaciones tienen fines exclusivamente educativos, preventivos y de concientización. En ningún caso se '
        'destinarán a obtener contraseñas reales, códigos de autenticación, datos bancarios, documentación personal o '
        'información confidencial ajena a la prueba, ni a instalar software, distribuir archivos maliciosos o '
        'comprometer dispositivos, cuentas o sistemas. Sus resultados no podrán emplearse con fines disciplinarios ni '
        'para exponer a las personas participantes.'], False),
    ('6. Protección de datos y confidencialidad', [
        'El tratamiento de datos personales se limita a lo necesario para la finalidad informada, se realiza de manera '
        'confidencial y se conserva solo durante el tiempo necesario. Los resultados se presentan de forma agregada o '
        'anonimizada por defecto. El partner accede únicamente a la información de las organizaciones de su '
        'cartera.'], False),
    ('7. Cuentas y acceso', [
        'La cuenta de administración del partner es personal. Se activa mediante un enlace de un solo uso enviado al '
        'correo declarado en la inscripción, con el que la persona responsable elige su contraseña. Desde el panel, la '
        'administración del partner puede sumar a su equipo. Hooklight puede suspender el acceso ante un '
        'incumplimiento de estos términos.'], False),
    ('8. Vigencia y baja', [
        'El vínculo rige desde la activación de la cuenta de administración del partner. Cualquiera de las partes '
        'puede darlo de baja mediante los canales de contacto indicados. La baja no afecta las comisiones ya '
        'devengadas; desde ese momento cesa el acceso al panel de partner.'], False),
    ('9. Contacto y consultas', [
        'Las dudas, cambios de datos, solicitudes de baja o incidentes vinculados con el programa pueden comunicarse a '
        'hooklightar@gmail.com o respondiendo cualquier correo de Hooklight.'], False),
    ('10. Marco normativo', [
        'El tratamiento de datos personales observa la Ley argentina N.º 25.326, su Decreto Reglamentario '
        'N.º 1558/2001, las disposiciones de la Agencia de Acceso a la Información Pública y cualquier otra normativa '
        'que resulte aplicable.'], False),
]


LEGACY_TERMS_SECTIONS = TERMS_SECTIONS
TERMS_SECTIONS = [
    ('1. Objeto', ['El Programa de Partners permite referir clientes a Hooklight o trabajar como Revendedor / MSSP. '
        'La inscripción identifica el tipo elegido y requiere la aprobación de Hooklight.'], False),
    ('2. Tipos y alcance', ['Referido: presenta clientes a Hooklight y accede a su ficha y al seguimiento de referidos. '
        'No opera clientes ni simulaciones desde la consola.',
        'Revendedor / MSSP: dispone de la consola para gestionar su cartera y las simulaciones autorizadas. '
        'Cada cliente debe autorizar sus actividades y sus datos permanecen separados.'], False),
    ('3. Comisión y consola', ['Referido: 30 % de comisión, sin costo de consola.',
        'Revendedor / MSSP: 50 % de comisión y consola por USD 19 / mes.',
        'El cliente paga el mismo precio de lista. La comisión es una relación interna entre Hooklight y el Partner; '
        'no agrega un cargo ni un descuento al precio del cliente. El código identifica la atribución de la contratación, '
        'sin otorgar acceso a los datos operativos del cliente ni generar un pago automático de comisiones.'], True),
    *LEGACY_TERMS_SECTIONS[3:6],
    ('7. Cuentas y acceso', ['La cuenta de administración del Partner es personal y se activa mediante un enlace de un solo uso enviado al correo declarado.',
        'El Referido accede a su ficha y a sus referidos. El Revendedor / MSSP puede sumar a su equipo operativo desde la consola. '
        'Hooklight puede suspender el acceso ante un incumplimiento de estos términos.'], False),
    *LEGACY_TERMS_SECTIONS[7:],
]


def terms_html_sections(version=TERMS_VERSION) -> str:
    """Secciones de los Términos para la página web (mismo texto que el PDF)."""
    parts = []
    for title, paragraphs, highlighted in (LEGACY_TERMS_SECTIONS if version == '2026-11-17' else TERMS_SECTIONS):
        body = ''.join(f'<p>{escape(text)}</p>' for text in paragraphs)
        css = ' class="commission"' if highlighted else ''
        parts.append(f'<section{css}><h2>{escape(title)}</h2>{body}</section>')
    return '\n    '.join(parts)


def _styles():
    styles = getSampleStyleSheet()
    return {
        'title': ParagraphStyle('PartnerTitle', parent=styles['Title'], fontName='Helvetica-Bold', fontSize=18,
                                leading=23, textColor=NAVY, alignment=TA_LEFT, spaceAfter=8),
        'lead': ParagraphStyle('PartnerLead', parent=styles['BodyText'], fontName='Helvetica', fontSize=10,
                               leading=15, textColor=MUTED, alignment=TA_LEFT, spaceAfter=10),
        'heading': ParagraphStyle('PartnerHeading', parent=styles['Heading2'], fontName='Helvetica-Bold',
                                  fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=10, spaceAfter=5,
                                  keepWithNext=True),
        'body': ParagraphStyle('PartnerBody', parent=styles['BodyText'], fontName='Helvetica', fontSize=9,
                               leading=13.5, textColor=colors.HexColor('#273548'), alignment=TA_JUSTIFY,
                               spaceAfter=5),
        'small': ParagraphStyle('PartnerSmall', parent=styles['BodyText'], fontName='Helvetica', fontSize=7.8,
                                leading=11, textColor=MUTED, alignment=TA_LEFT),
    }


def _document(buffer, title):
    return SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                             bottomMargin=22 * mm, title=title, author='Hooklight')


def _header(kind):
    header = Table([[
        Paragraph("HOOK<span color='#D95700'>LIGHT</span>",
                  ParagraphStyle('PartnerBrand', fontName='Helvetica-Bold', fontSize=17, textColor=NAVY)),
        Paragraph(kind, ParagraphStyle('PartnerType', fontName='Helvetica-Bold', fontSize=8.5, textColor=MUTED,
                                       alignment=TA_RIGHT)),
    ]], colWidths=[70 * mm, 100 * mm])
    header.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                ('LINEBELOW', (0, 0), (-1, -1), 1.5, ORANGE),
                                ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]))
    return header


def _footer(text):
    def draw(canvas, doc):
        canvas.saveState()
        width, _ = A4
        canvas.setStrokeColor(LINE)
        canvas.line(20 * mm, 15 * mm, width - 20 * mm, 15 * mm)
        canvas.setFont('Helvetica', 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 9 * mm, text)
        canvas.drawRightString(width - 20 * mm, 9 * mm, f'Página {doc.page}')
        canvas.restoreState()
    return draw


def _box(text, style, background='#FFF7F2', border=True):
    box = Table([[Paragraph(text, style)]], colWidths=[170 * mm])
    rules = [('BACKGROUND', (0, 0), (-1, -1), colors.HexColor(background)), ('LEFTPADDING', (0, 0), (-1, -1), 9),
             ('RIGHTPADDING', (0, 0), (-1, -1), 9), ('TOPPADDING', (0, 0), (-1, -1), 7),
             ('BOTTOMPADDING', (0, 0), (-1, -1), 7)]
    rules.append(('BOX', (0, 0), (-1, -1), 0.8, ORANGE) if border else ('LINEBEFORE', (0, 0), (0, -1), 2, NAVY))
    box.setStyle(TableStyle(rules))
    return box


def build_partner_terms(version=TERMS_VERSION) -> bytes:
    buffer = BytesIO()
    s = _styles()
    story = [_header('PROGRAMA DE PARTNERS'), Spacer(1, 7 * mm),
             Paragraph('Términos del Programa de Partners de Hooklight', s['title']),
             Paragraph(escape(TERMS_LEAD), s['lead']),
             Paragraph(f'Versión {version}', s['small'])]
    for title, paragraphs, highlighted in (LEGACY_TERMS_SECTIONS if version == '2026-11-17' else TERMS_SECTIONS):
        story.append(Paragraph(escape(title), s['heading']))
        if highlighted:
            story.append(_box('<br/><br/>'.join(escape(text) for text in paragraphs), s['body'],
                              background='#F8FAFC', border=False))
        else:
            story.extend(Paragraph(escape(text), s['body']) for text in paragraphs)
    _document(buffer, 'Términos del Programa de Partners - Hooklight').build(
        story, onFirstPage=_footer('Hooklight - Términos del Programa de Partners'),
        onLaterPages=_footer('Hooklight - Términos del Programa de Partners'))
    return buffer.getvalue()


def receipt_filename(enrollment_id) -> str:
    return f'constancia_inscripcion_partner_{str(enrollment_id)[:8]}.pdf'


def receipt_conditions(application, version):
    prefix = f'Términos del Programa de Partners de Hooklight, versión {escape(version or TERMS_VERSION)}. '
    if version == '2026-11-17' or not application.get('partner_type'):
        return prefix + ('Simulator: el partner define el precio a sus clientes y gana por margen, sin comisión de Hooklight. '
            'Guard, Verify y Academy referidos: comisión del 20 % sobre lo que pague el cliente, en plan mensual o '
            'anual, recurrente mientras dure la contratación y liquidada mensualmente.')
    kind = application['partner_type']
    return prefix + ('Referido: 30 % de comisión, sin costo de consola. ' if kind == 'referred' else
        'Revendedor / MSSP: 50 % de comisión y consola por USD 19 / mes. ') + (
        'El cliente paga el precio de lista. La comisión es interna entre Hooklight y el Partner. '
        'La atribución no otorga acceso operativo a los datos del cliente ni genera pagos automáticos.')


def build_enrollment_receipt(application: dict, enrollment_id, submitted_at: datetime, terms_version: str) -> bytes:
    buffer = BytesIO()
    s = _styles()
    identifier = str(enrollment_id)
    when = submitted_at.astimezone(ARGENTINA).strftime('%d/%m/%Y - %H:%M')
    value = ParagraphStyle('PartnerMetadataValue', parent=s['body'], alignment=TA_LEFT, spaceAfter=0)
    metadata = Table([
        [Paragraph('IDENTIFICADOR', s['small']), Paragraph(escape(identifier), ParagraphStyle('PartnerId', parent=value, fontSize=8)),
         Paragraph('FECHA Y HORA', s['small']), Paragraph(when, value)],
        [Paragraph('ESTADO', s['small']), Paragraph('Inscripción recibida, pendiente de revisión', value),
         Paragraph('ORIGEN', s['small']), Paragraph('Formulario de inscripción de partners', value)],
    ], colWidths=[28 * mm, 70 * mm, 25 * mm, 47 * mm])
    metadata.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
                                  ('GRID', (0, 0), (-1, -1), 0.5, LINE), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                  ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                                  ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    cuit = application.get('cuit')
    cuit = f'{cuit[:2]}-{cuit[2:10]}-{cuit[10:]}' if cuit and len(cuit) == 11 else (cuit or 'No informado')
    place = ', '.join(v for v in (application.get('locality'), application.get('department'),
                                  application.get('province'), application.get('country')) if v)
    story = [
        _header('CONSTANCIA DE INSCRIPCIÓN'), Spacer(1, 5 * mm),
        Paragraph('Constancia de inscripción al Programa de Partners', s['title']), metadata,
        Paragraph('1. EMPRESA', s['heading']),
        _details_table([['Razón social', application.get('legal_name') or ''], ['CUIT', cuit],
                        ['Rubro', application.get('industry') or 'No informado'],
                        ['Sitio web', application.get('website') or 'No informado'], ['Ubicación', place]],
                       s['body'], s['small']),
        Paragraph('2. RESPONSABLE DE LA CUENTA', s['heading']),
        _details_table([['Nombre y apellido', application.get('contact_name') or ''],
                        ['Cargo o función', application.get('contact_role') or ''],
                        ['Correo (será su usuario)', application.get('contact_email') or ''],
                        ['Teléfono', application.get('contact_phone') or 'No informado']], s['body'], s['small']),
        Paragraph('3. CONDICIONES ACEPTADAS', s['heading']),
        Paragraph(receipt_conditions(application, terms_version), s['body']),
        Paragraph('4. DECLARACIÓN REGISTRADA', s['heading']),
        Paragraph('La persona responsable declaró haber abierto y leído los Términos del Programa de Partners, '
                  'aceptarlos en su totalidad y contar con facultades suficientes para representar a la empresa en '
                  'esta inscripción.', s['body']),
        Spacer(1, 4 * mm),
        _box('Esta constancia acredita la recepción de la inscripción; no implica su aprobación. Hooklight la revisa '
             'y, si la aprueba, envía al correo de la persona responsable un enlace de un solo uso para activar la '
             'cuenta y elegir la contraseña.',
             ParagraphStyle('PartnerNotice', parent=s['body'], fontName='Helvetica-Bold',
                            textColor=colors.HexColor('#7A3210'), alignment=TA_LEFT, spaceAfter=0)),
    ]
    _document(buffer, f'Constancia de inscripción {identifier}').build(
        story, onFirstPage=_footer(f'Constancia {identifier}'), onLaterPages=_footer(f'Constancia {identifier}'))
    return buffer.getvalue()
