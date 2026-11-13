"""Allowlisted Partner projections over the existing tenant and metrics contracts."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timezone
from io import BytesIO
from statistics import mean
from textwrap import wrap
from uuid import UUID

from pydantic import Field, model_validator

from .campaign_metrics import metric_percent
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from .domain_contracts import Contract
from .metric_cohort import cohort_sql, parameters
from .operator_metrics import EPOCH
from .partner_repository import PartnerRepositoryError, _audit, _partner_cursor, load_partner_overview
from .entitlements import database as verify_database
from .verify_repository import content_hash

MINIMUM_SAMPLE = 5
PREPARATION = {'pending', 'draft', 'approved', 'scheduled'}
MANAGERS = {'partner_manager', 'partner_admin'}


class PartnerCampaignRequest(Contract):
    idempotency_key: UUID
    title: str = Field(min_length=3, max_length=120)
    start_date: date
    end_date: date
    objective: str = Field(default='', max_length=1000)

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
    yield
    cur.execute("SELECT set_config('hooklight.organization_id',%s,true)", (portfolio_id,))


def _report_results(cur, owner):
    cur.execute("""
      SELECT c.id,c.name,c.status AS state,c.start_date,c.end_date,
       COALESCE(c.results_closed_at,c.completed_at,c.end_date,c.start_date,c.created_at) AS date,
       r.median_open_to_click_seconds AS median,
       (c.results_closed_at IS NOT NULL AND c.tracking_status='closed') AS report_ready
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
    for campaign in campaigns:
        fact = facts.get(campaign['id'])
        can_show = fact and fact['sent'] >= MINIMUM_SAMPLE and campaign['state'] == 'completed'
        campaign.update(
            participants=fact['people'] if can_show and fact['people'] >= MINIMUM_SAMPLE else None,
            click_rate=metric_percent(fact['clicked'], fact['sent']) if can_show else None,
            median=campaign['median'] if can_show else None,
            report_ready=bool(can_show and campaign['report_ready']),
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
    if 0 < usage['academy_active'] < MINIMUM_SAMPLE:
        usage['academy'] = usage['academy_active'] = None
    return usage


def _client_results(cur, principal, client_id):
    cur.execute('SELECT * FROM hooklight_partner_client_scope(%s)', (client_id,))
    scope = cur.fetchone()
    if not scope:
        return {'plan': None, 'campaigns': [], 'usage': dict(guard=None, verify=None, academy=None, academy_active=None)}
    verify = None
    if scope['subscription_id']:
        account = content_hash('subscriber', str(scope['subscription_id']))
        # Verify stores an HMAC per subscription. Resolve the subscription
        # inside Partner RLS before using Verify's existing database boundary.
        with verify_database() as verify_connection:
            verify = verify_connection.execute("""
                SELECT count(*) AS total FROM verify_consultations
                WHERE visitor_hash=%s AND created_at>=now()-interval '30 days'
            """, (account,)).fetchone()['total']
    owner = str(scope['organization_id'])
    with _client_metrics_scope(cur, principal.organization_id, owner):
        campaigns = _report_results(cur, owner)
        usage = _product_counts(cur, owner)
    return {'plan': scope['plan'], 'campaigns': campaigns, 'usage': {**usage, 'verify': verify}}


def overview(principal, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    data = load_partner_overview(principal)
    with _partner_cursor(principal) as cur:
        cur.execute("""
          SELECT client_id::text, min(valid_until) AS valid_until
          FROM partner_client_authorizations
          WHERE status='approved' AND product_code='simulator' AND CURRENT_DATE BETWEEN valid_from AND valid_until
          GROUP BY client_id
        """)
        authorizations = {row['client_id']: row['valid_until'] for row in cur.fetchall()}
        for client in data['clients']:
            client.update(_client_results(cur, principal, client['id']))
            if principal.role != 'partner_analyst':
                client['simulator_valid_until'] = authorizations.get(client['id'])
        cur.execute('SELECT id::text,client_id::text,state,title,created_at FROM hooklight_partner_requests()')
        requests = list(cur.fetchall())
    rates = [[c['click_rate'] for c in client['campaigns'] if c['click_rate'] is not None] for client in data['clients']]
    current = [values[0] for values in rates if values]
    comparable = [values for values in rates if len(values) > 1]
    campaigns = [campaign for client in data['clients'] for campaign in client['campaigns']]
    data['metrics'].update(
        running=sum(c['state']=='running' for c in campaigns),
        preparation=sum(c['state'] in PREPARATION for c in campaigns),
        click_rate=round(mean(current), 2) if current else None,
        click_delta=round(mean(values[0]-values[1] for values in comparable), 2) if comparable else None,
        analyses=sum((client['usage'][product] or 0) for client in data['clients'] for product in ('guard', 'verify')),
    )
    return {**data, 'requests': requests, 'read_only': principal.role == 'platform_admin'}


def detail(principal, client_id, portfolio_id=None):
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        _client(cur, client_id)
    data = overview(principal, principal.organization_id)
    client = next((item for item in data['clients'] if item['id'] == str(client_id)), None)
    if not client:
        raise PartnerRepositoryError('Cliente no disponible en esta cartera.', 404)
    return {
        'client': client,
        'requests': [item for item in data['requests'] if item['client_id'] == str(client_id)],
        'authorizations': [item for item in data['authorizations'] if item['client_id'] == str(client_id)],
    }


def aggregate_report(principal, client_id, campaign_id, portfolio_id=None):
    info = detail(principal, client_id, portfolio_id)['client']
    campaign = next((c for c in info['campaigns'] if c['id'] == campaign_id and c['report_ready']), None)
    if not campaign:
        raise PartnerRepositoryError('Informe no disponible.', 404)
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=A4)
    document.setTitle('Hooklight · Resultados agregados')
    document.setFillColor(colors.HexColor('#086e61'))
    document.setFont('Helvetica-Bold', 18)
    document.drawString(45, 788, 'Hooklight Partner · Resultados agregados')
    text = document.beginText(45, 750)
    text.setFillColor(colors.HexColor('#1d2433'))
    text.setFont('Helvetica', 12)
    text.setLeading(22)
    lines = (
        info['trade_name'] or info['legal_name'],
        campaign['name'],
        f"Período: {campaign['start_date']:%d/%m/%Y} – {campaign['end_date']:%d/%m/%Y}" if campaign['start_date'] and campaign['end_date'] else '',
        f"Participantes únicos: {campaign['participants']}" if campaign['participants'] is not None else '',
        f"Destinatarios únicos con clic: {campaign['click_rate']:g} %" if campaign['click_rate'] is not None else '',
        f"Mediana apertura → clic: {float(campaign['median']) / 60:.1f} min" if campaign['median'] is not None else '',
    )
    for line in lines:
        for part in wrap(line.replace('→', 'a'), 74):
            text.textLine(part)
    document.drawText(text)
    document.save()
    return output.getvalue()


def activity(principal, portfolio_id=None):
    if principal.role == 'partner_analyst':
        raise PartnerRepositoryError('La actividad requiere permisos de gestión.', 403)
    principal = resolve_portfolio(principal, portfolio_id)
    with _partner_cursor(principal) as cur:
        cur.execute("""
          SELECT a.action,a.actor_role,a.occurred_at,coalesce(c.trade_name,c.legal_name) AS client_name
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
                  SELECT action,actor_role,occurred_at,%s::text AS client_name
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
        cur.execute('SELECT hooklight_submit_partner_request(%s,%s,%s,%s,%s,%s) AS id',
                    (client_id, payload.idempotency_key, payload.title, payload.start_date, payload.end_date, payload.objective))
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
