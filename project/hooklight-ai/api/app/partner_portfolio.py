"""Allowlisted Partner projections over the existing tenant and metrics contracts."""
from contextlib import ExitStack, contextmanager
from base64 import b64decode
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from io import BytesIO
from functools import cache
import re
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator

from .campaign_metrics import metric_percent
from . import campaign_detail_reads
from .canonical_reads import CAMPAIGN_METADATA
from .client_report import BANDS, report_logo
from .entitlements import quota, snapshot
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape
from .domain_contracts import Contract
from .metric_cohort import cohort_sql, parameters
from .operator_metrics import EPOCH, load_dashboard
from .operator_repository import OperatorRepositoryError
from .partner_repository import PartnerRepositoryError, _audit, _partner_cursor, load_partner_overview
from .runtime_config import is_local_environment
from .entitlements import database as verify_database
from .verify_repository import content_hash
from .product_offer import product_offer

MINIMUM_SAMPLE = 5
PREPARATION = {'pending', 'draft', 'approved', 'scheduled'}
MANAGERS = {'partner_manager', 'partner_admin'}
RISK_SQL = Path(__file__).with_name('report_queries').joinpath('campaign_risk.sql').read_text(encoding='utf-8')
REPORT_EMAIL = re.compile(r'[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+')


class PartnerCampaignRequest(Contract):
    idempotency_key: UUID
    title: str = Field(min_length=3, max_length=120)
    start_date: date
    end_date: date
    objective: str = Field(default='', max_length=970)
    difficulty: Literal['baja','media','alta'] = 'media'

    @model_validator(mode='after')
    def valid_period(self):
        if self.start_date > self.end_date:
            raise ValueError('La fecha final debe ser igual o posterior a la inicial.')
        return self


class PartnerClientData(Contract):
    contact_name: str = Field(min_length=2, max_length=160)
    contact_email: str = Field(min_length=3, max_length=240, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    contact_phone: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=2000)


def portfolios(principal):
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT id::text, name FROM hooklight_partner_portfolios()')
        return list(cur.fetchall())


def resolve_portfolio(principal, portfolio_id=None):
    if principal.role != 'platform_admin' and portfolio_id and str(portfolio_id) != principal.organization_id:
        raise PartnerRepositoryError('Cartera no disponible.', 404)
    choices = portfolios(principal)
    target = str(portfolio_id) if portfolio_id else principal.organization_id
    selected = next((item for item in choices if item['id'] == target), None)
    if not portfolio_id and not selected and principal.role == 'platform_admin' and choices:
        selected = choices[0]
    if not selected:
        raise PartnerRepositoryError('Cartera no disponible.', 404)
    return replace(principal, organization_id=selected['id'], organization_name=selected['name'])


def _client(cur, client_id):
    cur.execute('SELECT * FROM partner_clients WHERE id=%s', (client_id,))
    client = cur.fetchone()
    if not client:
        raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404)
    return client


@contextmanager
def _client_metrics_scope(cur, portfolio_id, organization_id):
    cur.execute("SELECT set_config('hooklight.organization_id',%s,true)", (organization_id,))
    try:
        yield
    finally:
        from psycopg.pq import TransactionStatus

        # A failed SQL statement has already invalidated the transaction.
        if cur.connection.info.transaction_status != TransactionStatus.INERROR:
            cur.execute("SELECT set_config('hooklight.organization_id',%s,true)", (portfolio_id,))


def _report_results(cur, owner):
    cur.execute("""
      SELECT c.id,c.name,c.status AS state,c.start_date,c.end_date,
       COALESCE(c.results_closed_at,c.completed_at,c.end_date,c.start_date,c.created_at) AS date,
       r.median_open_to_click_seconds AS median,
       (c.results_closed_at IS NOT NULL AND c.tracking_status='closed') AS report_ready,
       """ + CAMPAIGN_METADATA + """ AS metadata
      FROM campaigns c LEFT JOIN campaign_reaction_metrics r
      ON (r.organization_id,r.campaign_id)=(c.organization_id,c.id)
      WHERE c.organization_id=%s AND c.status<>'archived' ORDER BY date DESC,c.id
    """, (owner,))
    campaigns = [dict(row) for row in cur.fetchall()]
    cur.execute(cohort_sql() + """
      SELECT campaign_id,
       count(DISTINCT nullif(recipient_key,'')) AS sent,
       count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE clicked) AS clicked,
       count(DISTINCT participant_id) FILTER(WHERE recipient_type='individual') AS people
      FROM flags GROUP BY campaign_id
    """, parameters(EPOCH, datetime.now(timezone.utc), organization=owner))
    facts = {row['campaign_id']: row for row in cur.fetchall()}
    cur.execute('SELECT campaign_id,hooklight_risk_score FROM (' + RISK_SQL + ') risk WHERE organization_id=%s', (owner,))
    scores = {row['campaign_id']: row['hooklight_risk_score'] for row in cur.fetchall()}
    for campaign in campaigns:
        metadata = campaign.pop('metadata')
        campaign['difficulty'] = metadata['difficulty']
        campaign['is_active'] = metadata['is_active']
        fact = facts.get(campaign['id'])
        can_show = fact and fact['sent'] >= MINIMUM_SAMPLE and campaign['state'] == 'completed'
        campaign.update(
            participants=fact['people'] if can_show and fact['people'] >= MINIMUM_SAMPLE else None,
            click_rate=metric_percent(fact['clicked'], fact['sent']) if can_show else None,
            median=campaign['median'] if can_show else None,
            report_ready=bool(can_show and campaign['report_ready']),
            exposure_score=scores.get(campaign['id']) if can_show and fact['people'] >= MINIMUM_SAMPLE else None,
        )
    return campaigns


def _product_counts(cur, owner):
    cur.execute("""
      SELECT (SELECT count(*) FROM email_ai_analyses
              WHERE organization_id=%s AND created_at>=now()-interval '30 days') AS guard,
             (SELECT count(DISTINCT learning_subject_hash) FROM academy_organization_progress
              WHERE organization_id=%s AND completed AND completed_at>=now()-interval '30 days') AS academy,
             (SELECT count(DISTINCT learning_subject_hash) FROM academy_organization_progress
              WHERE organization_id=%s AND (last_attempt_at>=now()-interval '30 days' OR
                (completed AND completed_at>=now()-interval '30 days'))) AS academy_active
    """, (owner, owner, owner))
    usage = dict(cur.fetchone())
    cur.execute("""SELECT count(DISTINCT nullif(trim(analyzed_by),'')) AS people, max(created_at) AS last_use
      FROM email_ai_analyses
      WHERE organization_id=%s AND created_at>=now()-interval '30 days'""", (owner,))
    guard = cur.fetchone()
    people = guard['people']
    usage['guard_people'] = people if people >= MINIMUM_SAMPLE else None
    usage['guard_last_use'] = guard['last_use'] if people >= MINIMUM_SAMPLE else None
    if 0 < usage['academy_active'] < MINIMUM_SAMPLE or 0 < usage['academy'] < MINIMUM_SAMPLE:
        usage['academy'] = usage['academy_active'] = None
    return usage


def _client_results(cur, principal, client_id, verify_database_for_request=verify_database):
    cur.execute('SELECT * FROM hooklight_partner_client_scope(%s)', (client_id,))
    scope = cur.fetchone()
    if not scope:
        return {'plan': None, 'campaigns': [], 'usage': dict(guard=None, verify=None, academy=None, academy_active=None)}
    verify = None
    verify_last_use = None
    verify_quota = None
    if scope['subscription_id']:
        account = content_hash('subscriber', str(scope['subscription_id']))
        # Verify stores an HMAC per subscription. Resolve the subscription
        # inside Partner RLS before using Verify's existing database boundary.
        with verify_database_for_request() as verify_connection:
            activity = verify_connection.execute("""
                SELECT count(*) AS total, max(created_at) AS last_use FROM verify_consultations
                WHERE visitor_hash=%s AND created_at>=now()-interval '30 days'
            """, (account,)).fetchone()
            verify = activity['total']
            verify_last_use = activity['last_use'] if verify >= MINIMUM_SAMPLE else None
            entitlement = snapshot(verify_connection, organization_id=scope['organization_id'])
            if 'verify' in entitlement['products']:
                available = quota(verify_connection, account, entitlement['plan'])
                verify_quota = dict(used=available.limit-available.remaining, limit=available.limit,
                                    window_hours=available.window_hours)
    owner = str(scope['organization_id'])
    with _client_metrics_scope(cur, principal.organization_id, owner):
        campaigns = _report_results(cur, owner)
        usage = _product_counts(cur, owner)
        cur.execute("""SELECT o.cuit,o.employee_count_estimate,
            COALESCE((SELECT s.locality FROM organization_sites s WHERE s.organization_id=o.id
              ORDER BY s.is_default DESC,s.name,s.id LIMIT 1),o.department) AS locality
            FROM organizations o WHERE o.id=%s""", (owner,))
        profile = cur.fetchone() or {}
        now = datetime.now(timezone.utc)
        cur.execute(cohort_sql() + """
            SELECT count(DISTINCT participant_id) AS people FROM flags WHERE recipient_type='individual'
        """, parameters(now-timedelta(days=30), now, organization=owner))
        reached = cur.fetchone()['people']
    return {**profile, 'plan': scope['plan'], 'campaigns': campaigns,
            'people_reached': reached if reached >= MINIMUM_SAMPLE else None,
            'usage': {**usage, 'verify': verify, 'verify_last_use': verify_last_use, 'verify_quota': verify_quota}}


def overview(principal, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur, ExitStack() as stack:
        data = load_partner_overview(principal, scoped_cursor=cur)
        verify_connection = cache(lambda: stack.enter_context(verify_database()))

        @contextmanager
        def shared_verify_connection():
            yield verify_connection()

        cur.execute("""
          SELECT client_id::text, min(valid_until) AS valid_until
          FROM partner_client_authorizations
          WHERE status='approved' AND product_code='simulator' AND CURRENT_DATE BETWEEN valid_from AND valid_until
          GROUP BY client_id
        """)
        authorizations = {row['client_id']: row['valid_until'] for row in cur.fetchall()}
        cur.execute('SELECT client_id::text,difficulty,reminders FROM partner_client_settings')
        settings = {row['client_id']:row for row in cur.fetchall()}
        for client in data['clients']:
            client.update(_client_results(cur, principal, client['id'], shared_verify_connection))
            if principal.role != 'partner_analyst':
                client['simulator_valid_until'] = authorizations.get(client['id'])
                client['show_reminders'] = settings.get(client['id'],{}).get('reminders',True)
                client['default_difficulty'] = settings.get(client['id'],{}).get('difficulty','media')
        cur.execute("""SELECT id::text,client_id::text,state,title,created_at,request_type,
          (SELECT a.details->>'product' FROM partner_audit_logs a
           WHERE a.partner_organization_id=%s AND a.action='partner.plan_change.requested'
             AND a.details->>'request_id'=r.id::text
           ORDER BY a.occurred_at DESC LIMIT 1) AS product
          FROM hooklight_partner_requests() r""",(principal.organization_id,))
        requests = list(cur.fetchall())
        cur.execute("SELECT details->>'logo' AS logo FROM partner_portfolio_profiles WHERE organization_id=%s",
                    (principal.organization_id,))
        data['partner']['logo'] = (cur.fetchone() or {}).get('logo')
    campaigns = [campaign for client in data['clients'] for campaign in client['campaigns']]
    now = datetime.now(timezone.utc)
    since = now-timedelta(days=90)
    recent = [c for c in campaigns if c['date'] and since <= c['date'] <= now]
    summary = dashboard(principal, principal.organization_id, start=since, end=now)
    risk = {c['id']: c['exposure_score'] for c in recent if c['exposure_score'] is not None}
    scored = [c for c in summary['campaigns'] if c['id'] in risk]
    weight = sum(c['sent'] for c in scored)
    exposure = round(sum(c['sent'] * risk[c['id']] for c in scored) / weight) if weight else None
    reached = [c.get('people_reached') for c in data['clients'] if c.get('people_reached') is not None]
    data['metrics'].update(
        current_authorizations=sum(
            item['status'] == 'approved' and item['valid_from'] is not None and item['valid_until'] is not None
            and item['valid_from'] <= now.date() <= item['valid_until']
            for item in data['authorizations']
        ),
        recent_campaigns=len(recent), recent_completed=sum(c['state']=='completed' for c in recent),
        people_reached=sum(reached) if reached else None, exposure_score=exposure,
        exposure_band=next((band['name'] for band in BANDS if exposure is not None and exposure<=band['maximum']), None),
        running=sum(c['state']=='running' for c in campaigns),
        preparation=sum(c['state'] in PREPARATION for c in campaigns),
        click_rate=summary['totals']['click_percent'],
        period=summary['period'],
        analyses=sum((client['usage'][product] or 0) for client in data['clients'] for product in ('guard', 'verify')),
    )
    can_manage = principal.role in MANAGERS and principal.token_kind == 'user'
    return {**data, 'requests': requests, 'read_only': principal.role == 'platform_admin',
            'capabilities': {'manage': can_manage, 'team': principal.role == 'partner_admin',
                             'edit_profile': can_manage and principal.role == 'partner_admin',
                             'create_client': can_manage and is_local_environment()}}


def dashboard(principal, portfolio_id=None, **filters):
    principal = resolve_portfolio(principal, portfolio_id)
    requested = [filters.pop(key, None) for key in ('site_id', 'area')]
    if any(requested):
        raise PartnerRepositoryError('El filtro no está disponible en esta cartera.', 404)
    if filters.pop('recipient_type', 'all') != 'all':
        raise PartnerRepositoryError('El filtro no está disponible en esta cartera.', 404)
    filters.pop('scope', None)

    def clients(cur):
        cur.execute("""SELECT scope.organization_id::text AS id,coalesce(c.trade_name,c.legal_name) AS name,
                              c.id::text AS client_id
                       FROM partner_clients c CROSS JOIN LATERAL hooklight_partner_client_scope(c.id) scope
                       ORDER BY name,c.id""")
        return list(cur.fetchall())

    @contextmanager
    def dashboard_cursor():
        with _partner_cursor(principal) as cur:
            try:
                yield cur
            except OperatorRepositoryError as exc:
                raise PartnerRepositoryError(str(exc), exc.status_code) from exc

    return load_dashboard(principal, scope='portfolio', cursor_context=dashboard_cursor,
                          portfolio=clients, **filters)


def detail(principal, client_id, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        data = load_partner_overview(principal, scoped_cursor=cur, client_id=client_id)
        if not data['clients']:
            raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404)
        client = data['clients'][0]
        client.update(_client_results(cur, principal, client_id))
        cur.execute("SELECT difficulty,reminders FROM partner_client_settings WHERE client_id=%s", (client_id,))
        settings = cur.fetchone() or dict(difficulty='media', reminders=True)
        cur.execute("""SELECT id::text,client_id::text,state,title,created_at,request_type
                       FROM hooklight_partner_requests() WHERE client_id=%s""", (client_id,))
        requests = list(cur.fetchall())
        if principal.role in MANAGERS:
            cur.execute('SELECT campaign_id,note FROM partner_campaign_notes WHERE client_id=%s', (client_id,))
            notes = {row['campaign_id']:row['note'] for row in cur.fetchall()}
            for campaign in client['campaigns']:
                campaign['partner_note'] = notes.get(campaign['id'], '')
        from .authorization_renewals import renewal_availability

        client['renewal_availability'] = renewal_availability(
            [{'status': campaign['state'], 'is_active': campaign['is_active']} for campaign in client['campaigns']],
        ) if client['operational_organization_id'] else None
        local_day = datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()
        client['can_start_simulation'] = False
        client['missing_signed_form'] = False
        owner = client['operational_organization_id']
        if owner and principal.role in MANAGERS and principal.token_kind == 'user':
            cur.execute("""SELECT institutional_request_id::text AS authorization_id
                FROM partner_client_authorizations
                WHERE client_id=%s AND product_code='simulator' AND status='approved'
                  AND %s BETWEEN valid_from AND valid_until""", (client_id, local_day))
            approved = cur.fetchall()
            linked = [item['authorization_id'] for item in approved if item['authorization_id']]
            from .institutional_receipts import archived_receipt_ids

            signed = archived_receipt_ids(linked)
            client['missing_signed_form'] = bool(approved and not signed)
            if signed:
                with _client_metrics_scope(cur, principal.organization_id, owner):
                    cur.execute("""SELECT EXISTS (
                        SELECT 1 FROM organization_authorizations a
                        WHERE a.organization_id=%s AND a.id=ANY(%s::uuid[])
                          AND a.authorization_confirmed AND a.allowed_end_date>=CURRENT_TIMESTAMP
                          AND NOT EXISTS (SELECT 1 FROM campaigns c
                            WHERE c.organization_id=a.organization_id AND c.authorization_id=a.id)
                    ) AS available""", (owner, list(signed)))
                    unused = cur.fetchone()['available']
                client['can_start_simulation'] = unused and not any(
                    request['request_type'] == 'partner_campaign' and request['state'] in {'pending', 'correction_requested'}
                    for request in requests)
        cur.execute("SELECT details FROM partner_portfolio_profiles WHERE organization_id=%s",
                    (principal.organization_id,))
        profile = (cur.fetchone() or {}).get('details') or {}
        offer = product_offer({**profile, 'legal_name': profile.get('legal_name') or principal.organization_name})
        return {'settings': settings, 'client': client, 'requests': requests,
                'authorizations': data['authorizations'], 'offer': offer}


def campaign_detail(principal, client_id, campaign_id, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        _client(cur, client_id)
        cur.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)', (client_id,))
        scope = cur.fetchone()
        if not scope:
            raise PartnerRepositoryError('Campaña no disponible en esta cartera.', 404)
        owner = str(scope['organization_id'])
        with _client_metrics_scope(cur, principal.organization_id, owner):
            cur.execute('SELECT 1 FROM campaigns WHERE organization_id=%s AND id=%s AND status<>\'archived\'',
                        (owner, campaign_id))
            if not cur.fetchone():
                raise PartnerRepositoryError('Campaña no disponible en esta cartera.', 404)
            operational = campaign_detail_reads.detail(
                replace(principal, organization_id=owner), campaign_id, scoped_cursor=cur, aggregates_only=True,
            )
            aggregate = next(item for item in _report_results(cur, owner) if item['id'] == campaign_id)
        can_note = principal.role in MANAGERS and principal.token_kind == 'user'
        note = ''
        if can_note:
            cur.execute('SELECT note FROM partner_campaign_notes WHERE client_id=%s AND campaign_id=%s',
                        (client_id, campaign_id))
            note = (cur.fetchone() or {}).get('note', '')

    organization = operational['organization']
    campaign = operational['campaign']
    counts = operational['recipient_counts']
    return {
        'campaign': {key: campaign[key] for key in ('name', 'difficulty', 'results_grace_hours')},
        'organization': {key: organization[key] for key in ('name', 'industry')},
        'sites': [{'name': site['name']} for site in operational['sites']],
        'dates': operational['dates'], 'today': operational['today'], 'status': operational['status'],
        'recipient_counts': {'enabled': counts['enabled'] if counts['enabled'] >= MINIMUM_SAMPLE else None},
        'content_counts': {
            'total': len(operational['emails']) + len(operational['drafts']),
            'approved': sum(item['approved'] for item in operational['emails']) +
                        sum(item['approval_status'] == 'approved' for item in operational['drafts']),
        },
        'schedule': {'approved': operational['schedule']['approved'], 'deliveries': []},
        'company_preferences': {}, 'holidays': operational['holidays'],
        'aggregate': {key: aggregate[key] for key in ('participants', 'click_rate', 'median', 'exposure_score')},
        'report_available': aggregate['report_ready'], 'can_note': can_note, 'note': note,
    }


def aggregate_report(principal, client_id, campaign_id, portfolio_id=None, *, brand='hooklight'):
    info = detail(principal, client_id, portfolio_id)['client']
    campaign = next((c for c in info['campaigns'] if c['id'] == campaign_id and c['report_ready']), None)
    if not campaign:
        raise PartnerRepositoryError('Informe no disponible.', 404)
    brand_name = 'Hooklight'
    _, hooklight_logo = report_logo()
    logos = [hooklight_logo]
    from .partner_settings import profile

    details = profile(principal, portfolio_id)['details']
    brand_name = details.get('legal_name') or principal.organization_name or brand_name
    if details.get('logo'):
        logos.append(b64decode(details['logo'].split(',', 1)[1]))
    offer = product_offer({**details, 'legal_name': brand_name})

    def public_text(value):
        return escape(REPORT_EMAIL.sub('[correo omitido]', value))

    brand_name = public_text(brand_name)

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, title=f'{brand_name} · Resultados agregados',
                                 leftMargin=44, rightMargin=44, topMargin=46)
    ink = colors.HexColor('#1d2433')
    teal = colors.HexColor('#086e61')
    muted = colors.HexColor('#506078')
    line = colors.HexColor('#dce3ed')
    heading = ParagraphStyle('heading', fontName='Helvetica-Bold', fontSize=23, leading=27, textColor=ink)
    section = ParagraphStyle('section', fontName='Helvetica-Bold', fontSize=13, leading=17, textColor=ink)
    body = ParagraphStyle('body', fontSize=11, leading=16, textColor=ink)
    caption = ParagraphStyle('caption', fontName='Helvetica-Bold', fontSize=9, leading=12, textColor=teal)
    small = ParagraphStyle('small', fontSize=10, leading=14, textColor=muted)
    story = []
    for logo in filter(None, logos):
        image_width, image_height = ImageReader(BytesIO(logo)).getSize()
        scale = min(126 / image_width, 38 / image_height)
        image = Image(BytesIO(logo), image_width * scale, image_height * scale, hAlign='LEFT')
        story += [image, Spacer(1, 12)]
    story += [
        Paragraph(brand_name, caption), Paragraph('Plataforma Hooklight', small), Spacer(1, 8),
        Paragraph('Resultados agregados de campaña', heading), Spacer(1, 22),
        Paragraph('ORGANIZACIÓN', caption), Spacer(1, 5),
        Paragraph(public_text(info['legal_name']), section),
    ]
    if info.get('trade_name') and info['trade_name'] != info['legal_name']:
        story.append(Paragraph(public_text(info['trade_name']), small))
    if info.get('cuit'):
        story.append(Paragraph('CUIT ' + escape(info['cuit']), small))
    story += [Spacer(1, 22), Paragraph('CAMPAÑA', caption), Spacer(1, 5),
              Paragraph(public_text(campaign['name']), section)]
    if campaign['start_date'] and campaign['end_date']:
        story.append(Paragraph(f"{campaign['start_date']:%d/%m/%Y} - {campaign['end_date']:%d/%m/%Y}", small))
    values = (
        ('Participantes únicos', campaign['participants'], '{}'),
        ('Destinatarios únicos con clic', campaign['click_rate'], '{:g} %'),
        ('Mediana de apertura a clic', float(campaign['median']) / 60 if campaign['median'] is not None else None, '{:.1f} min'),
    )
    rows = [[Paragraph(label, body), Paragraph(pattern.format(value).replace('.', ','), section)]
            for label, value, pattern in values if value is not None]
    if rows:
        metrics = Table(rows, colWidths=(document.width * .73, document.width * .27), hAlign='LEFT')
        metrics.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f4f8f8')),
            ('LINEBELOW', (0, 0), (-1, -1), .5, line),
            ('LEFTPADDING', (0, 0), (-1, -1), 14),
            ('TOPPADDING', (0, 0), (-1, -1), 11),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
        ]))
        story += [Spacer(1, 24), metrics]
    story += [Spacer(1, 18), Paragraph('Más productos de Hooklight', section)]
    story += [Paragraph(f'<b>{escape(name)}</b> · {escape(description)}', body)
              for name, description in offer['products']]
    story.append(Paragraph(f"Pedilo a <b>{public_text(offer['partner_name'])}</b> o directamente a Hooklight.", body))
    if offer['partner_email']:
        story.append(Paragraph(escape(offer['partner_email']), small))
    story.append(Paragraph(escape(offer['support_email']), small))
    if offer['web']:
        story.append(Paragraph(escape(offer['web']), small))
    document.build(story)
    return output.getvalue()


def activity(principal, portfolio_id=None):
    if principal.role == 'partner_analyst':
        raise PartnerRepositoryError('La actividad requiere permisos de gestión.', 403)
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        cur.execute("""
          SELECT a.action,a.actor_role,a.occurred_at,a.resource_id,coalesce(c.trade_name,c.legal_name) AS client_name,
            (SELECT m.display_name FROM partner_team_members m WHERE m.app_user_id=a.actor_user_id LIMIT 1) AS actor_name
          FROM partner_audit_logs a LEFT JOIN partner_clients c
          ON c.partner_organization_id=a.partner_organization_id
          AND c.id=coalesce(CASE WHEN a.resource_type='partner_client' THEN a.resource_id END,
            CASE WHEN a.resource_type='partner_authorization' THEN (a.details->>'client_id')::uuid END)
          ORDER BY a.occurred_at DESC,a.id DESC LIMIT 100
        """)
        items = list(cur.fetchall())
        cur.execute('SELECT id,coalesce(trade_name,legal_name) AS name FROM partner_clients')
        clients = list(cur.fetchall())
        for client in clients:
            cur.execute('SELECT organization_id FROM hooklight_partner_client_scope(%s)', (client['id'],))
            scope = cur.fetchone()
            if not scope:
                continue
            with _client_metrics_scope(cur, principal.organization_id, str(scope['organization_id'])):
                cur.execute("""
                  SELECT action,actor_role,occurred_at,NULL::uuid AS resource_id,%s::text AS client_name
                  FROM security_audit_logs
                  WHERE organization_id=%s AND action IN ('campaign_created','campaign_activated',
                    'campaign_deactivated','campaign_results_closed_successfully')
                  ORDER BY occurred_at DESC,id DESC LIMIT 100
                """, (client['name'], scope['organization_id']))
                items.extend(cur.fetchall())
        items.sort(key=lambda item: item['occurred_at'], reverse=True)
        return {'items': items[:100]}


def submit_request(principal, client_id, payload):
    with _partner_cursor(principal) as cur:
        objective = payload.objective
        if 'difficulty' in payload.model_fields_set:
            objective = f'Dificultad sugerida: {payload.difficulty}. ' + objective
        cur.execute('SELECT hooklight_submit_partner_request(%s,%s,%s,%s,%s,%s) AS id',
                    (client_id, payload.idempotency_key, payload.title, payload.start_date, payload.end_date, objective))
        return {'id': cur.fetchone()['id'], 'state': 'pending'}


def update_client_data(principal, client_id, payload):
    with _partner_cursor(principal) as cur:
        cur.execute("""
          UPDATE partner_clients SET contact_name=%s, contact_email=%s, contact_phone=%s, notes=%s, updated_at=now()
          WHERE id=%s RETURNING id::text
        """, (payload.contact_name.strip(), payload.contact_email.strip().lower(),
              payload.contact_phone, payload.notes, client_id))
        result = cur.fetchone()
        if not result:
            raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404)
        _audit(cur, principal, 'partner.client.updated', 'partner_client', str(client_id), {})
        return result


def _send_simulation_email(client, url):
    import html
    import os
    from uuid import uuid4

    from .runtime_config import tracking_base_url
    from .email_transport import capture_email_in_mailpit
    from .models import LocalEmailCaptureRequest

    recipient = (client.get('contact_email') or '').strip()
    if not recipient:
        return False
    company = client.get('trade_name') or client.get('legal_name') or 'tu empresa'
    contact = client.get('contact_name') or 'equipo'
    link = html.escape(tracking_base_url().rstrip('/') + url, quote=True)
    logo, _ = report_logo()
    logo_html = f'<img src="{logo}" alt="Hooklight" width="145">' if logo else '<strong>Hooklight</strong>'
    body = (
        '<div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:24px">'
        + logo_html + '<p><strong>Hooklight</strong></p>'
        + f'<h1>Nueva simulación para {html.escape(company)}</h1>'
        + f'<p>Hola, {html.escape(contact)}:</p>'
        + '<p>Como acordamos, les compartimos el formulario para coordinar una nueva '
          f'simulación de concientización para {html.escape(company)}.</p>'
        + '<p>Al completarlo se renueva la autorización y queda la constancia correspondiente.</p>'
        + f'<p><a href="{link}" style="background:#086e61;color:white;padding:12px 18px;'
          'border-radius:6px;display:inline-block">Completar el formulario</a></p>'
        + '<p>El enlace es personal y vence en 7 días.</p>'
        + '<p>Ante cualquier duda, respondé este correo y te respondemos en menos de 24 hs.</p>'
        + '<p>Equipo de Hooklight · soporte@hooklight.org</p></div>'
    )
    try:
        capture_email_in_mailpit(LocalEmailCaptureRequest(
            delivery_id=uuid4(), from_name='Hooklight', from_email='soporte@hooklight.org',
            to_email=recipient, subject=f'Nueva simulación para {company}', html_body=body),
            os.environ.get('HOOKLIGHT_LOCAL_TRANSPORT_TOKEN'))
        return True
    except Exception:
        # Outside LOCAL/Mailpit the capture transport is unavailable; the copied
        # link still works, so issuing the link must not fail on delivery.
        return False


def partner_renewal_link(principal, client_id, portfolio_id=None):
    import hashlib
    import secrets

    principal = resolve_portfolio(principal, portfolio_id)
    info = detail(principal, client_id)
    client = info['client']
    availability = client.get('renewal_availability')
    if availability == 'running':
        raise PartnerRepositoryError('La empresa tiene una simulación en curso.', 409)
    if availability != 'eligible':
        raise PartnerRepositoryError('Disponible cuando termine la primera simulación.', 409)
    token = secrets.token_urlsafe(32)
    with _partner_cursor(principal) as cur:
        cur.execute('SELECT hooklight_issue_partner_renewal_link(%s, %s) AS result',
                    (client_id, hashlib.sha256(token.encode()).hexdigest()))
        data = cur.fetchone()['result']
    url = '/intake/intake.html#renewal=' + token
    return {'url': url, 'expires_at': data['expires_at'], 'emailed': _send_simulation_email(client, url)}
