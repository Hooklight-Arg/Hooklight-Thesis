from .admin_audit import system_connect as audited_connect
import os
from collections import defaultdict
from datetime import datetime,timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from .auth import AuthPrincipal
from .campaign_report_contact import CAMPAIGN_PARTNER_JOIN
from .campaign_scheduler import build_campaign_schedule_preview
from .models import (
    CampaignScheduleCommitResponse,
    CampaignSchedulePreviewRequest,
    CampaignSchedulePreviewResponse,
    ScheduledCampaignEmail,
)


class CampaignSchedulePersistenceError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def persist_campaign_schedule(
    payload: CampaignSchedulePreviewRequest,
    principal: AuthPrincipal,
) -> CampaignScheduleCommitResponse:
    try:
        normalized_participants = [
            participant.model_copy(update={"participant_id": str(UUID(participant.participant_id))})
            for participant in payload.participants
        ]
    except ValueError as exc:
        raise CampaignSchedulePersistenceError(
            "Para confirmar la agenda, todos los participant_id deben ser UUID validos.",
            status_code=422,
        ) from exc
    payload = payload.model_copy(update={"participants": normalized_participants})
    preview = build_campaign_schedule_preview(payload)
    if not preview.schedulable:
        return _commit_response(preview, persisted_delivery_count=0)

    database_url = os.getenv("HOOKLIGHT_DATABASE_URL", "").strip()
    if not database_url:
        raise CampaignSchedulePersistenceError(
            "La persistencia del programador no esta configurada.",
            status_code=503,
        )

    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover - covered by the production image
        raise CampaignSchedulePersistenceError(
            "El controlador de PostgreSQL no esta disponible.",
            status_code=503,
        ) from exc

    participant_ids = [participant.participant_id for participant in payload.participants]

    try:
        with audited_connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
                cursor.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'b09:slots:{principal.organization_id}',))
                from .campaign_manifest_schedule import require_legacy_schedule
                from .operator_repository import OperatorRepositoryError
                try:
                    require_legacy_schedule(cursor, payload.campaign_id)
                except OperatorRepositoryError as exc:
                    raise CampaignSchedulePersistenceError(str(exc), status_code=exc.status_code) from exc
                campaign = _load_campaign(cursor, payload.campaign_id)
                _validate_campaign(payload, campaign)
                _validate_participants(cursor, payload, participant_ids)
                draft_ids = _load_approved_drafts(cursor, payload, participant_ids)
                committed_preview = _avoid_occupied_minutes(cursor, payload, preview, principal.organization_id)
                persisted = _insert_or_verify_deliveries(
                    cursor,
                    payload,
                    committed_preview,
                    principal.organization_id,
                    draft_ids,
                )
                cursor.execute(
                    """
                    UPDATE campaigns
                    SET emails_per_participant = %s,
                        status = 'scheduled',
                        is_active = FALSE,
                        activation_status = 'pending',
                        activation_approved_by = NULL,
                        activation_approved_at = NULL,
                        deactivated_at = NULL,
                        deactivation_reason = NULL
                    WHERE id = %s AND organization_id = %s::uuid AND status IN ('approved', 'scheduled')
                    """,
                    (payload.emails_per_participant, payload.campaign_id, principal.organization_id),
                )
                if cursor.rowcount != 1:
                    raise CampaignSchedulePersistenceError("La campana dejo de estar disponible para programacion.")
                return _commit_response(committed_preview, persisted_delivery_count=persisted)
    except CampaignSchedulePersistenceError:
        raise
    except Exception as exc:
        raise CampaignSchedulePersistenceError("No se pudo persistir la agenda de la campana.", status_code=503) from exc


def _load_campaign(cursor, campaign_id: str) -> tuple[str, datetime, datetime]:
    cursor.execute(
        """
        SELECT status, start_date, end_date, execution_mode
        FROM campaigns
        WHERE id = %s
          AND organization_id = hooklight_current_organization_id()
        FOR UPDATE
        """,
        (campaign_id,),
    )
    campaign = cursor.fetchone()
    if campaign is None:
        raise CampaignSchedulePersistenceError("La campana no existe en la organizacion autenticada.", status_code=404)
    if campaign[1] is None or campaign[2] is None:
        raise CampaignSchedulePersistenceError("La campana no tiene un periodo autorizado completo.")
    from .runtime_config import is_local_environment, hooklight_mode
    if is_local_environment() and campaign[3] != hooklight_mode():
        raise CampaignSchedulePersistenceError('La campaña pertenece a otro modo de ejecución.')
    return campaign[:3]


def _validate_campaign(payload: CampaignSchedulePreviewRequest, campaign: tuple[str, datetime, datetime]) -> None:
    status, start_at, end_at = campaign
    if status not in {"approved", "scheduled"}:
        raise CampaignSchedulePersistenceError("La campana requiere aprobacion humana antes de programarse.")
    argentina = ZoneInfo("America/Argentina/Buenos_Aires")
    authorized_start = start_at.astimezone(argentina).date() if start_at.tzinfo else start_at.date()
    authorized_end = end_at.astimezone(argentina).date() if end_at.tzinfo else end_at.date()
    if payload.allowed_start_date < authorized_start or payload.allowed_end_date > authorized_end:
        raise CampaignSchedulePersistenceError("La agenda solicitada excede las fechas autorizadas.")


def _validate_participants(cursor, payload: CampaignSchedulePreviewRequest, participant_ids: list[str]) -> None:
    cursor.execute(
        """
        SELECT id::text, LOWER(email), recipient_type,
               CASE WHEN recipient_type = 'shared_mailbox'
                    THEN shared_mailbox_label ELSE NULL END
        FROM participants
        WHERE organization_id = hooklight_current_organization_id()
          AND consent = TRUE
          AND id = ANY(%s::uuid[])
        """,
        (participant_ids,),
    )
    stored = {row[0]: (row[1], row[2], row[3]) for row in cursor.fetchall()}
    expected = {
        participant.participant_id: (
            str(participant.email).lower(),
            participant.recipient_type,
            participant.recipient_label,
        )
        for participant in payload.participants
    }
    if stored != expected:
        raise CampaignSchedulePersistenceError(
            "Los destinatarios deben existir, pertenecer a la organizacion, conservar su autorizacion y coincidir con su tipo."
        )


def _load_approved_drafts(
    cursor,
    payload: CampaignSchedulePreviewRequest,
    participant_ids: list[str],
) -> dict[str, list[str]]:
    cursor.execute(
        """
        SELECT id::text, participant_id::text
        FROM ai_campaign_drafts
        WHERE organization_id = hooklight_current_organization_id()
          AND campaign_id = %s
          AND approval_status = 'approved'
          AND participant_id = ANY(%s::uuid[])
        ORDER BY participant_id, created_at, id
        """,
        (payload.campaign_id, participant_ids),
    )
    drafts: dict[str, list[str]] = defaultdict(list)
    for draft_id, participant_id in cursor.fetchall():
        drafts[participant_id].append(draft_id)
    missing = [
        participant.participant_id
        for participant in payload.participants
        if len(drafts[participant.participant_id]) < payload.emails_per_participant
    ]
    if missing:
        raise CampaignSchedulePersistenceError(
            f"Cada destinatario necesita {payload.emails_per_participant} borradores aprobados antes de confirmar la agenda."
        )
    return drafts


def _avoid_occupied_minutes(
    cursor,
    payload: CampaignSchedulePreviewRequest,
    initial_preview: CampaignSchedulePreviewResponse,
    organization_id: str,
) -> CampaignSchedulePreviewResponse:
    cursor.execute(
        """
        SELECT scheduled_local_date, scheduled_minute
        FROM campaign_deliveries
        WHERE organization_id = %s::uuid
          AND campaign_id <> %s
          AND status NOT IN ('cancelled', 'failed')
        """,
        (organization_id, payload.campaign_id),
    )
    occupied = {(row[0], row[1]) for row in cursor.fetchall()}
    preview = initial_preview
    for attempt in range(25):
        requested_slots = {
            (delivery.local_date, delivery.scheduled_at.hour * 60 + delivery.scheduled_at.minute)
            for delivery in preview.deliveries
        }
        if requested_slots.isdisjoint(occupied):
            return preview
        preview = build_campaign_schedule_preview(
            payload.model_copy(update={"randomization_seed": f"{payload.randomization_seed}-retry-{attempt + 1}"})
        )
    raise CampaignSchedulePersistenceError(
        "No se encontraron minutos libres; amplie el periodo autorizado para distribuir los envios."
    )


def _insert_or_verify_deliveries(
    cursor,
    payload: CampaignSchedulePreviewRequest,
    preview: CampaignSchedulePreviewResponse,
    organization_id: str,
    draft_ids: dict[str, list[str]],
) -> int:
    cursor.execute(
        """
        SELECT participant_id::text, sequence_number, id::text, draft_id::text,
               scheduled_for, status
        FROM campaign_deliveries
        WHERE campaign_id = %s
        ORDER BY participant_id, sequence_number
        FOR UPDATE
        """,
        (payload.campaign_id,),
    )
    existing = cursor.fetchall()
    if any(row[5] != "planned" for row in existing):
        raise CampaignSchedulePersistenceError("La agenda ya comenzo y no puede reprogramarse automaticamente.")

    target_keys = {(delivery.participant_id, delivery.sequence_number) for delivery in preview.deliveries}
    existing_keys = {(row[0], row[1]) for row in existing}
    if existing_keys and existing_keys != target_keys:
        raise CampaignSchedulePersistenceError("Ya existe una agenda diferente; requiere cancelacion explicita.")

    if existing:
        expected = {
            (delivery.participant_id, delivery.sequence_number): (
                draft_ids[delivery.participant_id][delivery.sequence_number - 1],
                delivery.scheduled_at,
            )
            for delivery in preview.deliveries
        }
        for participant_id, sequence_number, _delivery_id, draft_id, scheduled_for, _status in existing:
            expected_draft, expected_time = expected[(participant_id, sequence_number)]
            if draft_id != expected_draft or scheduled_for != expected_time:
                raise CampaignSchedulePersistenceError("Ya existe una agenda diferente; requiere cancelacion explicita.")
        return len(existing)

    inserted = 0
    for delivery in preview.deliveries:
        draft_id = draft_ids[delivery.participant_id][delivery.sequence_number - 1]
        scheduled_minute = delivery.scheduled_at.hour * 60 + delivery.scheduled_at.minute
        cursor.execute(
            """
            INSERT INTO campaign_deliveries (
              id, organization_id, campaign_id, participant_id, draft_id, sequence_number,
              scheduled_for, scheduled_local_date, scheduled_local_time, scheduled_minute, status
            )
            VALUES (%s::uuid, %s::uuid, %s, %s::uuid, %s::uuid, %s, %s, %s, %s, %s, 'planned')
            ON CONFLICT DO NOTHING
            """,
            (
                delivery.delivery_id,
                organization_id,
                payload.campaign_id,
                delivery.participant_id,
                draft_id,
                delivery.sequence_number,
                delivery.scheduled_at,
                delivery.local_date,
                delivery.scheduled_at.timetz().replace(tzinfo=None),
                scheduled_minute,
            ),
        )
        inserted += cursor.rowcount
    if inserted != len(preview.deliveries):
        raise CampaignSchedulePersistenceError("La agenda entro en conflicto con otra programacion local.")
    return inserted


def _commit_response(
    preview: CampaignSchedulePreviewResponse,
    *,
    persisted_delivery_count: int,
) -> CampaignScheduleCommitResponse:
    values = preview.model_dump()
    values.update(
        delivery_mode="persisted_disabled" if preview.schedulable else "preview_only",
        execution_enabled=False,
        persisted_delivery_count=persisted_delivery_count,
        campaign_status="scheduled" if persisted_delivery_count else "unchanged",
    )
    return CampaignScheduleCommitResponse(**values)


# Administrative lifecycle jobs share the scheduler repository, never its send queue.
_ACTIVE_ORGANIZATION = """NOT EXISTS (
    SELECT 1 FROM organization_classifications lifecycle
    WHERE lifecycle.organization_id = {organization_id}
      AND (lifecycle.archived OR lifecycle.deleted_at IS NOT NULL OR lifecycle.purged_at IS NOT NULL)
)"""


AUTHORITY_SOURCE = f'''SELECT c.organization_id,c.id AS campaign_id,c.authorization_id,c.status,c.activation_status,
 c.start_date,c.end_date,c.execution_mode,c.results_closed_at,c.tracking_status,c.results_grace_hours,
 o.name AS organization_name,a.authority_email,a.authority_first_name,a.authority_last_name,
 a.authorization_confirmed,a.accepts_aggregate_reporting,a.anonymized_reporting,a.authorized_scope,
 a.accepts_no_real_credentials,a.accepts_educational_use,a.accepts_data_minimization,
 a.allowed_start_date,a.allowed_end_date,
 CASE WHEN partner_org.id IS NOT NULL THEN jsonb_build_object(
   'name',COALESCE(NULLIF(partner_profile.details->>'legal_name',''),partner_org.name),
   'support_email',partner_profile.details->>'support_email',
   'phone',partner_profile.details->>'phone'
 ) END AS partner_brand,
 (SELECT max(d.sent_at) FROM campaign_deliveries d WHERE d.campaign_id=c.id AND d.organization_id=c.organization_id) AS last_sent_at,
 EXISTS(SELECT 1 FROM campaign_deliveries d WHERE d.campaign_id=c.id AND d.organization_id=c.organization_id
   AND d.status IN ('planned','claimed')) OR EXISTS(SELECT 1 FROM campaign_schedule_intentions i
   WHERE i.campaign_id=c.id AND i.organization_id=c.organization_id
    AND i.schedule_version=(SELECT max(version) FROM campaign_manifest_schedules WHERE campaign_id=c.id AND organization_id=c.organization_id)
    AND NOT EXISTS(SELECT 1 FROM campaign_execution_units u WHERE u.organization_id=i.organization_id
     AND u.campaign_id=i.campaign_id AND u.schedule_id=i.schedule_id AND u.schedule_version=i.schedule_version
     AND u.intention_id=i.intention_id AND u.state IN ('sent','failed','cancelled'))) AS pending_execution
 FROM campaigns c JOIN organizations o ON o.id=c.organization_id
  AND {_ACTIVE_ORGANIZATION.format(organization_id='c.organization_id')}
 JOIN organization_authorizations a ON a.id=c.authorization_id AND a.organization_id=c.organization_id
 JOIN campaign_authority_notification_enrollments n ON n.campaign_id=c.id
  AND n.organization_id=c.organization_id AND n.authorization_id=c.authorization_id
 {CAMPAIGN_PARTNER_JOIN}
 LEFT JOIN organizations partner_org ON partner_org.id=campaign_partner.partner_organization_id
 LEFT JOIN partner_portfolio_profiles partner_profile ON partner_profile.organization_id=partner_org.id'''


def authority_context(conn, campaign_id, authorization_id, *, lock=False):
    return conn.execute(AUTHORITY_SOURCE+''' WHERE c.id=%s AND c.authorization_id=%s'''
        + (' FOR SHARE OF c,a,o' if lock else ''),(campaign_id,authorization_id)).fetchone()


def sync_authority_notification_jobs(reference_time):
    from uuid import uuid4
    from .administrative_notifications import connection
    from .campaign_scheduler import authority_notification_window, RESULTS_GRACE_PERIOD
    from .authority_notifications import eligible_context
    with connection() as conn:
        conn.execute(f"UPDATE campaign_authority_notifications SET state='uncertain',failure_code='interrupted_after_claim',completed_at=%s WHERE state='dispatching' AND dispatching_at<%s-INTERVAL '5 minutes' AND {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')}",(reference_time,reference_time))
        conn.execute(f'''UPDATE campaign_authority_notifications n SET state='blocked',failure_code='authorization_changed',completed_at=%s
          WHERE n.state='queued' AND n.campaign_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM campaigns c WHERE c.id=n.campaign_id
           AND c.organization_id=n.organization_id AND c.authorization_id=n.authorization_id)
           AND {_ACTIVE_ORGANIZATION.format(organization_id='n.organization_id')}''',(reference_time,))
        sources=conn.execute(AUTHORITY_SOURCE+' ORDER BY c.id').fetchall()
        for source in sources:
            if eligible_context(source) is None and not source['pending_execution'] and source['last_sent_at'] and not source['results_closed_at']:
                closed=source['last_sent_at']+timedelta(hours=source['results_grace_hours'])
                from .runtime_config import production_campaigns_enabled
                from .results_window import production_collection_deadline
                if production_campaigns_enabled():
                    closed=production_collection_deadline(source['end_date'],closed)
                    if closed is None:
                        continue
                if reference_time>=closed:
                    # Close this enrolled, terminal campaign only. Never claim a delivery.
                    current=conn.execute('SELECT status FROM campaigns WHERE id=%s AND organization_id=%s FOR UPDATE',(source['campaign_id'],source['organization_id'])).fetchone()
                    fresh=authority_context(conn,source['campaign_id'],source['authorization_id'])
                    if fresh and not fresh['pending_execution'] and not fresh['results_closed_at'] and fresh['last_sent_at']==source['last_sent_at']:
                        if production_campaigns_enabled():
                            closed=production_collection_deadline(fresh['end_date'],closed)
                            if closed is None or reference_time<closed:
                                continue
                        conn.execute(f"UPDATE campaigns SET status='completed',is_active=false,tracking_status='closed',results_close_at=%s,results_closed_at=%s,results_close_mode='automatic',completed_at=COALESCE(completed_at,%s) WHERE id=%s AND organization_id=%s AND {_ACTIVE_ORGANIZATION.format(organization_id='campaigns.organization_id')}",(closed,closed,reference_time,source['campaign_id'],source['organization_id']))
                        conn.execute('''INSERT INTO campaign_schedule_transitions(id,organization_id,campaign_id,previous_status,current_status,reason,occurred_at)
                         VALUES(%s,%s,%s,%s,'completed','automatic_after_results_window',%s)''',(uuid4(),source['organization_id'],source['campaign_id'],current['status'],reference_time))
                        source['results_closed_at']=closed;source['tracking_status']='closed';source['status']='completed'
            for kind in ('before_start','before_end','results'):
                if source['start_date'] is None or source['end_date'] is None:continue
                due,expires=authority_notification_window(kind,source['start_date'],source['end_date'],source['last_sent_at'],source['results_closed_at'])
                conn.execute(f'''INSERT INTO campaign_authority_notifications(organization_id,campaign_id,authorization_id,kind,due_at,expires_at)
                 SELECT %s,%s,%s,%s,%s,%s WHERE {_ACTIVE_ORGANIZATION.format(organization_id='%s::uuid')} ON CONFLICT(campaign_id,authorization_id,kind) DO UPDATE
                 SET due_at=EXCLUDED.due_at,expires_at=EXCLUDED.expires_at WHERE campaign_authority_notifications.state='queued' AND {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')} ''',
                 (source['organization_id'],source['campaign_id'],source['authorization_id'],kind,due,expires,source['organization_id']))
            reason=eligible_context(source)
            if source['results_closed_at'] is not None and reference_time>=source['results_closed_at']:
                conn.execute(f"UPDATE campaign_authority_notifications SET state='expired',failure_code='results_already_closed',completed_at=%s WHERE campaign_id=%s AND authorization_id=%s AND kind IN ('before_start','before_end') AND state='queued' AND {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')}",(reference_time,source['campaign_id'],source['authorization_id']))
            if reason:
                conn.execute(f"UPDATE campaign_authority_notifications SET state='blocked',failure_code=%s,completed_at=%s WHERE campaign_id=%s AND authorization_id=%s AND state='queued' AND {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')}",(reason,reference_time,source['campaign_id'],source['authorization_id']))
        conn.execute(f"UPDATE campaign_authority_notifications SET state='expired',failure_code='notice_window_elapsed',completed_at=%s WHERE state='queued' AND expires_at<=%s AND {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')}",(reference_time,reference_time))


def next_authority_notification(reference_time):
    from .administrative_notifications import connection
    with connection() as conn:
        row=conn.execute(f"SELECT * FROM campaign_authority_notifications WHERE {_ACTIVE_ORGANIZATION.format(organization_id='campaign_authority_notifications.organization_id')} AND state='queued' AND due_at<=%s AND (expires_at IS NULL OR expires_at>%s) AND (retry_after IS NULL OR retry_after<=%s) ORDER BY due_at,id LIMIT 1",(reference_time,reference_time,reference_time)).fetchone()
        if not row:return None
        if row['kind'] in {'authorization_expiry','operator_digest'}:
            from .maintenance_notifications import context
            source=context(conn,row,reference_time)
            from .authority_notifications import eligible_context
            if not source or eligible_context(source):
                conn.execute("UPDATE campaign_authority_notifications SET state='blocked',failure_code='maintenance_source_changed',completed_at=%s WHERE id=%s",(reference_time,row['id']))
                return None
        else:
            source=authority_context(conn,row['campaign_id'],row['authorization_id'])
        return (row,source) if source else None


def claim_authority_notification(candidate, source_hash, rendered, pdf, reference_time):
    import hashlib
    from .administrative_notifications import connection
    from .authority_notifications import context_hash, eligible_context, permitted_transport
    from .campaign_scheduler import authority_notification_window
    with connection() as conn:
        if candidate['kind'] in {'authorization_expiry','operator_digest'}:
            from .maintenance_notifications import claim
            return claim(conn,candidate,source_hash,rendered,reference_time)
        # Lock source before job, matching campaign mutation lock order.
        source=authority_context(conn,candidate['campaign_id'],candidate['authorization_id'],lock=True)
        row=conn.execute('SELECT * FROM campaign_authority_notifications WHERE id=%s FOR UPDATE SKIP LOCKED',(candidate['id'],)).fetchone()
        if not row or row['state']!='queued' or not source or eligible_context(source):return False
        if not permitted_transport(conn,source):return False
        due,expires=((row['due_at'],None) if row['kind'] in {'started','completed'} else
            authority_notification_window(row['kind'],source['start_date'],source['end_date'],source['last_sent_at'],source['results_closed_at']))
        if due is None or reference_time<due or (expires and reference_time>=expires):return False
        if row['kind'] in {'before_start','before_end'} and source['results_closed_at'] and reference_time>=source['results_closed_at']:return False
        if row['kind']=='results' and (source['pending_execution'] or source['tracking_status']!='closed'):return False
        if context_hash(source)!=source_hash:return False
        conn.execute('''UPDATE campaign_authority_notifications SET state='dispatching',dispatching_at=%s,recipient_email=%s,
          subject=%s,text_body=%s,html_body=%s,attachment_pdf=%s,attachment_sha256=%s,context_sha256=%s WHERE id=%s''',
          (reference_time,str(source['authority_email']).strip().lower(),rendered['subject'],rendered['text_body'],rendered['html_body'],pdf,
           hashlib.sha256(pdf).hexdigest() if pdf else None,source_hash,row['id']))
        return True


def complete_authority_notification(identity, accepted, reference_time, provider_message_id=None):
    from .administrative_notifications import connection
    with connection() as conn:
        conn.execute("UPDATE campaign_authority_notifications SET state=%s,completed_at=%s,provider_message_id=%s,failure_code=%s WHERE id=%s AND state='dispatching'",
          ('sent' if accepted else 'uncertain',reference_time,provider_message_id or ('mailpit:'+str(identity) if accepted else None),None if accepted else 'transport_outcome_unknown',identity))


def defer_authority_notification(identity, reference_time):
    from .administrative_notifications import connection
    with connection() as conn:
        conn.execute("UPDATE campaign_authority_notifications SET retry_after=%s+INTERVAL '5 minutes',failure_code='preparation_or_preflight_unavailable' WHERE id=%s AND state='queued'",(reference_time,identity))
