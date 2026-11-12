"""Aggregate campaign comparison. Tenant evidence is read only after scoped resolution."""
from collections import Counter
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from .auth import require_operator_read_access
from .canonical_api import result
from .canonical_reads import read_cursor
from .organization_visibility import CURRENT_ORGANIZATION_SQL

router = APIRouter()
State = Literal['running', 'draft', 'approved', 'scheduled', 'completed', 'cancelled']
Sort = Literal['newest', 'oldest', 'clicks_desc', 'clicks_asc', 'opens_desc', 'opens_asc', 'participants_desc', 'participants_asc']
STAGES = {'running': 0, 'draft': 1, 'approved': 1, 'scheduled': 1, 'completed': 2, 'cancelled': 2}

# Same accepted population/window as B11: union of recipients, never sum of Emails.
# No global grants for participants/events/deliveries, and no raw identities in responses.
EVIDENCE = '''WITH cs AS (
 SELECT id,organization_id,authorization_id,start_date,
 COALESCE(results_closed_at,LEAST(results_close_at,CURRENT_TIMESTAMP),CURRENT_TIMESTAMP) AS observed_until,
 status FROM campaigns WHERE organization_id=%s::uuid
), latest AS (
 SELECT DISTINCT ON (s.email_id) s.* FROM campaign_email_recipient_sets s
 JOIN cs ON cs.id=s.campaign_id AND cs.organization_id=s.organization_id
 ORDER BY s.email_id,s.version DESC
), people AS (
 SELECT cs.id AS campaign_id,m.participant_id FROM cs JOIN latest s ON s.campaign_id=cs.id
 JOIN campaign_email_recipient_members m ON (m.set_id,m.set_version)=(s.id,s.version)
 WHERE m.recipient_type='individual'
 UNION
 SELECT cs.id,p.id FROM cs JOIN participants p ON p.organization_id=cs.organization_id
 AND p.intake_submission_id=cs.authorization_id AND p.consent
 WHERE p.recipient_type='individual' AND NOT EXISTS(SELECT 1 FROM latest s WHERE s.campaign_id=cs.id)
), delivery_flags AS (
 SELECT d.campaign_id,d.participant_id,d.recipient_type,d.recipient_key,d.sent_at,
 (d.sent_at BETWEEN cs.start_date AND cs.observed_until OR COALESCE(bool_or(e.event_type='sent'
 AND e.event_at BETWEEN cs.start_date AND cs.observed_until),false)) AS accepted,
 COALESCE(bool_or(e.event_type IN ('open','click') AND e.event_at BETWEEN cs.start_date AND cs.observed_until),false) AS opened,
 COALESCE(bool_or(e.event_type='click' AND e.event_at BETWEEN cs.start_date AND cs.observed_until),false) AS clicked,
 LEAST(d.sent_at,min(e.event_at) FILTER(WHERE e.event_type='sent')) AS first_sent
 FROM cs JOIN campaign_delivery_attribution d ON d.campaign_id=cs.id AND d.organization_id=cs.organization_id
 LEFT JOIN campaign_event_attribution e ON e.campaign_id=d.campaign_id AND e.organization_id=d.organization_id
 AND e.delivery_id=d.delivery_id
 GROUP BY d.campaign_id,d.delivery_id,d.participant_id,d.recipient_type,d.recipient_key,d.sent_at,cs.start_date,cs.observed_until
), totals AS (
 SELECT campaign_id,count(*) AS deliveries,
 count(DISTINCT participant_id) FILTER(WHERE recipient_type='individual') AS people,
 count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE accepted) AS sent,
 count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE accepted AND opened) AS opened,
 count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE accepted AND clicked) AS clicked,
 min(first_sent) AS first_sent FROM delivery_flags GROUP BY campaign_id
)
SELECT cs.id,
 CASE WHEN cs.status IN ('running','completed','cancelled') AND COALESCE(t.deliveries,0)>0 THEN t.people
 ELSE (SELECT count(DISTINCT p.participant_id) FROM people p WHERE p.campaign_id=cs.id) END AS participants,
 CASE WHEN cs.status IN ('running','completed') THEN round(t.clicked*100.0/nullif(t.sent,0),2) END AS click_rate,
 CASE WHEN cs.status IN ('running','completed') THEN round(t.opened*100.0/nullif(t.sent,0),2) END AS open_rate,
 t.first_sent FROM cs LEFT JOIN totals t ON t.campaign_id=cs.id'''


def directory(principal, *, scope, search='', organization_id=None, states=(), sort='newest', limit=15, offset=0):
    with read_cursor(principal, scope) as cur:
        cur.execute('''SELECT c.id,c.name,c.status AS state,c.organization_id::text,o.name AS organization_name,
          o.industry,c.created_at AT TIME ZONE 'UTC' AS created_at,c.start_date,c.started_at,c.completed_at,c.results_closed_at,c.deactivated_at
          FROM campaigns c JOIN organizations o ON o.id=c.organization_id
          LEFT JOIN organization_classifications m ON m.organization_id=o.id
          WHERE ''' + CURRENT_ORGANIZATION_SQL + ''' ORDER BY c.id''')
        inventory = [dict(r) for r in cur.fetchall()]
        organizations = sorted({(r['organization_id'], r['organization_name']) for r in inventory}, key=lambda r: r[1].casefold())
        rows = [r for r in inventory if (not organization_id or r['organization_id'] == str(organization_id))
                and (not states or r['state'] in states)
                and search.casefold() in (r['name']+' '+r['organization_name']+' '+(r['industry'] or '')).casefold()]
        for owner in sorted({r['organization_id'] for r in rows}):
            # Resolution above used the authenticated RLS authority in one read-only transaction.
            cur.execute("SELECT set_config('hooklight.read_scope','organization',true),set_config('hooklight.organization_id',%s,true)", (owner,))
            cur.execute(EVIDENCE, (owner,))
            facts = {r['id']: dict(r) for r in cur.fetchall()}
            for row in rows:
                if row['organization_id'] == owner:
                    row.update({k:v for k,v in facts[row['id']].items() if k != 'id'})
    for row in rows:
        state = row['state']
        date, label = row['created_at'], 'creada'
        if state == 'scheduled': date, label = row['start_date'], 'programada'
        elif state == 'running': date, label = (row['first_sent'], 'enviada') if row['first_sent'] else (row['started_at'], 'iniciada')
        elif state == 'completed': date, label = row['results_closed_at'] or row['completed_at'], 'finalizó'
        elif state == 'cancelled' and row['deactivated_at']: date, label = row['deactivated_at'], 'cancelada'
        row['date'], row['date_label'] = date.isoformat() if date else None, label
        row['created_at'] = row['created_at'].isoformat() if row['created_at'] else None
        for key in ('start_date','started_at','completed_at','results_closed_at','deactivated_at','first_sent'): row.pop(key, None)
        for key in ('click_rate', 'open_rate'): row[key] = float(row[key]) if row[key] is not None else None
    field = {'newest':'date','oldest':'date'}.get(sort, sort.split('_')[0].replace('clicks','click_rate').replace('opens','open_rate'))
    reverse = sort == 'newest' or sort.endswith('_desc')
    rows.sort(key=lambda r:r['id'])
    rows.sort(key=lambda r:(r[field] is not None,r[field] if r[field] is not None else '' if field=='date' else -1),reverse=reverse)
    # Unknown values always last within their lifecycle stage, even ascending.
    rows.sort(key=lambda r:(STAGES[r['state']],r[field] is None))
    counts = Counter(STAGES[r['state']] for r in rows)
    return {'items':rows[offset:offset+limit], 'matched_total':len(rows), 'total':len(inventory),
            'stage_counts':{name:counts[i] for i,name in enumerate(('running','preparation','closed'))},
            'organizations':[{'id':key,'name':name} for key,name in organizations], 'limit':limit,'offset':offset}


@router.get('/v1/operator/campaign-directory')
def campaigns(scope: Literal['global','organization']='organization', search: str=Query('',max_length=160),
              organization_id: UUID | None=None, states: list[State]=Query(default=[],max_length=6),
              sort: Sort='newest', limit: int=Query(15,ge=1,le=100), offset: int=Query(0,ge=0,le=100000),
              principal=Depends(require_operator_read_access)):
    return result(lambda: directory(principal,scope=scope,search=search,organization_id=organization_id,
                                    states=states,sort=sort,limit=limit,offset=offset))
