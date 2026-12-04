from .admin_audit import system_connect as audited_connect
import os
from pathlib import Path
from dataclasses import dataclass, replace
from datetime import datetime

from .auth import AuthPrincipal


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
    execution_mode: str = "local_safe"
    generation_modes: tuple[str, ...] = ()
    results_close_mode: str = "automatic"
    results_close_reason: str = ""
    last_sent_at: datetime | None = None
    metrics: dict | None = None
    hooklight_risk_score: int | None = None
    area_segments: tuple[dict, ...] = ()
    age_segments: tuple[dict, ...] = ()
    authorization_id: str | None = None
    retention_days: int | None = None
    sent_emails: tuple[dict, ...] = ()
    click_timeline: tuple[dict, ...] = ()
    organization_cuit: str | None = None
    site_segments: tuple[dict, ...] = ()
    request_contact: dict | None = None


def load_campaign_final_report(campaign_id: str, principal: AuthPrincipal, *, partner_client_id=None) -> CampaignFinalReportData:
    aggregate_only = partner_client_id is not None
    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise FinalReportError("La base de datos del informe no esta configurada.", status_code=503)
    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        raise FinalReportError("El controlador de PostgreSQL no esta disponible.", status_code=503) from exc

    try:
        with audited_connect(database_url) as connection:
            connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            connection.read_only = True
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                if aggregate_only:
                    if principal.role not in {'platform_admin', 'partner_admin', 'partner_manager', 'partner_analyst'}:
                        raise FinalReportError('No tiene permiso para leer el informe de la cartera.', status_code=403)
                    cursor.execute("""SELECT set_config('hooklight.organization_id', %s, true),
                        set_config('hooklight.actor_user_id', %s, true),
                        set_config('hooklight.token_kind', %s, true)""",
                        (principal.organization_id, principal.user_id, principal.token_kind))
                    cursor.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)', (partner_client_id,))
                    client = cursor.fetchone()
                    if not client:
                        raise FinalReportError('Informe no disponible.', status_code=404)
                    principal = replace(principal, organization_id=str(client[0]))
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                cursor.execute(
                    """
                    SELECT c.id, c.name, o.name, c.start_date, c.end_date,
                           COALESCE(c.results_closed_at, c.results_close_at) AS effective_close_at,
                           c.results_closed_at, c.tracking_status, c.execution_mode,
                           c.results_close_mode, c.results_close_reason,
                           (SELECT MAX(sent_at) FROM campaign_deliveries WHERE campaign_id=c.id),
                           c.authorization_id::text, consent_record.data_retention_days, o.cuit,
                           COALESCE(c.results_close_at, c.end_date + c.results_grace_hours * interval '1 hour')
                    FROM campaigns c
                    JOIN organizations o ON o.id = c.organization_id
                    LEFT JOIN organization_authorizations consent_record
                      ON consent_record.id=c.authorization_id AND consent_record.organization_id=c.organization_id
                    WHERE c.id = %s AND c.organization_id = %s::uuid AND (NOT %s OR c.status <> 'archived')
                    """,
                    (campaign_id, principal.organization_id, aggregate_only),
                )
                campaign = cursor.fetchone()
                if campaign is None:
                    raise FinalReportError("La campana no existe en la organizacion autenticada.", status_code=404)
                if any(value is None for value in campaign[3:6]):
                    raise FinalReportError("La campana no tiene un periodo completo para generar el informe.")
                cursor.execute("SELECT NOW()")
                generated_at = cursor.fetchone()[0]
                if campaign[6] is None or campaign[7] != 'closed':
                    raise FinalReportError("Los resultados siguen abiertos; el informe final aun no puede cerrarse.")
                from .results_window import production_results_pending
                if production_results_pending(campaign[4], campaign[15], generated_at):
                    raise FinalReportError('El período de resultados sigue abierto; el informe final aún no está disponible.')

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
                      COUNT(DISTINCT user_id) FILTER (WHERE event_type IN ('open', 'click')),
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
                cursor.execute(
                    "SELECT DISTINCT generation_mode FROM ai_campaign_drafts WHERE campaign_id = %s ORDER BY generation_mode",
                    (campaign_id,),
                )
                generation_modes = tuple(row[0] for row in cursor.fetchall())
                from .campaign_metrics import _load_scoped_metrics, load_metrics
                metrics = (_load_scoped_metrics(cursor, principal, campaign_id, include_research=False) if aggregate_only
                           else load_metrics(cursor, principal, campaign_id))
                risk_score, area_segments, age_segments = _load_client_metrics(cursor, principal, campaign_id)
                from .report_email_projection import load_sent_report_emails
                sent_emails = () if aggregate_only else load_sent_report_emails(cursor, principal, campaign_id)
                site_segments = _load_site_segments(cursor, campaign_id, principal.organization_id,
                                                    campaign[3], campaign[5]) if aggregate_only else ()
                from .report_charts import load_click_timeline
                click_timeline = load_click_timeline(cursor, principal, campaign_id, campaign[5])
                if metrics['emails']:
                    cursor.execute('''SELECT DISTINCT r.origin,r.provider FROM campaign_delivery_attribution d
                        JOIN campaign_email_revisions r ON r.id=d.revision_id
                        WHERE d.campaign_id=%s AND d.organization_id=%s::uuid ORDER BY r.origin,r.provider''',
                        (campaign_id, principal.organization_id))
                    executed_origins = cursor.fetchall()
                    generation_modes = tuple(sorted({row[0] for row in executed_origins}))
                    metrics['generation_description'] = _executed_generation_label(executed_origins)
        from .campaign_report_contact import load_campaign_partner
        request_contact = load_campaign_partner(database_url, principal.organization_id, campaign_id)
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
        execution_mode=campaign[8], generation_modes=generation_modes,
        results_close_mode=campaign[9] or "automatic", results_close_reason=campaign[10] or "",
        last_sent_at=campaign[11],
        metrics=metrics,
        hooklight_risk_score=risk_score, area_segments=area_segments, age_segments=age_segments,
        authorization_id=campaign[12], retention_days=campaign[13], sent_emails=sent_emails,
        click_timeline=click_timeline, organization_cuit=campaign[14], site_segments=site_segments,
        request_contact=request_contact,
    )


def _load_client_metrics(cursor, principal, campaign_id):
    """Read existing aggregate views within the same tenant/read-only snapshot.

    The risk view is per area. Consolidate its counts and apply its existing
    formula once at campaign scope; averaging already-rounded area scores would
    produce a different index. Never substitute the click percentage for it.
    """
    from .campaign_metrics import load_area_results

    scope = (campaign_id, principal.organization_id)
    risk_sql = (Path(__file__).with_name('report_queries') / 'campaign_risk.sql').read_text(encoding='utf-8')
    cursor.execute('SELECT hooklight_risk_score FROM (' + risk_sql +
                   ') risk WHERE campaign_id=%s AND organization_id=%s::uuid', scope)
    risk_row = cursor.fetchone()
    score = risk_row[0] if risk_row else None
    areas = tuple(load_area_results(cursor, *scope))
    cursor.execute('''SELECT age_band,sent_users,click_users FROM anonymized_age_metrics
        WHERE campaign_id=%s AND organization_id=%s::uuid ORDER BY age_band''', scope)
    from .report_privacy import redact_area_results
    ages = tuple(redact_area_results(
        dict(label=label, sent_users=n, click_users=clicks) for label, n, clicks in cursor.fetchall()
    ))
    return score, areas, ages


def _load_site_segments(cursor, campaign_id, organization_id, start, closed_at):
    from .metric_cohort import cohort_sql, parameters

    cursor.execute(cohort_sql() + """
        SELECT COALESCE(NULLIF(site_name, ''), 'Sede sin informar') AS label,
               count(DISTINCT participant_id) AS sent_users,
               count(DISTINCT participant_id) FILTER (WHERE clicked) AS click_users
        FROM flags
        WHERE recipient_type = 'individual'
        GROUP BY site_id, label
        HAVING count(DISTINCT participant_id) >= 5
        ORDER BY label, site_id
    """, parameters(start, closed_at, campaign=campaign_id, organization=organization_id))
    return tuple(dict(label=label, sent_users=sent, click_users=clicks)
                 for label, sent, clicks in cursor.fetchall())


def client_report_summary(data: CampaignFinalReportData) -> dict:
    """Whitelist aggregate values, with canonical accepted-cohort rates first."""
    total = (data.metrics or {}).get('total')
    summary = {
        'hooklight_risk_score': data.hooklight_risk_score,
        'area_segments': data.area_segments, 'age_segments': data.age_segments, 'site_segments': data.site_segments,
        'reaction_time': (data.metrics or {}).get('reaction_time'),
        'organization_cuit': data.organization_cuit,
        'authorization_id': data.authorization_id, 'retention_days': data.retention_days,
        'generated_at': data.generated_at,
        'sent_deliveries': data.sent_deliveries, 'participant_count': data.participant_count,
        'individual_recipient_count': data.individual_recipient_count, 'shared_mailbox_count': data.shared_mailbox_count,
        'unique_clickers': data.unique_clickers, 'click_timeline': data.click_timeline,
        'sent_emails': data.sent_emails,
        'individual_clickers': ((data.metrics or {}).get('reaction_time') or {}).get('individual_clickers'),
        'request_contact': data.request_contact,
    }
    if data.participant_count > 0 and 0 < data.unique_bounced_recipients <= data.participant_count:
        summary['bounce_percent'] = data.unique_bounced_recipients * 100 / data.participant_count
        summary['unique_bounced'] = data.unique_bounced_recipients
        summary['bounce_basis'] = (f'Correos que no llegaron: {data.unique_bounced_recipients} direcciones con fallo registrado '
            f'sobre {data.participant_count} destinatarios de la campaña. Este conteo histórico puede tener una base '
            'distinta de las tasas con envío acreditado; los fallos repetidos no duplican direcciones.')
    if total is not None:
        summary['delivery_attempts'] = total.get('delivery_count')
        summary['bounce_events'] = data.bounce_events
        summary['sent'] = total.get('accepted_deliveries')
        for metric, count_key, rate_key in [('opened_unique', 'opened', 'open_percent'), ('clicked_unique', 'clicked', 'click_percent')]:
            rate = next((r for r in total.get('rates', []) if r['population'] == 'accepted'
                         and r['unit'] == 'unique_recipients' and r['metric'] == metric), None)
            if rate is not None and rate.get('denominator', 0) > 0 and rate.get('percent') is not None:
                summary[count_key], summary[rate_key] = rate['numerator'], rate['percent']
                summary['recipients'] = rate['denominator']
        summary['cohort_accredited'] = True
    else:
        # Historical in-memory callers predate the canonical read. Keep their
        # declared counts and denominator; an absent denominator is never zero %.
        summary.update(sent=data.sent_deliveries, recipients=data.participant_count,
                       opened=data.unique_openers, clicked=data.unique_clickers, cohort_accredited=False)
        if data.participant_count > 0:
            for count, key in ((data.unique_openers, 'open_percent'), (data.unique_clickers, 'click_percent')):
                if 0 <= count <= data.participant_count:
                    summary[key] = count * 100 / data.participant_count
    return summary


def build_campaign_final_report_html(data: CampaignFinalReportData, *, partner_brand=None) -> str:
    from .client_report import build_client_report_html
    summary = client_report_summary(data)
    summary['campaign_title'] = f'{data.organization_name} · {data.campaign_name}'
    summary['research_references'] = (data.metrics or {}).get('research_references', ())
    summary['dimension_metrics'] = data.metrics
    return build_client_report_html(data.organization_name, data.authorized_start_at, data.authorized_end_at,
                                    data.results_close_at, summary, partner_brand=partner_brand)


def build_campaign_final_report_pdf(data: CampaignFinalReportData, *, partner_brand=None) -> bytes:
    from .client_report import render_client_report_pdf
    try:
        html = build_campaign_final_report_html(data, partner_brand=partner_brand)
        if partner_brand and partner_brand.get('logo'):
            return render_client_report_pdf(html, partner_logo=partner_brand['logo'])
        return render_client_report_pdf(html)
    except (ImportError, OSError) as exc:
        raise FinalReportError('El motor del informe PDF no está disponible. Revisá la instalación de WeasyPrint y sus bibliotecas.', status_code=503) from exc


def _executed_generation_label(origins) -> str:
    labels = []
    for origin, provider in origins:
        if origin == 'ai_provider':
            labels.append('IA mediante '+provider if provider else 'Proveedor de IA no acreditado')
        elif origin == 'manual':
            labels.append('Edicion manual identificada')
        elif origin == 'offline_fallback':
            labels.append('Fallback local identificado')
        else:
            labels.append('Origen historico sin generacion acreditada')
    return '; '.join(dict.fromkeys(labels))
