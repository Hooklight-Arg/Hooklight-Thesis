"""Aggregate usage for the administrative subscriber directory."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .academy_repository import learning_subject_hash
from .verify_repository import content_hash
from .verify_usage import organization_verify_quotas


PRODUCTS = ('simulation', 'guard', 'verify', 'academy')
MINIMUM_SAMPLE = 5


def _masked(email):
    local, separator, domain = (email or '').partition('@')
    return f'{local[:1]}***@{domain}' if separator and local and domain else None


def load_subscriber_usage(connection, days=30):
    now = datetime.now(timezone.utc)
    local_now = now.astimezone(ZoneInfo('America/Argentina/Buenos_Aires'))
    since = local_now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    rows = connection.execute("""
        SELECT s.id, s.kind, s.organization_id, s.user_id, s.plan_code, s.active,
            s.revision, s.updated_at, s.evaluation, p.name AS plan_name, p.verify_limit, p.verify_window_hours,
            CASE WHEN s.active AND s.plan_code IS NOT NULL THEN
                CASE WHEN hooklight_platform_role(s.user_id)='platform_admin' THEN 'administration'
                     WHEN hooklight_platform_role(s.user_id) IS NOT NULL AND u.unlimited_product_usage THEN 'configured'
                     WHEN s.evaluation THEN 'evaluation'
                     WHEN p.verify_limit IS NULL THEN 'plan' END
            END AS unlimited_reason,
            COALESCE(NULLIF(NULLIF(trim(u.display_name),''),u.email),o.name) AS name, u.email, o.industry, o.cuit,
            COALESCE(products.codes,ARRAY[]::text[]) AS products,
            origins.names AS partner_names, linked.since AS linked_since,
            (SELECT min(a.occurred_at) FROM entitlement_audit a
             WHERE a.resource=s.id::text AND a.action='subscriber_created') AS enrolled_at
        FROM entitlement_subscribers s
        LEFT JOIN entitlement_plans p ON p.code=s.plan_code
        LEFT JOIN app_users u ON u.id=s.user_id
        LEFT JOIN organizations o ON o.id=s.organization_id
        LEFT JOIN LATERAL (
            SELECT array_agg(ep.code ORDER BY ep.code) AS codes
            FROM entitlement_products ep
            WHERE ep.enabled AND (EXISTS (SELECT 1 FROM entitlement_plan_products pp
                WHERE pp.plan_code=s.plan_code AND pp.product_code=ep.code)
                OR (s.plan_code='free' AND ep.code=s.demo_product)
                OR (s.plan_code IS NOT NULL AND s.evaluation AND ep.code IN ('verify','guard','academy')))
        ) products ON true
        LEFT JOIN LATERAL (
            SELECT array_agg(DISTINCT po.name ORDER BY po.name) AS names
            FROM partner_clients pc JOIN organizations po ON po.id=pc.partner_organization_id
            WHERE pc.operational_organization_id=s.organization_id AND hooklight_client_visible(po.id)
        ) origins ON s.kind='company'
        LEFT JOIN LATERAL (
            SELECT min(pc.created_at) AS since FROM partner_clients pc
            WHERE pc.operational_organization_id=s.organization_id
              AND EXISTS (SELECT 1 FROM organizations po WHERE po.id=pc.partner_organization_id AND hooklight_client_visible(po.id))
        ) linked ON s.kind='company'
        WHERE s.organization_id IS NULL OR hooklight_client_visible(o.id)
        ORDER BY lower(COALESCE(NULLIF(u.display_name,u.email),o.name,'')),s.id
    """).fetchall()
    companies = {r['organization_id']: r for r in rows if r['kind'] == 'company'}
    partners = {r['organization_id']: r for r in rows if r['kind'] == 'partner'}
    people = {r['id']: r for r in rows if r['kind'] == 'person'}
    account = {content_hash('subscriber',str(r['id'])):r for r in rows}
    learners = {learning_subject_hash(str(r['user_id'])):r for r in people.values()}
    daily = {product: {} for product in PRODUCTS}
    for r in rows:
        r['usage'] = {product: None for product in PRODUCTS}
        r['last_use'] = None
        r['quota'] = None
        r['academy_percent'] = None
        r['academy_active'] = None
        for product in r['products']:
            if product in r['usage']:
                r['usage'][product] = 0
        if r['kind'] != 'company':
            r['usage']['simulation'] = None
        email = r.pop('email')
        r['masked_email'] = _masked(email)
        if email and r['name'] and email.casefold() in r['name'].casefold():
            r['name'] = None
        r['name'] = r['name'] or 'Sin nombre'
        r['partner_names'] = r['partner_names'] or []

    def add(row, product, day, count, last):
        if not row['active'] or row['usage'][product] is None:
            return
        row['usage'][product] += count
        if last and (not row['last_use'] or last > row['last_use']):
            row['last_use'] = last
        group = daily[product].setdefault(day.isoformat(), {'direct':0, 'partner':0})
        group['partner' if row['partner_names'] else 'direct'] += count

    orgs = list(companies)
    for row in connection.execute("""
        SELECT organization_id,(created_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
            count(*) AS total,max(created_at) AS latest FROM email_ai_analyses
        WHERE organization_id=ANY(%s::uuid[]) AND created_at >= %s GROUP BY 1,2
    """, (orgs,since)).fetchall():
        add(companies[row['organization_id']], 'guard',row['day'],row['total'],row['latest'])
    for row in connection.execute("""
        SELECT subscriber_id,(created_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
            count(*) AS total,max(created_at) AS latest FROM personal_guard_analyses
        WHERE subscriber_id=ANY(%s::uuid[]) AND created_at >= %s GROUP BY 1,2
    """, (list(people),since)).fetchall():
        add(people[row['subscriber_id']], 'guard',row['day'],row['total'],row['latest'])

    for row in connection.execute("""
        SELECT organization_id,(completed_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
            count(*) AS total,max(completed_at) AS latest FROM campaigns
        WHERE organization_id=ANY(%s::uuid[]) AND status='completed' AND completed_at >= %s GROUP BY 1,2
    """,(orgs,since)).fetchall():
        add(companies[row['organization_id']], 'simulation',row['day'],row['total'],row['latest'])

    verify_rows = connection.execute("""
        SELECT v.visitor_hash,(v.created_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
            count(*) FILTER (WHERE v.created_at >= %s) AS total,
            max(v.created_at) FILTER (WHERE v.created_at >= %s) AS latest,
            count(*) FILTER (WHERE v.created_at >= %s AND v.created_at <= %s-make_interval(hours=>p.hours)) AS outside_window,
            count(*) FILTER (WHERE v.created_at > %s-make_interval(hours=>p.hours)) AS quota_used
        FROM verify_consultations v JOIN unnest(%s::text[],%s::integer[]) p(hash,hours) ON p.hash=v.visitor_hash
        WHERE v.created_at >= LEAST(%s,%s-make_interval(hours=>p.hours)) GROUP BY 1,2
    """,(since,since,since,now,now,list(account),[r['verify_window_hours'] or 0 for r in account.values()],since,now)).fetchall()
    for r in rows:
        if r['kind'] == 'person' and 'verify' in r['products'] and r['verify_limit'] and not r['unlimited_reason']:
            r['quota'] = {'used':0,'limit':r['verify_limit'],'renews_at':None,
                          'window_hours':r['verify_window_hours'],'period_outside_window':0}
    for item in verify_rows:
        r=account[item['visitor_hash']]
        if item['total']:
            add(r,'verify',item['day'],item['total'],item['latest'])
        if r['quota']:
            q=r['quota']
            q['period_outside_window'] += item['outside_window']
            q['used'] += item['quota_used']
    for fingerprint, row in account.items():
        q=row['quota']
        if q and q['used']>=q['limit']:
            renewal=connection.execute('''SELECT created_at FROM verify_consultations WHERE visitor_hash=%s
                ORDER BY created_at DESC OFFSET %s LIMIT 1''',(fingerprint,q['limit']-1)).fetchone()
            if renewal:
                q['renews_at']=renewal['created_at']+timedelta(hours=q['window_hours'])
    organization_accounts = {fingerprint: row for fingerprint, row in account.items()
                             if row['organization_id'] and row['active'] and 'verify' in row['products']}
    for fingerprint, current in organization_verify_quotas(connection, organization_accounts).items():
        account[fingerprint]['quota'] = {**current, 'scope': 'person_peak'}

    for item in connection.execute("""
        SELECT organization_id,count(DISTINCT learning_subject_hash) AS people,
            count(DISTINCT learning_subject_hash) FILTER (WHERE completed_at >= %s) AS completed_people,
            count(*) FILTER (WHERE completed_at >= %s) AS completed,
            max(last_attempt_at) AS latest
        FROM academy_organization_progress WHERE organization_id=ANY(%s::uuid[]) AND last_attempt_at >= %s
        GROUP BY 1
    """,(since,since,orgs,since)).fetchall():
        r=companies[item['organization_id']]
        if 'academy' not in r['products']:
            continue
        if item['people'] < MINIMUM_SAMPLE:
            r['usage']['academy']=None
            continue
        r['usage']['academy']=item['completed']
        r['academy_active']=item['people']
        if item['completed_people'] == 0 or item['completed_people'] >= MINIMUM_SAMPLE:
            r['academy_percent']=100*item['completed_people']/item['people']
        if not r['last_use'] or item['latest'] > r['last_use']:
            r['last_use']=item['latest']

    for item in connection.execute("""
        SELECT learner_hash,count(*) FILTER (WHERE completed_at >= %s) AS completed,max(last_attempt_at) AS latest
        FROM academy_personal_progress WHERE learner_hash=ANY(%s::text[]) AND last_attempt_at >= %s GROUP BY 1
    """,(since,list(learners),since)).fetchall():
        r=learners[item['learner_hash']]
        if 'academy' in r['products']:
            r['usage']['academy']=item['completed']
            if not r['last_use'] or item['latest'] > r['last_use']:
                r['last_use']=item['latest']

    measured_academy = [r['organization_id'] for r in companies.values()
                        if r['active'] and r['academy_active']]
    for item in connection.execute("""
        SELECT organization_id,(completed_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,
            count(*) AS total,count(DISTINCT learning_subject_hash) AS people
        FROM academy_organization_progress WHERE organization_id=ANY(%s::uuid[]) AND completed_at >= %s
        GROUP BY 1,2 HAVING count(DISTINCT learning_subject_hash) >= %s
    """,(measured_academy,since,MINIMUM_SAMPLE)).fetchall():
        key=item['day'].isoformat()
        group=daily['academy'].setdefault(key, {'direct':0,'partner':0})
        group['partner' if companies[item['organization_id']]['partner_names'] else 'direct']+=item['total']

    for r in partners.values():
        r['company_count']=r['other_products']=r['simulations']=0
    for item in connection.execute("""
        SELECT DISTINCT partner_organization_id, operational_organization_id FROM partner_clients
        WHERE partner_organization_id=ANY(%s::uuid[]) AND operational_organization_id IS NOT NULL
          AND hooklight_client_visible(operational_organization_id)
    """,(list(partners),)).fetchall():
        partner=partners[item['partner_organization_id']]
        partner['company_count']+=1
        company=companies.get(item['operational_organization_id'])
        if company:
            partner['simulations']+=company['usage']['simulation'] or 0
            partner['other_products']+=int(company['active'] and any(code in company['products'] for code in ('guard','verify','academy')))

    for r in rows:
        usage=[r['usage'][code] for code in r['products'] if code in r['usage']]
        quota = r['quota']
        r['quota_level'] = None
        if quota:
            if quota['used'] >= quota['limit']:
                r['quota_level'] = 'full'
            elif quota['used'] * 5 >= quota['limit'] * 4:
                r['quota_level'] = 'near'
            else:
                r['quota_level'] = 'normal'
        r['near_limit']=r['active'] and r['quota_level'] in ('near', 'full')
        r['unused']=bool(r['kind']!='partner' and days==30 and r['active'] and r['plan_code'] and usage and all(value==0 for value in usage) and not r['last_use'])
        for key in ('user_id','verify_limit','verify_window_hours'):
            r.pop(key)
    return {'subscribers':rows,'daily':daily,'days':days,'period_end':local_now.date()}
