-- Hooklight LOCAL - Intake nativo, tracking firmado y cierre exitoso.
-- No activa workflows ni habilita transportes externos.

-- Una misma direccion puede estar autorizada en organizaciones distintas sin
-- mover ni sobrescribir el registro de otra organizacion.
ALTER TABLE participants DROP CONSTRAINT IF EXISTS participants_email_key;
CREATE UNIQUE INDEX IF NOT EXISTS idx_participants_organization_email
ON participants (organization_id, email)
WHERE organization_id IS NOT NULL;

CREATE OR REPLACE FUNCTION hooklight_sync_intake_recipients()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  INSERT INTO participants (
    id, name, email, consent, organization_id, first_name, last_name, area, role,
    age_range, province, department, recipient_type, shared_mailbox_label,
    shared_mailbox_usage_scope, shared_mailbox_estimated_users, intake_submission_id
  )
  SELECT
    md5(NEW.id::text || ':' || LOWER(recipient.email))::uuid,
    recipient.display_name,
    LOWER(recipient.email),
    TRUE,
    NEW.organization_id,
    recipient.first_name,
    recipient.last_name,
    recipient.area,
    recipient.role,
    recipient.age_range,
    NULLIF(NEW.payload->>'organization_province', ''),
    recipient.location,
    recipient.recipient_type,
    recipient.shared_mailbox_label,
    recipient.shared_mailbox_usage_scope,
    recipient.shared_mailbox_estimated_users,
    NEW.id
  FROM (
    SELECT
      BTRIM(CONCAT_WS(' ', item->>'first_name', item->>'last_name')) AS display_name,
      item->>'email' AS email,
      item->>'first_name' AS first_name,
      NULLIF(item->>'last_name', '') AS last_name,
      NULLIF(item->>'area', '') AS area,
      NULLIF(item->>'role', '') AS role,
      NULLIF(item->>'age', '') AS age_range,
      NULLIF(item->>'location', '') AS location,
      'individual'::TEXT AS recipient_type,
      NULL::TEXT AS shared_mailbox_label,
      NULL::TEXT AS shared_mailbox_usage_scope,
      NULL::INTEGER AS shared_mailbox_estimated_users
    FROM jsonb_array_elements(COALESCE(NEW.payload->'participants', '[]'::jsonb)) item

    UNION ALL

    SELECT
      item->>'label' AS display_name,
      item->>'email' AS email,
      item->>'label' AS first_name,
      NULL::TEXT AS last_name,
      NULLIF(item->>'area', '') AS area,
      'Casilla compartida'::TEXT AS role,
      NULL::TEXT AS age_range,
      NULLIF(item->>'location', '') AS location,
      'shared_mailbox'::TEXT AS recipient_type,
      item->>'label' AS shared_mailbox_label,
      COALESCE(NULLIF(item->>'usage_scope', ''), 'single_area') AS shared_mailbox_usage_scope,
      (item->>'estimated_users')::INTEGER AS shared_mailbox_estimated_users
    FROM jsonb_array_elements(COALESCE(NEW.payload->'shared_mailboxes', '[]'::jsonb)) item
  ) recipient
  WHERE NULLIF(BTRIM(recipient.email), '') IS NOT NULL
  ON CONFLICT (organization_id, email) WHERE organization_id IS NOT NULL
  DO UPDATE SET
    name = EXCLUDED.name,
    consent = TRUE,
    first_name = EXCLUDED.first_name,
    last_name = EXCLUDED.last_name,
    area = EXCLUDED.area,
    role = EXCLUDED.role,
    age_range = EXCLUDED.age_range,
    province = EXCLUDED.province,
    department = EXCLUDED.department,
    recipient_type = EXCLUDED.recipient_type,
    shared_mailbox_label = EXCLUDED.shared_mailbox_label,
    shared_mailbox_usage_scope = EXCLUDED.shared_mailbox_usage_scope,
    shared_mailbox_estimated_users = EXCLUDED.shared_mailbox_estimated_users,
    intake_submission_id = EXCLUDED.intake_submission_id;

  RETURN NEW;
END
$$;

ALTER TABLE campaigns
  ADD COLUMN IF NOT EXISTS results_close_reason TEXT,
  ADD COLUMN IF NOT EXISTS results_closed_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS results_close_mode TEXT;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_results_close_mode_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_results_close_mode_valid
      CHECK (results_close_mode IS NULL OR results_close_mode IN ('automatic', 'manual_success'));
  END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_events_one_local_interaction_per_delivery
ON events (delivery_id, event_type)
WHERE delivery_id IS NOT NULL AND event_type IN ('open', 'click');

GRANT SELECT ON recipient_metrics TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_record_local_tracking_event(
  requested_delivery_id UUID,
  requested_event_type TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW()
)
RETURNS TABLE (recorded BOOLEAN, campaign_id TEXT, landing_html TEXT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
  delivery_record RECORD;
  inserted_event_id BIGINT;
BEGIN
  IF requested_event_type NOT IN ('open', 'click') THEN
    RAISE EXCEPTION 'unsupported local tracking event';
  END IF;

  SELECT delivery.campaign_id, delivery.participant_id, draft.landing_html
  INTO delivery_record
  FROM public.campaign_deliveries delivery
  JOIN public.ai_campaign_drafts draft ON draft.id = delivery.draft_id
  WHERE delivery.id = requested_delivery_id
    AND public.hooklight_tracking_may_record(
      delivery.campaign_id,
      requested_delivery_id,
      reference_time
    );

  IF NOT FOUND THEN
    RETURN;
  END IF;

  INSERT INTO public.events (
    delivery_id, user_id, campaign_id, event_type,
    event_time, ip, user_agent, country
  ) VALUES (
    requested_delivery_id,
    delivery_record.participant_id,
    delivery_record.campaign_id,
    requested_event_type,
    reference_time,
    '',
    'hooklight-local-tracking',
    ''
  )
  ON CONFLICT (delivery_id, event_type)
    WHERE delivery_id IS NOT NULL AND event_type IN ('open', 'click')
  DO NOTHING
  RETURNING id INTO inserted_event_id;

  RETURN QUERY SELECT
    inserted_event_id IS NOT NULL,
    delivery_record.campaign_id,
    delivery_record.landing_html;
END
$$;

REVOKE ALL ON FUNCTION hooklight_record_local_tracking_event(UUID, TEXT, TIMESTAMPTZ) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_record_local_tracking_event(UUID, TEXT, TIMESTAMPTZ)
TO hooklight_rls_runtime;

-- La activacion humana inicia la ventana operativa LOCAL de inmediato. Las
-- entregas ordinarias conservan su horario; solo la primera captura de demo
-- puede reclamarse explicitamente al activar.
CREATE OR REPLACE FUNCTION hooklight_advance_campaign_schedule(reference_time TIMESTAMPTZ DEFAULT NOW())
RETURNS TABLE (
  campaign_id TEXT,
  previous_status TEXT,
  current_status TEXT,
  campaign_is_active BOOLEAN
)
LANGUAGE plpgsql
AS $$
BEGIN
  RETURN QUERY
  WITH candidates AS (
    SELECT
      campaign.id,
      campaign.organization_id,
      campaign.status AS old_status,
      CASE
        WHEN campaign.results_closed_at IS NOT NULL
          OR (campaign.activation_status = 'authorized' AND reference_time >= campaign.results_close_at)
          THEN 'completed'
        WHEN campaign.activation_status = 'authorized' THEN 'running'
        ELSE 'scheduled'
      END AS next_status,
      CASE
        WHEN campaign.results_closed_at IS NOT NULL
          OR (campaign.activation_status = 'authorized' AND reference_time >= campaign.results_close_at)
          THEN 'closed'
        WHEN campaign.activation_status = 'authorized' THEN 'open'
        ELSE 'pending'
      END AS next_tracking_status
    FROM campaigns campaign
    WHERE campaign.status IN ('approved', 'scheduled', 'running')
      AND campaign.first_scheduled_email_at IS NOT NULL
      AND campaign.results_close_at IS NOT NULL
    FOR UPDATE
  ), changed AS (
    UPDATE campaigns campaign
    SET
      status = candidates.next_status,
      tracking_status = candidates.next_tracking_status,
      is_active = candidates.next_status = 'running',
      started_at = CASE
        WHEN candidates.next_status = 'running' AND campaign.started_at IS NULL THEN reference_time
        ELSE campaign.started_at
      END,
      completed_at = CASE
        WHEN candidates.next_status = 'completed' AND campaign.completed_at IS NULL THEN reference_time
        ELSE campaign.completed_at
      END,
      results_closed_at = CASE
        WHEN candidates.next_status = 'completed' AND campaign.results_closed_at IS NULL THEN reference_time
        ELSE campaign.results_closed_at
      END,
      results_close_mode = CASE
        WHEN candidates.next_status = 'completed' AND campaign.results_close_mode IS NULL THEN 'automatic'
        ELSE campaign.results_close_mode
      END
    FROM candidates
    WHERE campaign.id = candidates.id
      AND (
        campaign.status IS DISTINCT FROM candidates.next_status
        OR campaign.tracking_status IS DISTINCT FROM candidates.next_tracking_status
        OR campaign.is_active IS DISTINCT FROM (candidates.next_status = 'running')
      )
    RETURNING campaign.id, campaign.organization_id, candidates.old_status,
              campaign.status, campaign.is_active
  ), audited AS (
    INSERT INTO campaign_schedule_transitions (
      id, organization_id, campaign_id, previous_status, current_status, reason, occurred_at
    )
    SELECT
      md5(random()::text || clock_timestamp()::text || changed.id)::uuid,
      changed.organization_id,
      changed.id,
      changed.old_status,
      changed.status,
      'human_activation_local_tracking_and_results_close',
      reference_time
    FROM changed
    RETURNING campaign_schedule_transitions.campaign_id
  )
  SELECT changed.id, changed.old_status, changed.status, changed.is_active
  FROM changed
  JOIN audited ON audited.campaign_id = changed.id;
END
$$;

CREATE OR REPLACE FUNCTION hooklight_claim_next_local_demo_delivery(
  requested_campaign_id TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW(),
  requested_claim_owner TEXT DEFAULT 'hooklight-local-demo'
)
RETURNS TABLE (
  delivery_id UUID,
  draft_id UUID,
  user_id UUID,
  campaign_id TEXT,
  email TEXT,
  subject TEXT,
  sender_name TEXT,
  sender_email TEXT,
  html_body TEXT,
  approval_status TEXT,
  scheduled_for TIMESTAMPTZ
)
LANGUAGE plpgsql
AS $$
BEGIN
  RETURN QUERY
  WITH candidate AS MATERIALIZED (
    SELECT delivery.id
    FROM campaign_deliveries delivery
    JOIN ai_campaign_drafts draft ON draft.id = delivery.draft_id
    JOIN campaigns campaign ON campaign.id = delivery.campaign_id
    WHERE delivery.campaign_id = requested_campaign_id
      AND delivery.status = 'planned'
      AND draft.approval_status = 'approved'
      AND campaign.status = 'running'
      AND campaign.is_active = TRUE
      AND campaign.activation_status = 'authorized'
      AND campaign.tracking_status = 'open'
      AND campaign.results_closed_at IS NULL
      AND reference_time BETWEEN campaign.start_date AND campaign.end_date
      AND NOT EXISTS (
        SELECT 1 FROM events event
        WHERE event.delivery_id = delivery.id AND event.event_type = 'sent'
      )
    ORDER BY delivery.scheduled_for, delivery.id
    FOR UPDATE OF delivery SKIP LOCKED
    LIMIT 1
  ), claimed AS (
    UPDATE campaign_deliveries delivery
    SET status = 'claimed', claimed_at = reference_time,
        claim_owner = requested_claim_owner, updated_at = reference_time
    FROM candidate
    WHERE delivery.id = candidate.id
    RETURNING delivery.*
  )
  SELECT
    claimed.id, draft.id, participant.id, claimed.campaign_id,
    participant.email, draft.subject, draft.sender_name, draft.sender_email,
    draft.html_body, draft.approval_status, claimed.scheduled_for
  FROM claimed
  JOIN ai_campaign_drafts draft ON draft.id = claimed.draft_id
  JOIN participants participant ON participant.id = claimed.participant_id;
END
$$;
