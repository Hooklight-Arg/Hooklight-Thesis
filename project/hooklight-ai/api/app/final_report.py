import os
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .auth import AuthPrincipal


NAVY = colors.HexColor("#17263C")
ORANGE = colors.HexColor("#D95700")
PALE = colors.HexColor("#F5F7FA")
LINE = colors.HexColor("#D6DCE5")
TEXT = colors.HexColor("#273548")
MUTED = colors.HexColor("#5C6B7E")
ARGENTINA_TZ = ZoneInfo("America/Argentina/Buenos_Aires")


class FinalReportError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class CampaignFinalReportData:
    campaign_id: str
    campaign_name: str
    organization_name: str
    authorized_start_at: datetime
    authorized_end_at: datetime
    results_close_at: datetime
    generated_at: datetime
    participant_count: int
    planned_deliveries: int
    sent_deliveries: int
    failed_deliveries: int
    open_events: int
    unique_openers: int
    click_events: int
    unique_clickers: int
    individual_recipient_count: int = 0
    shared_mailbox_count: int = 0
    bounce_events: int = 0
    unique_bounced_recipients: int = 0


def load_campaign_final_report(campaign_id: str, principal: AuthPrincipal) -> CampaignFinalReportData:
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise FinalReportError("La base de datos del informe no esta configurada.", status_code=503)
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise FinalReportError("El controlador de PostgreSQL no esta disponible.", status_code=503) from exc

    try:
        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                cursor.execute(
                    """
                    SELECT c.id, c.name, o.name, c.start_date, c.end_date, c.results_close_at
                    FROM campaigns c
                    JOIN organizations o ON o.id = c.organization_id
                    WHERE c.id = %s AND c.organization_id = %s::uuid
                    """,
                    (campaign_id, principal.organization_id),
                )
                campaign = cursor.fetchone()
                if campaign is None:
                    raise FinalReportError("La campana no existe en la organizacion autenticada.", status_code=404)
                if any(value is None for value in campaign[3:6]):
                    raise FinalReportError("La campana no tiene un periodo completo para generar el informe.")
                cursor.execute("SELECT NOW()")
                generated_at = cursor.fetchone()[0]
                if generated_at < campaign[5]:
                    raise FinalReportError("Los resultados siguen abiertos; el informe final aun no puede cerrarse.")

                cursor.execute(
                    """
                    SELECT
                      COUNT(DISTINCT delivery.participant_id),
                      COUNT(DISTINCT delivery.participant_id)
                        FILTER (WHERE participant.recipient_type = 'individual'),
                      COUNT(DISTINCT delivery.participant_id)
                        FILTER (WHERE participant.recipient_type = 'shared_mailbox'),
                      COUNT(*),
                      COUNT(*) FILTER (WHERE delivery.status = 'sent'),
                      COUNT(*) FILTER (WHERE delivery.status = 'failed')
                    FROM campaign_deliveries delivery
                    JOIN participants participant ON participant.id = delivery.participant_id
                    WHERE delivery.campaign_id = %s AND delivery.organization_id = %s::uuid
                    """,
                    (campaign_id, principal.organization_id),
                )
                participant_count, individual_count, shared_count, planned, sent, failed = cursor.fetchone()
                cursor.execute(
                    """
                    SELECT
                      COUNT(*) FILTER (WHERE event_type = 'open'),
                      COUNT(DISTINCT user_id) FILTER (WHERE event_type = 'open'),
                      COUNT(*) FILTER (WHERE event_type = 'click'),
                      COUNT(DISTINCT user_id) FILTER (WHERE event_type = 'click'),
                      COUNT(*) FILTER (WHERE event_type = 'bounce'),
                      COUNT(DISTINCT user_id) FILTER (WHERE event_type = 'bounce')
                    FROM events
                    WHERE campaign_id = %s
                    """,
                    (campaign_id,),
                )
                opens, unique_openers, clicks, unique_clickers, bounces, unique_bounced = cursor.fetchone()
    except FinalReportError:
        raise
    except Exception as exc:
        raise FinalReportError("No se pudo reunir la informacion del informe final.", status_code=503) from exc

    return CampaignFinalReportData(
        campaign_id=campaign[0], campaign_name=campaign[1], organization_name=campaign[2],
        authorized_start_at=campaign[3], authorized_end_at=campaign[4], results_close_at=campaign[5],
        generated_at=generated_at, participant_count=participant_count or 0, planned_deliveries=planned or 0,
        sent_deliveries=sent or 0, failed_deliveries=failed or 0, open_events=opens or 0,
        unique_openers=unique_openers or 0, click_events=clicks or 0, unique_clickers=unique_clickers or 0,
        individual_recipient_count=individual_count or 0, shared_mailbox_count=shared_count or 0,
        bounce_events=bounces or 0, unique_bounced_recipients=unique_bounced or 0,
    )


def build_campaign_final_report_pdf(data: CampaignFinalReportData) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=17 * mm, bottomMargin=20 * mm,
        title=f"Informe final Hooklight - {data.campaign_name}", author="Hooklight",
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("FinalTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=NAVY, alignment=TA_LEFT, spaceAfter=5)
    subtitle = ParagraphStyle("FinalSubtitle", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.5, leading=14, textColor=MUTED, spaceAfter=12)
    heading = ParagraphStyle("FinalHeading", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=11, spaceAfter=6)
    body = ParagraphStyle("FinalBody", parent=styles["BodyText"], fontName="Helvetica", fontSize=9, leading=13.5, textColor=TEXT, spaceAfter=5)
    small = ParagraphStyle("FinalSmall", parent=body, fontSize=7.5, leading=10.5, textColor=MUTED)
    metric_number = ParagraphStyle("MetricNumber", parent=body, fontName="Helvetica-Bold", fontSize=20, leading=22, textColor=NAVY, alignment=TA_CENTER)
    metric_label = ParagraphStyle("MetricLabel", parent=small, fontName="Helvetica-Bold", alignment=TA_CENTER)

    def footer(canvas, doc):
        canvas.saveState()
        width, _ = A4
        canvas.setStrokeColor(LINE)
        canvas.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 8 * mm, "Hooklight - Informe institucional confidencial")
        canvas.drawRightString(width - 18 * mm, 8 * mm, f"Pagina {doc.page}")
        canvas.restoreState()

    delivery_rate = _rate(data.sent_deliveries, data.planned_deliveries)
    open_rate = _rate(data.unique_openers, data.participant_count)
    click_rate = _rate(data.unique_clickers, data.participant_count)
    bounce_rate = _rate(data.unique_bounced_recipients, data.participant_count)
    story = [
        _brand_header(), Spacer(1, 6 * mm), Paragraph("Informe final de simulacion controlada", title),
        Paragraph(f"{data.organization_name} | {data.campaign_name}", subtitle),
        _details_table([
            ["Campana", data.campaign_id],
            ["Periodo de envio", f"{_dt(data.authorized_start_at)} a {_dt(data.authorized_end_at)}"],
            ["Cierre de resultados", _dt(data.results_close_at)],
            ["Informe generado", _dt(data.generated_at)],
        ], body, small),
        Paragraph("Resumen ejecutivo", heading),
        Paragraph(
            "Este informe presenta resultados agregados de una simulacion autorizada de phishing. "
            "Su finalidad es orientar capacitacion y mejoras defensivas; no debe utilizarse para sancionar ni exponer personas.",
            body,
        ),
        *_recipient_scope_paragraphs(data, body),
        _metric_grid(data, metric_number, metric_label),
        Paragraph("Indicadores", heading),
        _rates_table(delivery_rate, open_rate, click_rate, bounce_rate, body, small),
        Paragraph("Hallazgos y recomendaciones", heading),
        *_recommendation_paragraphs(data, click_rate, body),
        Paragraph("Metodologia y alcance", heading),
        Paragraph(
            "Los eventos se consolidaron luego de mantener el tracking activo las 24 horas hasta 72 horas despues del ultimo correo. "
            "Las aperturas pueden verse afectadas por bloqueos de imagenes o protecciones automaticas del proveedor de correo. "
            "Los clics representan interacciones con enlaces educativos controlados y no implican captura de credenciales reales.",
            body,
        ),
    ]
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _brand_header() -> Table:
    table = Table([[Paragraph("HOOK<span color='#D95700'>LIGHT</span>", ParagraphStyle("FinalBrand", fontName="Helvetica-Bold", fontSize=18, textColor=NAVY)), Paragraph("SIMULATOR", ParagraphStyle("FinalType", fontName="Helvetica-Bold", fontSize=8.5, textColor=MUTED, alignment=TA_CENTER))]], colWidths=[130 * mm, 44 * mm])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 1.5, ORANGE), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return table


def _metric_grid(data, number_style, label_style) -> Table:
    values = [
        (data.participant_count, "Destinatarios autorizados"), (data.sent_deliveries, "Correos capturados/enviados"),
        (data.unique_openers, "Destinatarios con apertura"), (data.unique_clickers, "Destinatarios con clic"),
    ]
    cells = [[[Paragraph(str(value), number_style), Paragraph(label, label_style)] for value, label in values[:2]], [[Paragraph(str(value), number_style), Paragraph(label, label_style)] for value, label in values[2:]]]
    table = Table(cells, colWidths=[87 * mm, 87 * mm], rowHeights=[27 * mm, 27 * mm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PALE), ("GRID", (0, 0), (-1, -1), 0.6, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    return table


def _rates_table(delivery_rate, open_rate, click_rate, bounce_rate, body_style, small_style) -> Table:
    rows = [
        [Paragraph("Indicador", small_style), Paragraph("Resultado", small_style), Paragraph("Lectura", small_style)],
        [Paragraph("Entregas procesadas", body_style), Paragraph(delivery_rate, body_style), Paragraph("Correos planificados que completaron el transporte configurado.", body_style)],
        [Paragraph("Apertura unica", body_style), Paragraph(open_rate, body_style), Paragraph("Destinatarios con al menos una apertura registrada.", body_style)],
        [Paragraph("Clic unico", body_style), Paragraph(click_rate, body_style), Paragraph("Destinatarios con al menos un clic educativo registrado.", body_style)],
        [Paragraph("Rebote unico", body_style), Paragraph(bounce_rate, body_style), Paragraph("Direcciones con al menos un rebote registrado por el transporte.", body_style)],
    ]
    table = Table(rows, colWidths=[48 * mm, 28 * mm, 98 * mm], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


def _recommendation_paragraphs(data, click_rate, body_style):
    click_value = (data.unique_clickers / data.participant_count * 100) if data.participant_count else 0
    if click_value >= 30:
        first = "Prioridad alta: reforzar validacion de remitentes, dominios y enlaces mediante una capacitacion breve y practica."
    elif click_value > 0:
        first = "Prioridad media: repasar las senales observadas y realizar ejercicios focalizados en los equipos con mayor exposicion agregada."
    else:
        first = "Mantener la practica preventiva: no se registraron clics, pero conviene repetir escenarios diferentes para evitar una falsa sensacion de seguridad."
    second = f"Documentar el resultado ({click_rate} de clic unico), compartirlo de forma agregada y definir una nueva medicion comparativa luego de la capacitacion."
    if data.failed_deliveries:
        third = f"Revisar {data.failed_deliveries} entrega(s) fallida(s) antes de comparar tasas; no reintentar automaticamente sin revision humana."
    else:
        third = "Conservar la trazabilidad de aprobaciones, horarios y eventos como evidencia de la operacion controlada."
    return [Paragraph(f"1. {first}", body_style), Paragraph(f"2. {second}", body_style), Paragraph(f"3. {third}", body_style)]


def _recipient_scope_paragraphs(data, body_style):
    if not data.shared_mailbox_count:
        return []
    return [
        Paragraph(
            f"Alcance: {data.individual_recipient_count} cuenta(s) individual(es) y "
            f"{data.shared_mailbox_count} casilla(s) compartida(s). Las interacciones de una casilla "
            "compartida corresponden a la direccion y al proceso de trabajo; no identifican a la persona que interactuo.",
            body_style,
        )
    ]


def _details_table(rows, body_style, label_style):
    table = Table([[Paragraph(str(label).upper(), label_style), Paragraph(str(value), body_style)] for label, value in rows], colWidths=[45 * mm, 129 * mm])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.45, LINE), ("BACKGROUND", (0, 0), (0, -1), PALE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


def _rate(numerator: int, denominator: int) -> str:
    return "0,0%" if denominator <= 0 else f"{numerator / denominator * 100:.1f}%".replace(".", ",")


def _dt(value: datetime) -> str:
    return value.astimezone(ARGENTINA_TZ).strftime("%d/%m/%Y %H:%M") if value.tzinfo else value.strftime("%d/%m/%Y %H:%M")
