-- Hooklight LOCAL modes: n8n orchestration, one-message live guard and
-- idempotent Mailgun webhook receipts. This migration never enables sending.

ALTER TABLE campaigns
  ADD COLUMN IF NOT EXISTS execution_mode TEXT NOT NULL DEFAULT 'local_safe';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_execution_mode_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_execution_mode_valid
      CHECK (execution_mode IN ('local_safe', 'local_live_test'));
  END IF;
END
$$;

ALTER TABLE campaign_deliveries
  ADD COLUMN IF NOT EXISTS transport TEXT,
  ADD COLUMN IF NOT EXISTS provider_message_id TEXT;

CREATE TABLE IF NOT EXISTS live_test_authorizations (
  campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id) ON DELETE CASCADE,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  recipient_email TEXT NOT NULL,
  confirmation_text TEXT NOT NULL,
  confirmed_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  consumed_delivery_id UUID UNIQUE REFERENCES campaign_deliveries(id) ON DELETE RESTRICT,
  consumed_at TIMESTAMPTZ
);

ALTER TABLE live_test_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE live_test_authorizations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS live_test_authorizations_isolation ON live_test_authorizations;
CREATE POLICY live_test_authorizations_isolation ON live_test_authorizations
USING (organization_id = NULLIF(current_setting('hooklight.organization_id', TRUE), '')::UUID)
WITH CHECK (organization_id = NULLIF(current_setting('hooklight.organization_id', TRUE), '')::UUID);

GRANT SELECT, INSERT, UPDATE, DELETE ON live_test_authorizations TO hooklight_rls_runtime;

CREATE TABLE IF NOT EXISTS live_test_send_guard (
  singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
  delivery_id UUID UNIQUE REFERENCES campaign_deliveries(id) ON DELETE RESTRICT,
  reserved_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  outcome TEXT,
  provider_message_id TEXT
);

INSERT INTO live_test_send_guard (singleton) VALUES (TRUE)
ON CONFLICT (singleton) DO NOTHING;

REVOKE ALL ON live_test_send_guard FROM PUBLIC, hooklight_rls_runtime;

CREATE TABLE IF NOT EXISTS mailgun_webhook_receipts (
  provider_event_id TEXT PRIMARY KEY,
  signature_hash TEXT NOT NULL UNIQUE,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  delivery_id UUID NOT NULL REFERENCES campaign_deliveries(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL CHECK (event_type IN ('delivered', 'open', 'click', 'bounce')),
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE mailgun_webhook_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE mailgun_webhook_receipts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mailgun_webhook_receipts_isolation ON mailgun_webhook_receipts;
CREATE POLICY mailgun_webhook_receipts_isolation ON mailgun_webhook_receipts
USING (organization_id = NULLIF(current_setting('hooklight.organization_id', TRUE), '')::UUID)
WITH CHECK (organization_id = NULLIF(current_setting('hooklight.organization_id', TRUE), '')::UUID);

GRANT SELECT ON mailgun_webhook_receipts TO hooklight_rls_runtime;

CREATE UNIQUE INDEX IF NOT EXISTS idx_events_one_bounce_per_delivery
ON events (delivery_id, event_type)
WHERE delivery_id IS NOT NULL AND event_type = 'bounce';

CREATE OR REPLACE FUNCTION hooklight_claim_single_live_test_delivery(
  requested_campaign_id TEXT,
  requested_recipient_email TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW(),
  requested_claim_owner TEXT DEFAULT 'hooklight-live-test'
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
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
  guard_record RECORD;
  candidate_id UUID;
BEGIN
  SELECT * INTO guard_record
  FROM public.live_test_send_guard
  WHERE singleton = TRUE
  FOR UPDATE;

  IF guard_record.delivery_id IS NOT NULL THEN
    RETURN;
  END IF;

  SELECT delivery.id INTO candidate_id
  FROM public.campaign_deliveries delivery
  JOIN public.ai_campaign_drafts draft ON draft.id = delivery.draft_id
  JOIN public.participants participant ON participant.id = delivery.participant_id
  JOIN public.campaigns campaign ON campaign.id = delivery.campaign_id
  JOIN public.live_test_authorizations live_auth
    ON live_auth.campaign_id = campaign.id
   AND live_auth.organization_id = campaign.organization_id
   AND LOWER(live_auth.recipient_email) = LOWER(participant.email)
  WHERE delivery.campaign_id = requested_campaign_id
    AND LOWER(participant.email) = LOWER(requested_recipient_email)
    AND live_auth.consumed_delivery_id IS NULL
    AND delivery.status = 'planned'
    AND draft.approval_status = 'approved'
    AND campaign.execution_mode = 'local_live_test'
    AND campaign.status = 'running'
    AND campaign.is_active = TRUE
    AND campaign.activation_status = 'authorized'
    AND campaign.tracking_status = 'open'
    AND campaign.results_closed_at IS NULL
    AND reference_time BETWEEN campaign.start_date AND campaign.end_date
    AND (SELECT COUNT(*) FROM public.campaign_deliveries d WHERE d.campaign_id = campaign.id) = 1
  ORDER BY delivery.scheduled_for, delivery.id
  FOR UPDATE OF delivery SKIP LOCKED
  LIMIT 1;

  IF candidate_id IS NULL THEN
    RETURN;
  END IF;

  UPDATE public.campaign_deliveries
  SET status = 'claimed', claimed_at = reference_time,
      claim_owner = requested_claim_owner, transport = 'mailgun', updated_at = reference_time
  WHERE id = candidate_id;

  UPDATE public.live_test_send_guard
  SET delivery_id = candidate_id, reserved_at = reference_time,
      completed_at = NULL, outcome = 'reserved', provider_message_id = NULL
  WHERE singleton = TRUE;

  UPDATE public.live_test_authorizations
  SET consumed_delivery_id = candidate_id, consumed_at = reference_time
  WHERE live_test_authorizations.campaign_id = requested_campaign_id;

  RETURN QUERY
  SELECT
    delivery.id, draft.id, participant.id, delivery.campaign_id,
    participant.email, draft.subject, draft.sender_name, draft.sender_email,
    draft.html_body, draft.approval_status, delivery.scheduled_for
  FROM public.campaign_deliveries delivery
  JOIN public.ai_campaign_drafts draft ON draft.id = delivery.draft_id
  JOIN public.participants participant ON participant.id = delivery.participant_id
  WHERE delivery.id = candidate_id;
END
$$;

REVOKE ALL ON FUNCTION hooklight_claim_single_live_test_delivery(TEXT, TEXT, TIMESTAMPTZ, TEXT)
FROM PUBLIC, hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_record_mailgun_webhook(
  requested_provider_event_id TEXT,
  requested_signature_hash TEXT,
  requested_delivery_id UUID,
  requested_event_type TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW()
)
RETURNS TABLE (recorded BOOLEAN, campaign_id TEXT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
DECLARE
  delivery_record RECORD;
  inserted_receipt TEXT;
BEGIN
  IF requested_event_type NOT IN ('delivered', 'open', 'click', 'bounce') THEN
    RAISE EXCEPTION 'unsupported Mailgun event';
  END IF;

  SELECT delivery.campaign_id, delivery.participant_id, campaign.organization_id
  INTO delivery_record
  FROM public.campaign_deliveries delivery
  JOIN public.campaigns campaign ON campaign.id = delivery.campaign_id
  WHERE delivery.id = requested_delivery_id
    AND delivery.transport = 'mailgun'
    AND campaign.execution_mode = 'local_live_test'
    AND campaign.tracking_status = 'open'
    AND campaign.results_closed_at IS NULL;

  IF NOT FOUND THEN
    RETURN;
  END IF;

  INSERT INTO public.mailgun_webhook_receipts (
    provider_event_id, signature_hash, organization_id,
    campaign_id, delivery_id, event_type, received_at
  ) VALUES (
    requested_provider_event_id, requested_signature_hash,
    delivery_record.organization_id, delivery_record.campaign_id,
    requested_delivery_id, requested_event_type, reference_time
  )
  ON CONFLICT DO NOTHING
  RETURNING provider_event_id INTO inserted_receipt;

  IF inserted_receipt IS NULL THEN
    RETURN QUERY SELECT FALSE, delivery_record.campaign_id;
    RETURN;
  END IF;

  IF requested_event_type IN ('open', 'click', 'bounce') THEN
    INSERT INTO public.events (
      delivery_id, user_id, campaign_id, event_type,
      event_time, ip, user_agent, country
    ) VALUES (
      requested_delivery_id, delivery_record.participant_id,
      delivery_record.campaign_id, requested_event_type,
      reference_time, '', 'mailgun-signed-webhook', ''
    )
    ON CONFLICT DO NOTHING;
  END IF;

  IF requested_event_type = 'bounce' THEN
    UPDATE public.campaign_deliveries
    SET status = 'failed', failure_reason = 'Mailgun reported a permanent delivery failure', updated_at = reference_time
    WHERE id = requested_delivery_id;
  END IF;

  RETURN QUERY SELECT TRUE, delivery_record.campaign_id;
END
$$;

REVOKE ALL ON FUNCTION hooklight_record_mailgun_webhook(TEXT, TEXT, UUID, TEXT, TIMESTAMPTZ)
FROM PUBLIC, hooklight_rls_runtime;
