import os
from collections import defaultdict
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from .auth import AuthPrincipal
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
        with psycopg.connect(database_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE hooklight_rls_runtime")
                cursor.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (principal.organization_id,))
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
        SELECT status, start_date, end_date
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
    return campaign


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
