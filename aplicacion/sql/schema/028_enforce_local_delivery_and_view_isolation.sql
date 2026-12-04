-- Preserve the real singleton guard and all historical data.
-- Views must execute with the caller's RLS context, including nested views.
DO $$
DECLARE item RECORD;
BEGIN
  FOR item IN SELECT schemaname, viewname FROM pg_views WHERE schemaname = 'public'
  LOOP
    EXECUTE format('ALTER VIEW %I.%I SET (security_invoker = true)', item.schemaname, item.viewname);
  END LOOP;
END $$;

CREATE TABLE IF NOT EXISTS local_orchestration_receipts (
  nonce UUID PRIMARY KEY,
  action TEXT NOT NULL,
  consumed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
REVOKE ALL ON local_orchestration_receipts FROM PUBLIC;

-- Invoker rights: callers MUST set the organization role/context first.
CREATE OR REPLACE FUNCTION hooklight_claim_next_local_demo_delivery(
  requested_campaign_id TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW(),
  requested_claim_owner TEXT DEFAULT 'hooklight-local-schedule'
)
RETURNS TABLE (
  delivery_id UUID, draft_id UUID, user_id UUID, campaign_id TEXT,
  email TEXT, subject TEXT, sender_name TEXT, sender_email TEXT,
  html_body TEXT, approval_status TEXT, scheduled_for TIMESTAMPTZ
)
LANGUAGE plpgsql AS $$
BEGIN
  IF hooklight_current_organization_id() IS NULL THEN
    RAISE EXCEPTION 'Organization context required' USING ERRCODE = '42501';
  END IF;
  RETURN QUERY
  WITH candidate AS MATERIALIZED (
    SELECT delivery.id
    FROM campaign_deliveries delivery
    JOIN ai_campaign_drafts draft ON draft.id = delivery.draft_id
    JOIN campaigns campaign ON campaign.id = delivery.campaign_id
    JOIN participants participant ON participant.id = delivery.participant_id
    WHERE delivery.campaign_id = requested_campaign_id
      AND campaign.organization_id = hooklight_current_organization_id()
      AND campaign.execution_mode = 'local_safe'
      AND delivery.status = 'planned'
      AND delivery.scheduled_for <= reference_time
      AND draft.approval_status = 'approved'
      AND participant.consent = TRUE
      AND campaign.status = 'running' AND campaign.is_active = TRUE
      AND campaign.activation_status = 'authorized'
      AND campaign.tracking_status = 'open' AND campaign.results_closed_at IS NULL
      AND hooklight_campaign_may_send(campaign.id, reference_time)
      AND reference_time BETWEEN campaign.start_date AND campaign.end_date
      AND (reference_time AT TIME ZONE campaign.schedule_timezone)::time BETWEEN TIME '07:00' AND TIME '23:00'
      AND NOT EXISTS (SELECT 1 FROM events event WHERE event.delivery_id = delivery.id AND event.event_type = 'sent')
    ORDER BY delivery.scheduled_for, delivery.id
    FOR UPDATE OF delivery SKIP LOCKED LIMIT 1
  ), claimed AS (
    UPDATE campaign_deliveries delivery
    SET status = 'claimed', claimed_at = reference_time, claim_owner = requested_claim_owner, updated_at = reference_time
    FROM candidate WHERE delivery.id = candidate.id RETURNING delivery.*
  )
  SELECT claimed.id, draft.id, participant.id, claimed.campaign_id,
         participant.email, draft.subject, draft.sender_name, draft.sender_email,
         draft.html_body, draft.approval_status, claimed.scheduled_for
  FROM claimed JOIN ai_campaign_drafts draft ON draft.id = claimed.draft_id
  JOIN participants participant ON participant.id = claimed.participant_id;
END $$;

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
      AND campaign.execution_mode = COALESCE(NULLIF(current_setting('hooklight.execution_mode', TRUE), ''), campaign.execution_mode)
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

