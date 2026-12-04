"""B12 bounded, authorized reads; no commands, providers or session switching."""
from .admin_audit import system_connect as audited_connect
import base64
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
import os
from urllib.parse import quote

from .operator_repository import OperatorRepositoryError
from .organization_visibility import CURRENT_ORGANIZATION_SQL

READ_ROLES = {'platform_admin', 'campaign_manager', 'approver', 'analyst'}
INTERNAL_ROLES = READ_ROLES - {'analyst'}
KINDS = {'organization', 'campaign', 'email', 'revision'}


@contextmanager
def read_cursor(principal, scope):
    if principal.role not in READ_ROLES or (scope == 'global' and
            (principal.role != 'platform_admin' or principal.token_kind != 'user')):
        raise OperatorRepositoryError('No tiene permiso para este alcance.', status_code=403)
    if scope not in {'global', 'organization'} or (scope == 'organization' and not principal.organization_id):
        raise OperatorRepositoryError('El contexto solicitado no está disponible.', status_code=403)
    try:
        import psycopg
        from psycopg.rows import dict_row
        with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
            c.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            c.read_only = True
            with c.cursor() as cur:
                cur.execute('SET LOCAL ROLE hooklight_rls_runtime')
                cur.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.read_scope',%s,true),set_config('hooklight.organization_id',%s,true)",
                            (principal.user_id, scope, '' if scope == 'global' else principal.organization_id))
                cur.execute("SELECT set_config('hooklight.token_kind',%s,true)",(principal.token_kind,))
                cur.execute('SELECT hooklight_read_authority(%s::uuid,%s) AS allowed',
                            (None if scope == 'global' else principal.organization_id, principal.role))
                if not cur.fetchone()['allowed']:
                    raise OperatorRepositoryError('La autoridad de lectura fue revocada.', status_code=403)
                yield cur
    except OperatorRepositoryError:
        raise
    except Exception as exc:
        raise OperatorRepositoryError('No se pudo consultar el recurso autorizado.', status_code=503) from exc


# One resource identity/projection shared by lists, search, detail and activity.
# No documents/recipients or technical provenance masquerading as human names.
CAMPAIGN_METADATA = """jsonb_build_object('is_active',c.is_active,'results_closed_at',c.results_closed_at,
     'tracking_status',c.tracking_status,'execution_mode',c.execution_mode,
     'campaign_goal',c.campaign_goal,'difficulty',c.difficulty,'review_deadline',c.end_date,
     'report_available',c.start_date IS NOT NULL AND c.end_date IS NOT NULL
       AND c.results_closed_at IS NOT NULL AND c.tracking_status='closed')"""


CATALOG = '''WITH orgs AS (
 SELECT o.id,o.name,COALESCE(m.classification,'unclassified') AS classification,
   COALESCE(m.archived,false) AS archived,o.created_at,
   (''' + CURRENT_ORGANIZATION_SQL + ''') AS visible_in_panel,
   COALESCE(v.state,'pending') AS review_state,COALESCE(v.version,1) AS review_version,
   COALESCE(v.waiting_since,o.created_at) AS review_waiting_since FROM organizations o
 LEFT JOIN organization_classifications m ON m.organization_id=o.id
 LEFT JOIN organization_reviews v ON v.organization_id=o.id
 WHERE public.hooklight_client_visible(o.id,true)
), resources AS (
 SELECT 'organization'::text AS kind,o.id::text AS id,o.name,o.id AS organization_id,
   o.name AS organization_name,NULL::text AS campaign_id,NULL::uuid AS email_id,
   NULL::uuid AS revision_id,o.review_state AS state,
   jsonb_build_object('review_version',o.review_version,'created_at',o.created_at) AS metadata FROM orgs o
 UNION ALL
 SELECT 'campaign',c.id,c.name,c.organization_id,o.name,c.id,NULL,NULL,c.status,
   ''' + CAMPAIGN_METADATA + '''
 FROM campaigns c JOIN orgs o ON o.id=c.organization_id
 UNION ALL
 SELECT 'email',e.id::text,e.name,e.organization_id,o.name,e.campaign_id,e.id,NULL,NULL,
   jsonb_build_object('scenario',e.scenario,'origin',e.origin,'version',e.version,'campaign_name',c.name,
     'revision_count',(SELECT count(*) FROM campaign_email_revisions v WHERE v.email_id=e.id),
     'latest_revision_id',(SELECT v.id FROM campaign_email_revisions v WHERE v.email_id=e.id ORDER BY v.number DESC LIMIT 1),
     'approval',(SELECT jsonb_build_object('decision',d.decision) FROM campaign_revision_reviews d
       WHERE d.email_id=e.id AND d.revision_id=(SELECT v.id FROM campaign_email_revisions v WHERE v.email_id=e.id ORDER BY v.number DESC LIMIT 1)
       ORDER BY d.number DESC LIMIT 1))
 FROM campaign_emails e JOIN campaigns c ON (c.organization_id,c.id)=(e.organization_id,e.campaign_id)
 JOIN orgs o ON o.id=e.organization_id
 UNION ALL
 SELECT 'revision',r.id::text,e.name || ' · Revisión ' || r.number,r.organization_id,o.name,
   r.campaign_id,r.email_id,r.id,NULL,
   jsonb_build_object('number',r.number,'email_name',e.name,'campaign_name',
     (SELECT c.name FROM campaigns c WHERE (c.organization_id,c.id)=(r.organization_id,r.campaign_id)),
     'content_hash',r.content_hash,'origin',r.origin,
     'provider',r.provider,'model',r.model,'captured_at',r.captured_at,
     'approval', (SELECT jsonb_build_object('id',v.id,'decision',v.decision,'revision_hash',v.revision_hash)
       FROM campaign_revision_reviews v WHERE v.revision_id=r.id ORDER BY v.number DESC LIMIT 1))
 FROM campaign_email_revisions r JOIN campaign_emails e
 ON (e.organization_id,e.campaign_id,e.id)=(r.organization_id,r.campaign_id,r.email_id)
 JOIN orgs o ON o.id=r.organization_id
), visible AS (
 SELECT r.*,o.classification,o.archived,lower(r.name) AS order_key FROM resources r
 JOIN orgs o ON o.id=r.organization_id
 WHERE (%(internal)s OR r.kind IN ('organization','campaign'))
   AND (%(include_tests)s OR o.classification IN ('operational','unclassified'))
   AND (%(include_archived)s OR o.visible_in_panel)
   AND (%(classification)s::text IS NULL OR o.classification=%(classification)s)
   AND (%(organization_id)s::uuid IS NULL OR r.organization_id=%(organization_id)s::uuid)
   AND (%(campaign_id)s::text IS NULL OR r.campaign_id=%(campaign_id)s)
   AND (%(email_id)s::uuid IS NULL OR r.email_id=%(email_id)s::uuid)
)'''


def parameters(principal, **filters):
    return dict(internal=principal.role in INTERNAL_ROLES, include_tests=False, include_archived=False,
                classification=None, organization_id=None, campaign_id=None, email_id=None, **filters)


def resource(row, principal):
    row = dict(row)
    row.pop('order_key', None)
    row.pop('archived', None)
    row['organization_id'] = str(row['organization_id'])
    for field in ('email_id', 'revision_id'):
        if row.get(field) is not None:
            row[field] = str(row[field])
    base = '/v1/operator/resources'
    plural = {'organization':'organizations','campaign':'campaigns','email':'emails','revision':'revisions'}
    row['canonical_url'] = base + '/' + plural[row['kind']] + '/' + quote(row['id'], safe='')
    row['owner_url'] = base + '/organizations/' + row['organization_id']
    if row.get('campaign_id'):
        row['campaign_url'] = base + '/campaigns/' + quote(row['campaign_id'], safe='')
    row['capabilities'] = {'read_metrics': row['kind'] in {'campaign','email','revision'},
                           'read_content': principal.role in INTERNAL_ROLES,
                           'commands_require_organization_context': True}
    return row


def _fingerprint(principal, scope, filters):
    return hashlib.sha256(json.dumps([principal.user_id,principal.role,scope,
        principal.organization_id if scope=='organization' else None,filters],sort_keys=True,default=str).encode()).hexdigest()


def decode_cursor(value, fingerprint):
    if value is None:
        return None
    try:
        obj = json.loads(base64.urlsafe_b64decode(value + '=' * (-len(value) % 4)))
        if obj['scope'] != fingerprint or len(obj['key']) != 3 or not all(isinstance(v,str) for v in obj['key']):
            raise ValueError()
        return obj['key']
    except Exception as exc:
        raise OperatorRepositoryError('Cursor inválido para estos filtros y alcance.',status_code=422) from exc


def _page(cur, source, params, principal, scope, fingerprint, *, limit, cursor, descending=False, pending_counts=False):
    key = decode_cursor(cursor, fingerprint)
    params = {**params,'limit':limit+1,'key':key[0] if key else None,
              'kind_key':key[1] if key else '', 'id_key':key[2] if key else ''}
    op, direction = ('<','DESC') if descending else ('>','ASC')
    groups = """(SELECT count(DISTINCT CASE
      WHEN kind='request' AND metadata->>'review_purpose' IN ('partner_campaign','partner_plan') THEN 'partner-request:'||id
      WHEN kind IN ('organization','intake','request') THEN 'organization:'||COALESCE(organization_id::text,kind||':'||id)
      WHEN kind='revision' OR reason='campaign_schedule_review' OR
           (reason='live_test_attention' AND state IN ('accepted_unconfirmed','failed_or_uncertain'))
        THEN 'campaign:'||organization_id::text||':'||campaign_id END) FROM filtered)""" if pending_counts else 'NULL'
    cur.execute(source + f''', page AS (
      SELECT * FROM filtered WHERE (%(key)s::text IS NULL OR
        (order_key,kind,id) {op} (%(key)s,%(kind_key)s,%(id_key)s))
      ORDER BY order_key {direction},kind {direction},id {direction} LIMIT %(limit)s
    ) SELECT jsonb_build_object('total',(SELECT count(*) FROM filtered),'group_total',{groups},
      'items',COALESCE((SELECT jsonb_agg(to_jsonb(p) ORDER BY order_key {direction},kind {direction},id {direction}) FROM page p),'[]')) AS result''',params)
    result = cur.fetchone()['result']
    rows = result['items']
    next_cursor = None
    if len(rows)>limit:
        last = rows[limit-1]
        next_cursor = base64.urlsafe_b64encode(json.dumps({'scope':fingerprint,
            'key':[last['order_key'],last['kind'],last['id']]}).encode()).decode().rstrip('=')
    return {'scope':scope,'items':rows[:limit],'total':result['total'],
            **({'group_total':result['group_total'],'count_unit':'source_records'} if pending_counts else {}),
            'limit':limit,'next_cursor':next_cursor}


def list_resources(principal, *, scope, kind=None, search='', state=None, limit=50, cursor=None, **filters):
    if kind not in KINDS | {None}:
        raise OperatorRepositoryError('Tipo de recurso inválido.',status_code=422)
    if principal.role=='analyst' and kind in {'email','revision'}:
        raise OperatorRepositoryError('El rol analyst sólo permite campañas y resultados.',status_code=403)
    params=parameters(principal)
    params.update(filters, kind=kind,search=search,state=state)
    fingerprint=_fingerprint(principal,scope,params)
    with read_cursor(principal,scope) as cur:
        result=_page(cur,CATALOG+''', filtered AS (SELECT * FROM visible
            WHERE (%(kind)s::text IS NULL OR kind=%(kind)s)
              AND (strpos(lower(name),lower(%(search)s))>0
                OR strpos(lower(organization_name),lower(%(search)s))>0
                OR strpos(lower(COALESCE(metadata->>'campaign_name','')),lower(%(search)s))>0)
              AND (%(state)s::text IS NULL OR state=%(state)s
                OR (%(state)s='active' AND kind='campaign' AND (metadata->>'is_active')::boolean)
                OR (%(state)s='preparation' AND kind='campaign' AND state='draft' AND NOT (metadata->>'is_active')::boolean AND metadata->>'results_closed_at' IS NULL)
                OR (%(state)s='pending' AND kind='email' AND (metadata->>'revision_count')::int>0
                    AND (metadata->'approval'->>'decision' IS NULL OR metadata->'approval'->>'decision'='correction_requested'))
                OR (%(state)s='closed' AND kind='campaign' AND metadata->>'results_closed_at' IS NOT NULL)))''',
            params,principal,scope,fingerprint,limit=limit,cursor=cursor)
    result['items']=[resource(r,principal) for r in result['items']]
    return result


def resolve(cur, principal, kind, identity, *, organization_id=None, campaign_id=None, email_id=None):
    if principal.role=='analyst' and kind in {'email','revision'}:
        raise OperatorRepositoryError('El contenido requiere permiso interno.',status_code=403)
    params=parameters(principal)
    params.update(include_tests=True,include_archived=True,kind=kind,identity=str(identity))
    cur.execute(CATALOG+''' SELECT * FROM visible WHERE kind=%(kind)s AND id=%(identity)s''',params)
    row=cur.fetchone()
    if not row or any(expected is not None and str(row[field])!=str(expected)
            for field,expected in [('organization_id',organization_id),('campaign_id',campaign_id),('email_id',email_id)]):
        raise OperatorRepositoryError('Recurso inexistente o ownership incompatible.',status_code=404)
    return row


def tenant_cursor(cur, principal, row):
    # Only after authorized resolution. No session mutation or synthetic tenant.
    cur.execute("SELECT set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_id',%s,true)",
                (str(row['organization_id']),))
    return replace(principal,organization_id=str(row['organization_id']),organization_name=row['organization_name'])


def detail(principal, kind, identity, *, scope, metrics=False, **ownership):
    with read_cursor(principal,scope) as cur:
        row=resolve(cur,principal,kind,identity,**ownership)
        result=resource(row,principal)
        actor=tenant_cursor(cur,principal,row)
        if kind=='email':
            from .campaign_reviews import _effective_review
            review=_effective_review(cur,row['email_id'])
            result['effective_approval']={k:review[k] for k in ('review_id','revision_id','revision_hash')} if review else None
        if metrics and row['campaign_id']:
            from .campaign_metrics import load_metrics
            result['metrics']=load_metrics(cur,actor,row['campaign_id'],
                email_id=row['email_id'],revision_id=row['revision_id'])
        if kind=='campaign':
            result['report']={'available': row['metadata']['report_available'],
                'url': '/v1/operator/resources/campaigns/'+quote(row['id'],safe='')+'/report.pdf',
                'individual_detail': False}
    return result


def summary(principal, *, scope, **filters):
    params=parameters(principal); params.update(filters)
    with read_cursor(principal,scope) as cur:
        cur.execute(CATALOG+''' SELECT kind,count(*) AS count FROM visible GROUP BY kind ORDER BY kind''',params)
        counts={r['kind']:r['count'] for r in cur.fetchall()}
        cur.execute(CATALOG+''' SELECT
            count(*) FILTER (WHERE c.is_active) AS active,
            count(*) FILTER (WHERE c.status='draft' AND NOT c.is_active AND c.results_closed_at IS NULL) AS preparation,
            count(*) FILTER (WHERE c.results_closed_at IS NOT NULL) AS closed
            FROM campaigns c JOIN visible v ON v.kind='campaign' AND v.id=c.id AND v.organization_id=c.organization_id''',params)
        campaign_counts=dict(cur.fetchone())
        cur.execute('SELECT CURRENT_TIMESTAMP AS updated_at')
        updated_at=cur.fetchone()['updated_at']
    return {'scope':scope,'counts':{k:counts.get(k,0) for k in sorted(KINDS)
            if principal.role in INTERNAL_ROLES or k in {'organization','campaign'}},
            'campaign_states':campaign_counts,'updated_at':updated_at,
            'metric_contract':'hooklight.metrics.v1','campaign_metrics':'canonical campaign detail',
            'cross_campaign_unique_recipients':None}


def activity_context(details):
    """Only presentation facts, never free-text notes, addresses or command payloads."""
    if not isinstance(details,dict):
        return {}
    context={}
    for key in ('recipient_count','persisted','intentions','stopped_deliveries','brands','systems_for_organization'):
        value=details.get(key)
        if isinstance(value,int) and not isinstance(value,bool) and 0<=value<=1000000:
            context[key]=value
    if isinstance(details.get('draft_ids'),list):
        context['draft_count']=len(details['draft_ids'])
    for key in ('previous_name','name'):
        value=details.get(key)
        if isinstance(value,str) and value.strip():
            context[key]=value.strip()[:240]
    if details.get('choice') in ('database','excel'):
        context['choice']=details['choice']
    return context


def activity(principal, *, scope, limit=50, cursor=None, **filters):
    if principal.role not in INTERNAL_ROLES:
        raise OperatorRepositoryError('La auditoría requiere permiso interno.',status_code=403)
    params=parameters(principal); params.update(filters)
    params['request_details'] = scope == 'global' and principal.role == 'platform_admin' and principal.token_kind == 'user'
    with read_cursor(principal,scope) as cur:
        result=_page(cur,CATALOG+''', filtered AS (
          SELECT 'activity'::text AS kind,a.id::text AS id,a.occurred_at,
            to_char(a.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US') AS order_key,
            a.action,a.actor_role,a.organization_id,o.name AS organization_name,
            a.resource_type,a.details AS event_facts,
            COALESCE((SELECT to_jsonb(r)-'order_key' FROM visible r WHERE r.organization_id=a.organization_id AND (
              (r.kind=a.resource_type AND r.id=a.resource_id)
              OR (r.kind='email' AND a.resource_type='campaign_email' AND r.id=a.resource_id)
              OR (r.kind='revision' AND a.resource_type='campaign_email_revision' AND r.id=a.resource_id)
              OR (r.kind='campaign' AND r.id=a.details->>'campaign_id'))
              ORDER BY (r.id=a.resource_id) DESC,r.kind,r.id LIMIT 1),
              (SELECT jsonb_build_object('kind','request','id',i.id::text,
                'name','Solicitud de ' || o.name,'organization_id',i.organization_id,
                'organization_name',o.name,'state',i.state)
               FROM institutional_requests i WHERE %(request_details)s AND a.resource_type='intake_submission'
                 AND i.id::text=a.resource_id AND i.organization_id=a.organization_id),
              (SELECT jsonb_build_object('kind','intake','id',i.id::text,
                'name','Solicitud de ' || o.name,'organization_id',i.organization_id,
                'organization_name',o.name,'state',i.operator_review_status)
               FROM intake_submissions i WHERE a.resource_type='intake_submission'
                 AND i.id::text=a.resource_id AND i.organization_id=a.organization_id)) AS resource
          FROM security_audit_logs a JOIN orgs o ON o.id=a.organization_id
          WHERE EXISTS(SELECT 1 FROM visible r WHERE r.organization_id=a.organization_id)
            AND (%(campaign_id)s::text IS NULL OR a.resource_id=%(campaign_id)s OR a.details->>'campaign_id'=%(campaign_id)s)
          UNION ALL
          SELECT 'activity',a.id::text,a.occurred_at,
            to_char(a.occurred_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'),
            a.action,a.actor_role,a.organization_id,o.name,a.resource_type,a.details,NULL::jsonb
          FROM security_audit_logs a JOIN organizations o ON o.id=a.organization_id
          JOIN organization_classifications m ON m.organization_id=o.id
          WHERE (m.deleted_at IS NOT NULL OR m.purged_at IS NOT NULL)
            AND a.resource_type='organization'
            AND a.action IN ('organization_archive','organization_restore','organization_trash','organization_purge')
            AND %(include_archived)s
            AND (%(include_tests)s OR m.classification IN ('operational','unclassified'))
            AND (%(classification)s::text IS NULL OR m.classification=%(classification)s)
            AND (%(organization_id)s::uuid IS NULL OR o.id=%(organization_id)s::uuid)
            AND %(campaign_id)s::text IS NULL AND %(email_id)s::uuid IS NULL
        )''',params,principal,scope,_fingerprint(principal,scope,{'activity':params}),
            limit=limit,cursor=cursor,descending=True)
    for item in result['items']:
        item.pop('order_key'); item['organization_id']=str(item['organization_id'])
        item['event_context']=activity_context(item.pop('event_facts',None))
        if item['resource']:
            row = item['resource']
            if row['kind'] in {'request','intake'}:
                row['organization_id'] = str(row['organization_id'])
                row['canonical_url'] = ('/v1/operator/requests/' if row['kind']=='request' else '/v1/operator/resources/intakes/') + row['id']
            else:
                item['resource']=resource(row,principal)
    return result


def pending(principal, *, scope, limit=50, cursor=None, kind=None, reason=None, include_requests=False, **filters):
    if principal.role not in INTERNAL_ROLES:
        raise OperatorRepositoryError('Los pendientes requieren permiso interno.',status_code=403)
    params=parameters(principal); params.update(filters, pending_kind=kind, pending_reason=reason,
        include_organization_reviews=principal.role=='platform_admin' and principal.token_kind=='user',
        include_requests=include_requests and scope=='global' and principal.role=='platform_admin')
    requests = '''UNION ALL
          SELECT 'request',i.id::text,i.payload->>'organization_name',i.organization_id,
            i.payload->>'organization_name',NULL,NULL,NULL,i.state,
            jsonb_build_object('version',i.version,'review_deadline',i.payload->>'allowed_end_date',
              'campaign_title',i.payload->>'campaign_title', 'review_purpose',CASE WHEN i.payload ? '_partner_plan' THEN 'partner_plan' WHEN i.payload ? '_partner_campaign' THEN 'partner_campaign' WHEN i.payload ? '_renewal' THEN 'authorization_renewal' ELSE 'new_organization' END),NULL,false,'','institutional_request_review',
            CASE WHEN i.state='correction_requested' THEN
              (SELECT max(d.created_at) FROM institutional_request_decisions d
                WHERE d.request_id=i.id AND d.decision='correction_requested') ELSE i.created_at END,
            CASE WHEN i.state='correction_requested' THEN 'correction_requested' ELSE 'request_received' END
          FROM institutional_requests i
          WHERE (i.state IN ('pending','correction_requested') OR (i.state='approved' AND NOT (i.payload ?| ARRAY['_partner_campaign','_partner_plan'])))
            AND %(organization_id)s::uuid IS NULL AND %(campaign_id)s::text IS NULL
            AND %(email_id)s::uuid IS NULL AND %(classification)s::text IS NULL
    ''' if params['include_requests'] else ''
    with read_cursor(principal,scope) as cur:
        result=_page(cur,CATALOG+''', campaign_queue_status AS MATERIALIZED (
          SELECT r.id,r.organization_id,s.* FROM visible r
          CROSS JOIN LATERAL hooklight_pending_campaign_status(r.organization_id,r.id) s WHERE r.kind='campaign'
        ), candidates AS (
          SELECT r.*, 'editorial_review_pending'::text AS reason,
            CASE WHEN r.metadata->'approval'->>'decision'='correction_requested'
              THEN (SELECT v.reviewed_at FROM campaign_revision_reviews v
                WHERE v.revision_id=r.revision_id ORDER BY v.number DESC LIMIT 1)
              ELSE (r.metadata->>'captured_at')::timestamptz END AS waiting_since,
            CASE WHEN r.metadata->'approval'->>'decision'='correction_requested'
              THEN 'correction_requested' ELSE 'revision_captured' END AS waiting_since_basis
          FROM visible r
          JOIN campaigns c ON (c.organization_id,c.id)=(r.organization_id,r.campaign_id)
          WHERE r.kind='revision' AND r.metadata->>'origin'<>'legacy_snapshot'
            AND c.status='draft' AND NOT c.is_active AND c.results_closed_at IS NULL
            AND c.execution_mode='local_safe'
            AND NOT EXISTS(SELECT 1 FROM campaign_email_revisions newer
              WHERE newer.email_id=r.email_id AND newer.number>(r.metadata->>'number')::int)
            AND (r.metadata->'approval' IS NULL OR r.metadata->'approval'='null'::jsonb
                 OR r.metadata->'approval'->>'decision'='correction_requested')
          UNION ALL
          -- Editorial approval does not finish review: keep the campaign until
          -- its current, explicitly selected revisions have a confirmed agenda.
          SELECT r.*, 'campaign_schedule_review'::text,
            (SELECT min(v.captured_at) FROM campaign_email_revisions v
             WHERE (v.organization_id,v.campaign_id)=(r.organization_id,r.campaign_id)
               AND v.origin<>'legacy_snapshot'), 'campaign_prepared'
          FROM visible r JOIN campaigns c ON (c.organization_id,c.id)=(r.organization_id,r.campaign_id)
          JOIN campaign_queue_status s ON (s.organization_id,s.id)=(r.organization_id,r.id)
          WHERE r.kind='campaign' AND c.status='draft' AND NOT c.is_active
            AND c.results_closed_at IS NULL AND c.execution_mode='local_safe'
            AND EXISTS(SELECT 1 FROM campaign_email_revisions v
              WHERE (v.organization_id,v.campaign_id)=(r.organization_id,r.campaign_id) AND v.origin<>'legacy_snapshot')
            AND s.schedule_review AND s.attention_state IS NULL
          UNION ALL
          SELECT r.*,o.classification,o.archived,lower(r.name),'organization_review',
            o.review_waiting_since,'organization_created'
          FROM resources r JOIN orgs o ON o.id=r.organization_id
          WHERE r.kind='organization' AND r.state<>'approved' AND %(include_organization_reviews)s
            AND (%(include_archived)s OR NOT COALESCE(o.archived,false))
            AND (%(organization_id)s::uuid IS NULL OR r.organization_id=%(organization_id)s::uuid)
            AND %(campaign_id)s::text IS NULL AND %(email_id)s::uuid IS NULL
            AND (%(classification)s::text IS NULL OR o.classification=%(classification)s)
          UNION ALL
          SELECT r.kind,r.id,r.name,r.organization_id,r.organization_name,r.campaign_id,r.email_id,r.revision_id,
            s.attention_state,r.metadata,r.classification,r.archived,r.order_key,'live_test_attention',
            s.attention_since,'attention_state_entered'
          FROM visible r JOIN campaign_queue_status s ON (s.organization_id,s.id)=(r.organization_id,r.id)
          WHERE r.kind='campaign' AND s.attention_state IS NOT NULL
          UNION ALL
          SELECT 'intake',i.id::text,o.name || ' · Solicitud',i.organization_id,o.name,NULL,NULL,NULL,
            i.operator_review_status,jsonb_build_object('review_deadline',i.payload->>'allowed_end_date',
              'review_purpose',CASE WHEN i.payload ? '_renewal' THEN 'authorization_renewal' ELSE 'new_organization' END),o.classification,o.archived,lower(o.name || ' · Solicitud'),'intake_review',
            CASE WHEN i.operator_review_status='correction_requested' THEN i.operator_reviewed_at ELSE i.created_at END,
            CASE WHEN i.operator_review_status='correction_requested' THEN 'correction_requested' ELSE 'request_received' END
          FROM intake_submissions i JOIN orgs o ON o.id=i.organization_id
          WHERE i.operator_review_status IN ('pending','correction_requested')
            AND EXISTS(SELECT 1 FROM visible v WHERE v.organization_id=i.organization_id)
            AND %(campaign_id)s::text IS NULL AND %(email_id)s::uuid IS NULL
        '''+requests+'''), filtered AS (SELECT kind,id,name,organization_id,organization_name,campaign_id,email_id,revision_id,
            state,metadata,classification,archived,reason,waiting_since,waiting_since_basis,
            CASE WHEN kind IN ('revision','campaign') THEN
              (SELECT c.end_date::text FROM campaigns c WHERE (c.organization_id,c.id)=(candidates.organization_id,candidates.campaign_id))
              ELSE metadata->>'review_deadline' END AS review_deadline,
            COALESCE(to_char(waiting_since AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US'),'') AS order_key
          FROM candidates WHERE
            (%(pending_kind)s::text IS NULL OR kind=%(pending_kind)s)
            AND (%(pending_reason)s::text IS NULL OR reason=%(pending_reason)s))''',params,principal,scope,
            _fingerprint(principal,scope,{'pending_groupable_v3':params}),limit=limit,cursor=cursor,pending_counts=True)
    for r in result['items']:
        # Missing historical evidence cannot silently become a fabricated date/order.
        if r['waiting_since'] is None:
            raise OperatorRepositoryError('Un pendiente no conserva su fecha de espera. No se puede confirmar el orden por antigüedad.',status_code=503)
        if r['kind'] in {'intake','request'}:
            r.pop('order_key'); r.pop('archived')
            if r['organization_id'] is not None:r['organization_id']=str(r['organization_id'])
            r['canonical_url']=('/v1/operator/requests/' if r['kind']=='request' else '/v1/operator/resources/intakes/')+r['id']
        else:
            r.update(resource(r,principal))
    return result


def intake_detail(principal, identity, *, scope, organization_id=None):
    if principal.role not in INTERNAL_ROLES:
        raise OperatorRepositoryError('La solicitud requiere permiso interno.',status_code=403)
    with read_cursor(principal,scope) as cur:
        cur.execute('''SELECT i.id::text,i.organization_id::text,o.name AS organization_name,
            i.operator_review_status AS state,i.processing_status,i.created_at
            FROM intake_submissions i JOIN organizations o ON o.id=i.organization_id WHERE i.id=%s::uuid''',(str(identity),))
        row=cur.fetchone()
        if not row or (organization_id and row['organization_id']!=str(organization_id)):
            raise OperatorRepositoryError('Solicitud inexistente o ownership incompatible.',status_code=404)
    return {**row,'kind':'intake','canonical_url':'/v1/operator/resources/intakes/'+row['id']}


def report(principal, campaign_id, *, scope, organization_id=None):
    with read_cursor(principal,scope) as cur:
        row=resolve(cur,principal,'campaign',campaign_id,organization_id=organization_id)
        actor=tenant_cursor(cur,principal,row)
    # Existing report authority/closure/aggregate-only contract remains decisive.
    from .final_report import load_campaign_final_report, build_campaign_final_report_pdf
    return build_campaign_final_report_pdf(load_campaign_final_report(campaign_id,actor))
