-- New tests opt in through a new campaign. Never reset or update the legacy guard.
ALTER TABLE ai_campaign_drafts ADD COLUMN IF NOT EXISTS generation_provider TEXT;
ALTER TABLE ai_campaign_drafts ADD COLUMN IF NOT EXISTS generation_model TEXT;

CREATE TABLE live_test_runs (
  campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id) ON DELETE RESTRICT,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  recipient_email TEXT NOT NULL,
  created_by UUID NOT NULL REFERENCES app_users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  client_user_id UUID REFERENCES app_users(id),
  state TEXT NOT NULL DEFAULT 'draft' CHECK (state IN ('draft','approved','armed','reserved','accepted','accepted_unconfirmed','failed_or_uncertain')),
  approved_content JSONB,
  approved_by UUID REFERENCES app_users(id),
  approved_at TIMESTAMPTZ,
  armed_at TIMESTAMPTZ,
  reviewed_preview_hash TEXT,
  delivery_id UUID UNIQUE REFERENCES campaign_deliveries(id) ON DELETE RESTRICT,
  reserved_at TIMESTAMPTZ,
  completed_at TIMESTAMPTZ,
  provider_message_id TEXT
);
ALTER TABLE live_test_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE live_test_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY live_test_runs_isolation ON live_test_runs
USING (organization_id = hooklight_current_organization_id())
WITH CHECK (organization_id = hooklight_current_organization_id());
GRANT SELECT, INSERT, UPDATE ON live_test_runs TO hooklight_rls_runtime;

-- Only a brand-new, inactive, empty campaign can be enrolled, never history.
CREATE FUNCTION hooklight_validate_new_live_test() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM campaigns c WHERE c.id=NEW.campaign_id
      AND c.organization_id=NEW.organization_id AND c.execution_mode='local_live_test'
      AND c.status='draft' AND NOT c.is_active AND c.results_closed_at IS NULL
      AND c.created_at=transaction_timestamp())
    OR EXISTS (SELECT 1 FROM campaign_deliveries WHERE campaign_id=NEW.campaign_id)
    OR EXISTS (SELECT 1 FROM live_test_authorizations WHERE campaign_id=NEW.campaign_id)
  THEN RAISE EXCEPTION 'Only new empty live campaigns may be enrolled'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER validate_new_live_test BEFORE INSERT ON live_test_runs
FOR EACH ROW EXECUTE FUNCTION hooklight_validate_new_live_test();

CREATE FUNCTION hooklight_live_content(requested_draft UUID) RETURNS JSONB
LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object('draft_id',d.id,'participant_id',p.id,
    'recipient',lower(p.email),'subject',d.subject,'sender_name',left(regexp_replace(d.sender_name,E'[\\r\\n<>]',' ','g'),80),
    'sender_email','no-reply@mg.hooklight.org','html_body',d.html_body,
    'generation_mode',d.generation_mode,'provider',d.generation_provider,'model',d.generation_model)
  FROM ai_campaign_drafts d JOIN participants p ON p.id=d.participant_id
  WHERE d.id=requested_draft
$$;

CREATE FUNCTION hooklight_claim_repeatable_live_test(
  requested_campaign TEXT, requested_recipient TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW(), requested_owner TEXT DEFAULT 'hooklight-live-test'
) RETURNS TABLE (delivery_id UUID,draft_id UUID,user_id UUID,campaign_id TEXT,
  email TEXT,subject TEXT,sender_name TEXT,sender_email TEXT,html_body TEXT,
  approval_status TEXT,scheduled_for TIMESTAMPTZ)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE candidate UUID;
BEGIN
  -- Serializes reservations across tests, including concurrent different campaigns.
  PERFORM pg_advisory_xact_lock(742392);
  IF EXISTS (SELECT 1 FROM public.live_test_runs r
      WHERE r.state='reserved' OR r.reserved_at > reference_time-INTERVAL '10 minutes')
  THEN RETURN; END IF;
  SELECT d.id INTO candidate FROM public.live_test_runs r
    JOIN public.campaigns c ON c.id=r.campaign_id AND c.organization_id=r.organization_id
    JOIN public.campaign_deliveries d ON d.id=r.delivery_id AND d.campaign_id=c.id AND d.organization_id=c.organization_id
    JOIN public.ai_campaign_drafts a ON a.id=d.draft_id AND a.organization_id=c.organization_id
    JOIN public.participants p ON p.id=d.participant_id AND p.organization_id=c.organization_id
  WHERE c.id=requested_campaign AND c.execution_mode='local_live_test'
    AND r.state='armed' AND r.armed_at BETWEEN reference_time-INTERVAL '120 seconds' AND reference_time
    AND r.reserved_at IS NULL AND r.reviewed_preview_hash IS NOT NULL
    AND lower(r.recipient_email)=lower(requested_recipient) AND lower(p.email)=lower(requested_recipient)
    AND p.consent AND a.approval_status='approved' AND a.generation_mode='ai_provider'
    AND r.approved_content=public.hooklight_live_content(a.id)
    AND c.status='running' AND c.is_active AND c.activation_status='authorized'
    AND c.tracking_status='open' AND c.results_closed_at IS NULL
    AND reference_time BETWEEN c.start_date AND c.end_date AND reference_time<c.results_close_at
    AND d.status='planned' AND d.scheduled_for<=reference_time
    AND (SELECT count(*) FROM public.campaign_deliveries x WHERE x.campaign_id=c.id)=1
  FOR UPDATE OF r,c,d,a,p;
  IF candidate IS NULL THEN RETURN; END IF;
  UPDATE public.live_test_runs SET state='reserved',reserved_at=reference_time WHERE live_test_runs.delivery_id=candidate;
  UPDATE public.campaign_deliveries SET status='claimed',claimed_at=reference_time,
    claim_owner=requested_owner,transport='mailgun',updated_at=reference_time WHERE id=candidate;
  RETURN QUERY SELECT d.id,a.id,p.id,d.campaign_id,p.email,a.subject,a.sender_name,
    'no-reply@mg.hooklight.org'::text,a.html_body,a.approval_status,d.scheduled_for
    FROM public.campaign_deliveries d JOIN public.ai_campaign_drafts a ON a.id=d.draft_id
    JOIN public.participants p ON p.id=d.participant_id WHERE d.id=candidate;
END $$;
REVOKE ALL ON FUNCTION hooklight_claim_repeatable_live_test(TEXT,TEXT,TIMESTAMPTZ,TEXT) FROM PUBLIC,hooklight_rls_runtime;

CREATE FUNCTION hooklight_live_slot_available() RETURNS BOOLEAN
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
  SELECT NOT EXISTS (SELECT 1 FROM public.live_test_runs
    WHERE state IN ('armed','reserved','accepted_unconfirmed') OR reserved_at>NOW()-INTERVAL '10 minutes')
$$;
REVOKE ALL ON FUNCTION hooklight_live_slot_available() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_live_slot_available() TO hooklight_rls_runtime;

-- A signed provider callback can race the response carrying its message-id.
-- Keep only correlation/event metadata, never raw payloads or recipient addresses.
CREATE TABLE live_test_pending_webhooks (
  provider_event_id TEXT PRIMARY KEY,
  signature_hash TEXT NOT NULL UNIQUE,
  provider_message_id TEXT NOT NULL,
  event_type TEXT NOT NULL CHECK (event_type IN ('delivered','open','click','bounce')),
  occurred_at TIMESTAMPTZ NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
REVOKE ALL ON live_test_pending_webhooks FROM PUBLIC,hooklight_rls_runtime;
