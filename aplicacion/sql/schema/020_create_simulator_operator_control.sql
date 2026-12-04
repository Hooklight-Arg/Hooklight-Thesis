-- Hooklight Simulator - control operativo interno, auditoria y activacion humana.
-- Esta migracion no activa workflows ni envia correos.

-- La conexion LOCAL existente usa el propietario de la base. El panel baja
-- cada transaccion a este rol sin BYPASSRLS para que FORCE ROW LEVEL SECURITY
-- se aplique tambien cuando el proceso fue iniciado por ese propietario.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hooklight_rls_runtime') THEN
    CREATE ROLE hooklight_rls_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
  EXECUTE format('GRANT hooklight_rls_runtime TO %I', CURRENT_USER);
END
$$;

ALTER TABLE intake_submissions
  ADD COLUMN IF NOT EXISTS operator_review_status TEXT NOT NULL DEFAULT 'pending',
  ADD COLUMN IF NOT EXISTS operator_reviewed_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS operator_reviewed_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS operator_review_notes TEXT;

ALTER TABLE ai_campaign_drafts
  ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  ADD COLUMN IF NOT EXISTS reviewed_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS review_notes TEXT;

ALTER TABLE campaigns
  ADD COLUMN IF NOT EXISTS activation_status TEXT NOT NULL DEFAULT 'pending',
  ADD COLUMN IF NOT EXISTS activation_approved_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS activation_approved_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS deactivation_reason TEXT;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'intake_submissions_operator_review_status_valid'
      AND conrelid = 'intake_submissions'::regclass
  ) THEN
    ALTER TABLE intake_submissions
      ADD CONSTRAINT intake_submissions_operator_review_status_valid
      CHECK (operator_review_status IN ('pending', 'approved', 'correction_requested', 'rejected'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_activation_status_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_activation_status_valid
      CHECK (activation_status IN ('pending', 'authorized', 'revoked'));
  END IF;
END
$$;

ALTER TABLE ai_campaign_drafts DROP CONSTRAINT IF EXISTS ai_campaign_drafts_approval_status_check;
ALTER TABLE ai_campaign_drafts
  ADD CONSTRAINT ai_campaign_drafts_approval_status_check
  CHECK (approval_status IN ('draft', 'correction_requested', 'approved', 'rejected', 'sent'));

ALTER TABLE events DROP CONSTRAINT IF EXISTS events_event_type_check;
ALTER TABLE events
  ADD CONSTRAINT events_event_type_check
  CHECK (event_type IN ('sent', 'open', 'click', 'bounce'));

CREATE INDEX IF NOT EXISTS idx_intake_submissions_org_operator_review
ON intake_submissions (organization_id, operator_review_status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_campaigns_org_activation
ON campaigns (organization_id, activation_status, status);

CREATE INDEX IF NOT EXISTS idx_ai_campaign_drafts_campaign_review
ON ai_campaign_drafts (organization_id, campaign_id, approval_status, variant_number);

CREATE OR REPLACE FUNCTION hooklight_require_human_activation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  IF NEW.is_active = TRUE AND (
    NEW.activation_status <> 'authorized'
    OR NEW.activation_approved_by IS NULL
    OR NEW.activation_approved_at IS NULL
  ) THEN
    RAISE EXCEPTION 'campaign requires explicit human activation';
  END IF;
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS campaigns_require_human_activation ON campaigns;
CREATE TRIGGER campaigns_require_human_activation
BEFORE INSERT OR UPDATE OF is_active, activation_status, activation_approved_by, activation_approved_at
ON campaigns
FOR EACH ROW EXECUTE FUNCTION hooklight_require_human_activation();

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
      c.id,
      c.organization_id,
      c.status AS old_status,
      CASE
        WHEN c.activation_status = 'authorized' AND reference_time >= c.results_close_at THEN 'completed'
        WHEN c.activation_status = 'authorized' AND reference_time >= c.first_scheduled_email_at THEN 'running'
        ELSE 'scheduled'
      END AS next_status,
      CASE
        WHEN c.activation_status = 'authorized' AND reference_time >= c.results_close_at THEN 'closed'
        WHEN c.activation_status = 'authorized' AND reference_time >= c.first_scheduled_email_at THEN 'open'
        ELSE 'pending'
      END AS next_tracking_status
    FROM campaigns c
    WHERE c.status IN ('approved', 'scheduled', 'running')
      AND c.first_scheduled_email_at IS NOT NULL
      AND c.results_close_at IS NOT NULL
    FOR UPDATE
  ), changed AS (
    UPDATE campaigns c
    SET
      status = candidates.next_status,
      tracking_status = candidates.next_tracking_status,
      is_active = (
        candidates.next_status = 'running'
        AND c.activation_status = 'authorized'
        AND c.activation_approved_by IS NOT NULL
        AND c.activation_approved_at IS NOT NULL
      ),
      started_at = CASE
        WHEN candidates.next_status = 'running' AND c.started_at IS NULL THEN reference_time
        ELSE c.started_at
      END,
      completed_at = CASE
        WHEN candidates.next_status = 'completed' AND c.completed_at IS NULL THEN reference_time
        ELSE c.completed_at
      END,
      results_closed_at = CASE
        WHEN candidates.next_status = 'completed' AND c.results_closed_at IS NULL THEN reference_time
        ELSE c.results_closed_at
      END
    FROM candidates
    WHERE c.id = candidates.id
      AND (
        c.status IS DISTINCT FROM candidates.next_status
        OR c.tracking_status IS DISTINCT FROM candidates.next_tracking_status
        OR c.is_active IS DISTINCT FROM (
          candidates.next_status = 'running'
          AND c.activation_status = 'authorized'
          AND c.activation_approved_by IS NOT NULL
          AND c.activation_approved_at IS NOT NULL
        )
      )
    RETURNING c.id, c.organization_id, candidates.old_status, c.status, c.is_active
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
      'human_activation_gate_and_72_hour_results_close',
      reference_time
    FROM changed
    RETURNING campaign_schedule_transitions.campaign_id
  )
  SELECT changed.id, changed.old_status, changed.status, changed.is_active
  FROM changed
  JOIN audited ON audited.campaign_id = changed.id;
END
$$;

CREATE OR REPLACE FUNCTION hooklight_campaign_may_send(
  requested_campaign_id TEXT,
  reference_time TIMESTAMPTZ DEFAULT NOW()
)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM campaigns c
    WHERE c.id = requested_campaign_id
      AND c.status = 'running'
      AND c.is_active = TRUE
      AND c.activation_status = 'authorized'
      AND c.activation_approved_by IS NOT NULL
      AND c.activation_approved_at IS NOT NULL
      AND c.first_scheduled_email_at IS NOT NULL
      AND c.results_close_at IS NOT NULL
      AND reference_time >= c.first_scheduled_email_at
      AND reference_time <= c.results_close_at
  )
$$;

-- Lista minima y deliberada para que un operador interno pueda elegir una
-- organizacion sin abrir consultas multi-organizacion en el resto del panel.
CREATE OR REPLACE FUNCTION hooklight_operator_organizations(requesting_user_id UUID)
RETURNS TABLE (organization_id UUID, organization_name TEXT)
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp
AS $$
  SELECT organization.id, organization.name
  FROM public.organizations organization
  WHERE EXISTS (
    SELECT 1
    FROM public.organization_memberships membership
    WHERE membership.user_id = requesting_user_id
      AND membership.is_active = TRUE
      AND membership.role = 'platform_admin'
  )
  OR EXISTS (
    SELECT 1
    FROM public.organization_memberships membership
    WHERE membership.user_id = requesting_user_id
      AND membership.organization_id = organization.id
      AND membership.is_active = TRUE
  )
  ORDER BY organization.name, organization.id
$$;

REVOKE ALL ON FUNCTION hooklight_operator_organizations(UUID) FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO hooklight_rls_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO hooklight_rls_runtime;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hooklight_rls_runtime;

CREATE OR REPLACE VIEW recipient_metrics AS
SELECT
  c.organization_id,
  e.campaign_id,
  COALESCE(p.recipient_type, 'individual') AS recipient_type,
  CASE
    WHEN p.recipient_type = 'shared_mailbox'
      THEN COALESCE(NULLIF(BTRIM(p.shared_mailbox_label), ''), p.email)
    ELSE COALESCE(NULLIF(BTRIM(p.area), ''), 'N/A')
  END AS reporting_group,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_usage_scope ELSE NULL END
    AS shared_mailbox_usage_scope,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_estimated_users ELSE NULL END
    AS shared_mailbox_estimated_users,
  COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END) AS sent_recipients,
  COUNT(DISTINCT CASE WHEN e.event_type = 'open' THEN e.user_id END) AS open_recipients,
  COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END) AS click_recipients,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type = 'open' THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0) * 100,
    2
  ) AS open_rate_percent,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0) * 100,
    2
  ) AS click_rate_percent,
  COUNT(DISTINCT CASE WHEN e.event_type = 'bounce' THEN e.user_id END) AS bounced_recipients
FROM events e
LEFT JOIN participants p ON p.id = e.user_id
LEFT JOIN campaigns c ON c.id = e.campaign_id
GROUP BY
  c.organization_id,
  e.campaign_id,
  COALESCE(p.recipient_type, 'individual'),
  CASE
    WHEN p.recipient_type = 'shared_mailbox'
      THEN COALESCE(NULLIF(BTRIM(p.shared_mailbox_label), ''), p.email)
    ELSE COALESCE(NULLIF(BTRIM(p.area), ''), 'N/A')
  END,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_usage_scope ELSE NULL END,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_estimated_users ELSE NULL END;

ALTER VIEW recipient_metrics SET (security_invoker = true);
