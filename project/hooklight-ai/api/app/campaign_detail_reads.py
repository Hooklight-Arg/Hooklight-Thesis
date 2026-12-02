"""One persisted projection for all operator Campaign entry points.

Reads never initialize controls, approve content or construct an in-memory agenda.
Legacy deliveries remain visible alongside the immutable manifest generation.
"""
import json
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .operator_repository import OperatorRepositoryError, _organization_cursor


PEOPLE = """WITH people AS (
 SELECT p.id::text AS participant_id,p.first_name,p.last_name,p.name,p.email,p.area,p.role,
 p.recipient_type,p.shared_mailbox_label,p.shared_mailbox_usage_scope,p.shared_mailbox_estimated_users,
 p.site_id::text,COALESCE(r.enabled,p.is_active) AS enabled,COALESCE(r.confirmed,false) AS confirmed,
 COALESCE(r.version,1) AS version,
 CASE WHEN p.recipient_type='shared_mailbox' THEN 'shared'
 WHEN split_part(lower(p.email),'@',2)=ANY(ARRAY['gmail.com','hotmail.com','outlook.com','yahoo.com','yahoo.com.ar','live.com','icloud.com'])
 THEN 'personal' ELSE 'corporate' END AS recipient_group
 FROM campaigns c JOIN participants p ON p.organization_id=c.organization_id
 LEFT JOIN campaign_recipient_controls r ON r.campaign_id=c.id AND r.participant_id=p.id
 WHERE c.id=%s AND (r.participant_id IS NOT NULL OR (
 NOT EXISTS(SELECT 1 FROM campaign_operator_controls x WHERE x.campaign_id=c.id)
 AND p.is_active AND (p.campaign_scope_id IS NULL OR p.campaign_scope_id=c.id)
 AND hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)))
) """


def recipients(principal, cid, *, search='', group='', limit=25, offset=0):
    with _organization_cursor(principal,read_only=True) as cur:
        _campaign(cur, cid)
        where=" WHERE (%s='' OR concat_ws(' ',first_name,last_name,name,email,area) ILIKE %s) AND (%s='' OR recipient_group=%s)"
        args=(cid,search,'%'+search+'%',group,group)
        cur.execute(PEOPLE+'SELECT count(*) AS total FROM people'+where,args)
        total=cur.fetchone()['total']
        cur.execute(PEOPLE+'SELECT * FROM people'+where+' ORDER BY lower(email),participant_id LIMIT %s OFFSET %s',(*args,limit,offset))
        return {'items':list(cur.fetchall()),'total':total,'limit':limit,'offset':offset}


def _campaign(cur,cid):
    cur.execute('SELECT * FROM campaigns WHERE id=%s',(cid,))
    campaign=cur.fetchone()
    if not campaign:raise OperatorRepositoryError('Campaña fuera de esta organización.',status_code=404)
    return campaign


def detail(principal,cid, *, scoped_cursor=None, aggregates_only=False):
    from .campaign_controls import settings
    from .campaign_policy import TZ
    from .campaign_metrics import load_area_results, load_metrics
    with (nullcontext(scoped_cursor) if scoped_cursor is not None else _organization_cursor(principal,read_only=True)) as cur:
        campaign=_campaign(cur,cid)
        control=settings(cur,cid)
        cur.execute('SELECT id,name,industry,preferred_send_start,preferred_send_end FROM organizations WHERE id=%s',(principal.organization_id,))
        organization=cur.fetchone()
        cur.execute('SELECT id::text,name FROM organization_sites WHERE organization_id=%s ORDER BY name',(principal.organization_id,))
        sites=list(cur.fetchall())
        cur.execute(PEOPLE+'''SELECT recipient_group,count(*) AS total,count(*) FILTER(WHERE enabled) AS enabled,
          count(*) FILTER(WHERE enabled AND confirmed) AS confirmed FROM people GROUP BY recipient_group''',(cid,))
        groups=list(cur.fetchall())
        counts={key:sum(g[key] for g in groups) for key in ('total','enabled','confirmed')}
        cur.execute('''SELECT e.id::text,e.name,e.scenario,e.origin,e.version,r.id::text AS revision_id,r.number,
          (r.document->'artifacts'->0->'content'->>'subject') AS subject,
          COALESCE(jsonb_array_length(r.document->'artifacts'),0) AS recipients,
          COALESCE(v.decision='approved' AND v.revision_id=r.id,false) AS approved
          FROM campaign_emails e LEFT JOIN LATERAL
          (SELECT * FROM campaign_email_revisions x WHERE x.email_id=e.id ORDER BY number DESC LIMIT 1) r ON true
          LEFT JOIN LATERAL (SELECT * FROM campaign_revision_reviews x WHERE x.email_id=e.id ORDER BY number DESC LIMIT 1) v ON true
          WHERE e.campaign_id=%s ORDER BY e.created_at,e.id''',(cid,))
        emails=list(cur.fetchall())
        cur.execute('''SELECT id::text,subject,approval_status,scenario FROM ai_campaign_drafts
          WHERE campaign_id=%s AND model_kind='legacy' ORDER BY created_at,id''',(cid,))
        drafts=list(cur.fetchall())
        cur.execute('SELECT content_hash,document,version FROM campaign_manifest_schedules WHERE campaign_id=%s ORDER BY version DESC LIMIT 1',(cid,))
        schedule=cur.fetchone()
        # Intentions are not sent evidence. Only an actual sent_at earns the check.
        deliveries=[]
        if not aggregates_only:
            cur.execute('''SELECT i.intention_id::text AS id,i.scheduled_for,p.email AS recipient,
          concat_ws(' ',p.first_name,p.last_name) AS name,e.name AS subject,e.id::text AS email_id,
          d.sent_at,d.status FROM campaign_schedule_intentions i JOIN participants p ON p.id=i.participant_id
          JOIN campaign_emails e ON e.id=i.email_id LEFT JOIN campaign_deliveries d
          ON d.campaign_id=i.campaign_id AND d.draft_id=i.draft_id AND d.sequence_number=i.sequence_number
          WHERE i.campaign_id=%s AND i.schedule_version=(SELECT max(version) FROM campaign_manifest_schedules WHERE campaign_id=%s)
          UNION ALL SELECT d.id::text,d.scheduled_for,p.email,concat_ws(' ',p.first_name,p.last_name),
          COALESCE(a.subject,'Correo anterior'),NULL,d.sent_at,d.status FROM campaign_deliveries d
          JOIN participants p ON p.id=d.participant_id LEFT JOIN ai_campaign_drafts a ON a.id=d.draft_id
          WHERE d.campaign_id=%s AND NOT EXISTS(SELECT 1 FROM campaign_schedule_intentions i
          WHERE i.campaign_id=d.campaign_id AND i.draft_id=d.draft_id AND i.sequence_number=d.sequence_number)
          ORDER BY scheduled_for,id''',(cid,cid,cid))
            for row in cur.fetchall():
                local=row['scheduled_for'].astimezone(TZ)
                deliveries.append({**row,'date':local.date().isoformat(),'time':local.strftime('%H:%M'),'sent':bool(row['sent_at'])})
        status='Terminada' if campaign['results_closed_at'] or campaign['status'] in {'completed','cancelled','archived'} else 'En curso' if campaign['status']=='running' else 'En preparación'
        dates={key:campaign[key].astimezone(TZ).date().isoformat() if campaign[key] else None for key in ('start_date','end_date','results_close_at')}
        if not dates['results_close_at'] and campaign['end_date']:
            dates['results_close_at']=(campaign['end_date']+timedelta(hours=campaign.get('results_grace_hours',72))).astimezone(TZ).date().isoformat()
        holidays=json.loads(Path(__file__).with_name('campaign_holidays_ar.json').read_text(encoding='utf-8'))
        metrics=load_metrics(cur,principal,cid) if not aggregates_only and status!='En preparación' else None
        report_available = bool(campaign['results_closed_at'] and campaign['tracking_status'] == 'closed'
                                and campaign['start_date'] and campaign['end_date'])
        from .results_window import production_results_pending
        deadline=campaign['results_close_at'] or (campaign['end_date']+timedelta(hours=campaign.get('results_grace_hours',72)) if campaign['end_date'] else None)
        if production_results_pending(campaign['end_date'],deadline,datetime.now(timezone.utc)):
            report_available=False
        area_segments = load_area_results(cur, cid, principal.organization_id) if report_available and not aggregates_only else []
        from .platform_settings import settings as platform_settings
        global_policy=platform_settings()[0]
        if control is None:organization.update(preferred_send_start=global_policy['work_start'],preferred_send_end=global_policy['work_end'])
        return {'campaign':campaign,'organization':organization,'sites':sites,'dates':dates,
          'today':datetime.now(timezone.utc).astimezone(TZ).date().isoformat(),
          'status':status,'editable':status!='Terminada' and (campaign['execution_mode']=='local_safe' or status=='En preparación') and principal.role in {'platform_admin','campaign_manager'},
          'can_approve':status!='Terminada' and (campaign['execution_mode']=='local_safe' or status=='En preparación') and principal.role in {'platform_admin','approver'},
          'preferences':control,'company_preferences':{'preferred_send_start':organization['preferred_send_start'],'preferred_send_end':organization['preferred_send_end']},
          'recipient_counts':counts,'groups':groups,'emails':emails,'drafts':drafts,
          'schedule':{'version':schedule['version'] if schedule else None,'approved':bool(control and schedule and control['approved_schedule_hash']==schedule['content_hash']),
                      'deliveries':deliveries},'metrics':metrics,'area_segments':area_segments,'holidays':holidays['days'],'holiday_years':holidays['years'],
          'report_available':report_available,
          'tabs':['Resumen','Contenido (correos)','Destinatarios','Programación','Revisión','Resultados e informe']}
