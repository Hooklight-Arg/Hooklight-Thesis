from io import BytesIO
from datetime import datetime
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import IntakeSubmissionRequest
from .institutional_terms import INDIVIDUAL_DETAIL_CLAUSE, TERMS_VERSION


NAVY = colors.HexColor("#1E293B")
ORANGE = colors.HexColor("#D95700")
MUTED = colors.HexColor("#475467")
LINE = colors.HexColor("#CBD5E1")


def build_authority_results_pdf(organization_name, start, end, closed_at, summary):
    """Public institutional projection: whitelist aggregates, never recipient rows."""
    from .client_report import build_client_report_html, render_client_report_pdf
    return render_client_report_pdf(build_client_report_html(organization_name, start, end, closed_at, summary))


def _uses_organization_domain(email: str, domains: list[str]) -> bool:
    email_domain = str(email).strip().lower().rsplit("@", 1)[-1]
    return any(email_domain == domain or email_domain.endswith(f".{domain}") for domain in domains)


def _recipient_origin_breakdown(payload: IntakeSubmissionRequest) -> str:
    def counts(items) -> tuple[int, int]:
        corporate = 0 if payload.email_setup_type == "external_service" else sum(
            _uses_organization_domain(item.email, payload.organization_domains) for item in items
        )
        return corporate, len(items) - corporate

    parts: list[str] = []
    if payload.participants:
        corporate, external = counts(payload.participants)
        parts.append(f"Personales: {corporate} de dominio propio y {external} externas")
    if payload.shared_mailboxes:
        corporate, external = counts(payload.shared_mailboxes)
        parts.append(f"Compartidas: {corporate} de dominio propio y {external} externas")
    return ". ".join(parts)


def build_information_document() -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=22 * mm,
        title="Documento informativo previo - Hooklight",
        author="Hooklight",
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("InformationTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=19, leading=24, textColor=NAVY, alignment=TA_LEFT, spaceAfter=7)
    lead = ParagraphStyle("InformationLead", parent=styles["BodyText"], fontName="Helvetica", fontSize=10, leading=15, textColor=MUTED, alignment=TA_LEFT, spaceAfter=12)
    heading = ParagraphStyle("InformationHeading", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=11, spaceAfter=5, keepWithNext=True)
    body = ParagraphStyle("InformationBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=9, leading=13.5, textColor=colors.HexColor("#273548"), alignment=TA_JUSTIFY, spaceAfter=5)
    contact = ParagraphStyle("InformationContact", parent=body, fontName="Helvetica-Bold", alignment=TA_LEFT, textColor=colors.HexColor("#7A3210"))

    def footer(canvas, doc):
        canvas.saveState()
        width, _ = A4
        canvas.setStrokeColor(LINE)
        canvas.line(20 * mm, 15 * mm, width - 20 * mm, 15 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 9 * mm, "Hooklight - Documento informativo institucional")
        canvas.drawRightString(width - 20 * mm, 9 * mm, f"Página {doc.page}")
        canvas.restoreState()

    header = Table(
        [[
            Paragraph("HOOK<span color='#D95700'>LIGHT</span>", ParagraphStyle("InformationBrand", fontName="Helvetica-Bold", fontSize=17, textColor=NAVY)),
            Paragraph("INFORMACIÓN PREVIA A LA AUTORIZACIÓN", ParagraphStyle("InformationType", fontName="Helvetica-Bold", fontSize=8.5, textColor=MUTED, alignment=TA_RIGHT)),
        ]],
        colWidths=[70 * mm, 100 * mm],
    )
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 1.5, ORANGE), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))

    sections = [
        ("1. Objeto y finalidad de la actividad", [
            "Hooklight propone una simulación controlada de phishing con fines exclusivamente educativos, preventivos y de concientización en ciberseguridad. La actividad busca identificar patrones generales de interacción y aportar información útil para acciones de capacitación y mejora institucional.",
            "Los resultados no deberán emplearse con fines disciplinarios, persecutorios, discriminatorios ni para exponer públicamente a las personas participantes.",
        ]),
        ("2. Metodología", [
            "Las personas autorizadas y las casillas compartidas declaradas podrán recibir uno o más correos simulados. Podrán registrarse el envío, la entrega, la apertura, el acceso a un enlace de prueba y el rebote. Cuando se produzca un clic, se mostrará contenido educativo y no una captura de credenciales reales.",
        ]),
        ("3. Información que será tratada", [
            "Para cuentas individuales podrán tratarse nombre y apellido, correo, área, rol o puesto, rango de edad y, cuando sea informado, sede o localidad. Se registra el rango de edad de las personas incluidas con finalidad exclusivamente estadística y agregada; no se asocia a la persona en los resultados. Para casillas compartidas se tratarán su nombre o función, dirección, área, cantidad aproximada de usuarios y sede. También podrán registrarse datos técnicos mínimos vinculados con los eventos autorizados y su fecha y hora.",
            "Las interacciones de una casilla compartida se informarán por dirección y no se atribuirán a una persona concreta.",
            "No se requiere DNI, domicilio particular, información médica, datos financieros ni ninguna categoría ajena a la finalidad indicada.",
        ]),
        ("4. Límites éticos y de seguridad", [
            "Hooklight no solicitará contraseñas reales, códigos de autenticación, datos bancarios, documentación personal ni información confidencial ajena a la prueba. No instalará software, no distribuirá archivos maliciosos y no ejecutará acciones destinadas a comprometer dispositivos, cuentas o sistemas.",
            "Las marcas, plataformas y sistemas declarados solo podrán utilizarse como contexto autorizado dentro del alcance consentido.",
        ]),
        ("5. Confidencialidad y presentación de resultados", [
            "La información será tratada de forma confidencial y limitada a la finalidad informada. Los informes institucionales presentan resultados agregados.",
            INDIVIDUAL_DETAIL_CLAUSE,
        ]),
        ("6. Responsabilidades de la autoridad firmante", [
            "La persona firmante declara actuar en representación de la organización, contar con atribuciones suficientes y estar facultada para proporcionar los datos de las personas y casillas incluidas. También declara que los datos son correctos, pertinentes y limitados a lo necesario.",
        ]),
        ("7. Período autorizado", [
            "La autoridad deberá elegir en el formulario una fecha de inicio y una fecha de finalización. Ambas quedarán incorporadas al instrumento de autorización y a la constancia emitida.",
            "Los envíos podrán comenzar a partir de las 07:00 de la fecha de inicio y deberán finalizar, como máximo, a las 23:00 de la fecha final, horario de Argentina. No podrán efectuarse envíos fuera de ese período. Las aperturas y los clics podrán registrarse las 24 horas mientras permanezca abierto el período de resultados.",
        ]),
        ("8. Cierre, reporte y alternativas posteriores", [
            "El seguimiento permanecerá abierto hasta 72 horas después del último correo enviado para registrar aperturas y clics tardíos. Recién entonces se cerrarán los resultados y Hooklight preparará un reporte PDF con resultados generales, principales riesgos, recomendaciones y próximos pasos para la autoridad responsable.",
            "El mensaje de cierre podrá invitar a una reunión y ofrecer capacitación, una nueva campaña comparativa, reportes periódicos o el detector defensivo para Gmail. Durante una simulación activa de Simulator, Guard queda en pausa. La extensión defensiva no se instalará ni habilitará durante la simulación para no advertir a las personas ni alterar la medición. Su primera activación requerirá explicación, acuerdo y contratación expresa de la autoridad.",
        ]),
        ("9. Contacto y consultas", [
            "La autoridad podrá comunicar dudas, errores, cambios de alcance, solicitudes de retiro o incidentes vinculados con la actividad mediante el correo hooklightar@gmail.com o por el mismo canal oficial de WhatsApp desde el cual recibió la invitación.",
        ]),
        ("10. Retiro de la autorización", [
            "La organización podrá retirar la autorización antes del inicio mediante los canales de contacto indicados. El retiro impedirá nuevos envíos dentro de la actividad retirada.",
        ]),
        ("11. Marco normativo", [
            "El tratamiento de datos personales deberá observar la Ley argentina Nro. 25.326, su Decreto Reglamentario Nro. 1558/2001, las disposiciones de la Agencia de Acceso a la Información Pública y la normativa que resulte aplicable.",
        ]),
    ]

    story = [header, Spacer(1, 7 * mm), Paragraph("Condiciones de la simulación controlada de phishing", title), Paragraph("Este documento explica la naturaleza, el alcance y las condiciones de la actividad antes de que la autoridad institucional complete y firme la autorización de Hooklight.", lead)]
    story.append(Paragraph(f"Versión {TERMS_VERSION}", lead))
    for section_title, paragraphs in sections:
        section_items = [Paragraph(section_title, heading)]
        section_items.extend(Paragraph(text, contact if section_title.startswith("9.") else body) for text in paragraphs)
        if section_title.startswith("5."):
            story.append(KeepTogether(section_items))
        else:
            story.extend(section_items)

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def build_authorization_receipt(payload: IntakeSubmissionRequest, submission_id: str, *, include_roster: bool = True) -> bytes:
    buffer = BytesIO()
    issued_at = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires"))
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=22 * mm, title=f"Constancia de autorización {submission_id}", author="Hooklight")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("ReceiptTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, leading=23, textColor=NAVY, alignment=TA_LEFT, spaceAfter=10)
    heading = ParagraphStyle("ReceiptHeading", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10, leading=14, textColor=NAVY, spaceBefore=9, spaceAfter=5, keepWithNext=True)
    body = ParagraphStyle("ReceiptBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=8.8, leading=13, textColor=colors.HexColor("#273548"), alignment=TA_JUSTIFY)
    small = ParagraphStyle("ReceiptSmall", parent=body, fontSize=7.8, leading=11, textColor=MUTED, alignment=TA_LEFT)
    metadata_value = ParagraphStyle("ReceiptMetadataValue", parent=body, alignment=TA_LEFT)
    table_header = ParagraphStyle("ReceiptTableHeader", parent=small, fontName="Helvetica-Bold", textColor=colors.white)

    def footer(canvas, doc):
        canvas.saveState()
        width, _ = A4
        canvas.setStrokeColor(LINE)
        canvas.line(18 * mm, 15 * mm, width - 18 * mm, 15 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 9 * mm, f"Constancia {submission_id}")
        canvas.drawRightString(width - 18 * mm, 9 * mm, f"Página {doc.page}")
        canvas.restoreState()

    story = []
    header = Table([[Paragraph("HOOK<span color='#D95700'>LIGHT</span>", ParagraphStyle("ReceiptBrand", fontName="Helvetica-Bold", fontSize=17, textColor=NAVY)), Paragraph("CONSTANCIA DE AUTORIZACIÓN INSTITUCIONAL", ParagraphStyle("ReceiptType", fontName="Helvetica-Bold", fontSize=8.5, textColor=MUTED, alignment=TA_RIGHT))]], colWidths=[75 * mm, 93 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 1.5, ORANGE), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.extend([header, Spacer(1, 5 * mm), Paragraph("Constancia de autorización institucional", title)])

    metadata = Table([
        [Paragraph("IDENTIFICADOR", small), Paragraph(escape(submission_id), metadata_value), Paragraph("FECHA Y HORA", small), Paragraph(issued_at.strftime("%d/%m/%Y - %H:%M"), metadata_value)],
        [Paragraph("ESTADO", small), Paragraph("Autorización institucional recibida", metadata_value), Paragraph("ORIGEN", small), Paragraph("Formulario institucional Hooklight", metadata_value)],
    ], colWidths=[32 * mm, 60 * mm, 27 * mm, 49 * mm])
    metadata.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")), ("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(metadata)
    if payload.institutional_terms_version:
        story.append(Paragraph(f"Documento Informativo Previo aceptado · Versión {escape(payload.institutional_terms_version)}", small))
    story.append(Paragraph("1. ORGANIZACIÓN", heading))

    email_setup_labels = {
        "corporate_domain": "Dominio propio",
        "external_service": "Gmail, Outlook u otro servicio",
        "mixed": "Dominio propio y cuentas externas",
    }
    recipient_labels = {
        "individual": "Cuentas personales",
        "shared": "Cuentas compartidas",
        "mixed": "Cuentas personales y compartidas",
    }
    domains = ", ".join(f"@{domain}" for domain in payload.organization_domains) or "No utiliza dominio propio"
    organization_rows = [
        ["Razón o denominación", payload.organization_name], ["CUIT", payload.organization_cuit or "No informado"], ["Rubro declarado", payload.organization_sector],
        ["Origen de las direcciones", email_setup_labels[payload.email_setup_type]], ["Dominios propios", domains],
        ["Forma de uso", recipient_labels[payload.recipient_mode]], ["Desglose", _recipient_origin_breakdown(payload)],
        ["Ubicación", f"{payload.organization_department or ''}, {payload.organization_province or ''}, {payload.organization_country}".strip(", ")],
    ]
    if payload.sites:
        organization_rows=[row for row in organization_rows if row[0]!='Ubicación']
    story.append(_details_table(organization_rows, body, small))
    site_names={s.id:s.name for s in payload.sites}
    if payload.sites:
        story.append(Paragraph('Sedes de trabajo declaradas', heading))
        story.append(_details_table([[s.name, ' → '.join(v or 'Sin informar' for v in [s.country,s.province,s.department,s.locality])] for s in payload.sites],body,small))
    story.append(Paragraph("2. AUTORIDAD FIRMANTE", heading))
    story.append(_details_table([["Nombre y apellido", payload.contact_name], ["Cargo o función", payload.contact_role], ["Correo institucional", payload.contact_email], ["Teléfono", payload.contact_phone or "No informado"]], body, small))
    story.append(Paragraph("3. PERÍODO AUTORIZADO", heading))
    story.append(_details_table([
        ["Primer envío permitido", f"{payload.allowed_start_date.strftime('%d/%m/%Y')} a las 07:00 (Argentina)"],
        ["Último envío permitido", f"{payload.allowed_end_date.strftime('%d/%m/%Y')} a las 23:00 (Argentina)"],
        ["Cierre de resultados", "72 horas después del último correo; tracking activo las 24 horas hasta ese momento"],
    ], body, small))
    story.append(Paragraph("4. ALCANCE DECLARADO", heading))
    systems = ", ".join(system.name for system in payload.systems)
    story.extend([Paragraph(f"<b>Marcas, aplicaciones y sistemas autorizados:</b> {escape(systems)}", body), Spacer(1, 2 * mm), Paragraph(f"<b>Finalidad específica:</b> {escape(payload.campaign_goal or 'No se indicó una finalidad adicional.')}", body)])
    section_number = 5
    if include_roster and payload.participants:
        story.append(Paragraph(f"{section_number}. PERSONAS INCLUIDAS", heading))
        participant_rows = [["Nombre y apellido", "Correo", "Área", "Rol o puesto", "Rango de edad", "Sede"]]
        participant_rows.extend([[f"{p.first_name} {p.last_name}", p.email, p.area, p.role, str(p.age), site_names.get(p.site_id,p.location or 'Sin informar')] for p in payload.participants])
        participant_cells = [[Paragraph(escape(str(value)), table_header if row_index == 0 else small) for value in row] for row_index, row in enumerate(participant_rows)]
        participant_table = Table(participant_cells, repeatRows=1, colWidths=[34 * mm, 47 * mm, 25 * mm, 25 * mm, 20 * mm, 17 * mm])
        participant_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("GRID", (0, 0), (-1, -1), 0.45, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(participant_table)
        section_number += 1
    if include_roster and payload.shared_mailboxes:
        story.append(Paragraph(f"{section_number}. CUENTAS COMPARTIDAS", heading))
        story.append(Paragraph("Las métricas de estas direcciones se presentarán por casilla y sin atribución individual.", body))
        usage_scope_labels = {"single_area": "Un equipo o sector", "multiple_areas": "Varios sectores", "organization": "Toda la organización"}
        mailbox_rows = [["Nombre o función", "Correo", "Alcance", "Sector/es", "Usuarios", "Sede"]]
        mailbox_rows.extend([[m.label, m.email, usage_scope_labels[m.usage_scope], m.area, str(m.estimated_users), site_names.get(m.site_id,m.location or 'Sin informar')] for m in payload.shared_mailboxes])
        mailbox_cells = [[Paragraph(escape(str(value)), table_header if row_index == 0 else small) for value in row] for row_index, row in enumerate(mailbox_rows)]
        mailbox_table = Table(mailbox_cells, repeatRows=1, colWidths=[28 * mm, 43 * mm, 27 * mm, 27 * mm, 20 * mm, 23 * mm])
        mailbox_table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("GRID", (0, 0), (-1, -1), 0.45, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(mailbox_table)
        section_number += 1
    story.append(Paragraph(f"{section_number}. DECLARACIÓN REGISTRADA", heading))
    declaration = "La autoridad firmante declaró haber abierto y comprendido el Documento Informativo Previo, contar con facultades suficientes para actuar en nombre de la organización y prestar su consentimiento libre, previo, expreso e informado sobre las personas y casillas compartidas incluidas, exclusivamente dentro del período indicado."
    story.append(Paragraph(declaration, body))
    if getattr(payload, 'participants_informed', False):
        story.append(Paragraph('Declaró también que las políticas internas o el aviso de privacidad de la organización informan a sus integrantes que sus datos de contacto laborales pueden utilizarse en actividades de capacitación y concientización en seguridad de la información, que pueden incluir ejercicios prácticos.', body))
    withdrawal = Table([[Paragraph("<b>Derecho a retirar la autorización</b><br/>Esta autorización puede retirarse antes de la fecha de inicio a través del canal de contacto informado.", body)]], colWidths=[168 * mm])
    withdrawal.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7F2")), ("LINEBEFORE", (0, 0), (0, -1), 2, ORANGE), ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    story.extend([withdrawal, Spacer(1, 9)])
    notice = Table([[Paragraph("Esta constancia acredita la recepción de la autorización institucional y el período elegido. No podrán efectuarse envíos antes de las 07:00 de la fecha de inicio ni después de las 23:00 de la fecha de finalización, horario de Argentina. El registro de aperturas y clics continuará hasta el cierre de resultados, 72 horas después del último correo.", ParagraphStyle("ReceiptNotice", parent=body, fontName="Helvetica-Bold", textColor=colors.HexColor("#7A3210"), alignment=TA_LEFT))]], colWidths=[168 * mm])
    notice.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7F2")), ("BOX", (0, 0), (-1, -1), 0.8, ORANGE), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.append(notice)
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _details_table(rows, body_style, label_style):
    table = Table([[Paragraph(escape(label.upper()), label_style), Paragraph(escape(str(value)), body_style)] for label, value in rows], colWidths=[43 * mm, 125 * mm])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.45, LINE), ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F8FAFC")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table
