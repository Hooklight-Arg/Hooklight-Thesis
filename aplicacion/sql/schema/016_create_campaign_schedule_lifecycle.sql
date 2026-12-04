-- Hooklight - ciclo horario automatico de campanas autorizadas.
-- Las fechas elegidas por la autoridad se interpretan en Argentina:
-- inicio 07:00 y finalizacion 23:00.

ALTER TABLE campaigns
  ADD COLUMN IF NOT EXISTS schedule_timezone TEXT NOT NULL DEFAULT 'America/Argentina/Buenos_Aires',
  ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS completed_at TIMESTAMPTZ;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_schedule_window_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_schedule_window_valid
      CHECK (start_date IS NULL OR end_date IS NULL OR start_date < end_date) NOT VALID;
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_campaigns_schedule_lifecycle
ON campaigns (status, start_date, end_date)
WHERE status IN ('approved', 'scheduled', 'running');

-- Se repite de forma idempotente para que esta migracion pueda validarse
-- tambien en instalaciones locales anteriores a la migracion de identidad.
CREATE OR REPLACE FUNCTION hooklight_current_organization_id()
RETURNS UUID
LANGUAGE SQL
STABLE
AS $$
  SELECT NULLIF(current_setting('hooklight.organization_id', TRUE), '')::uuid
$$;

CREATE TABLE IF NOT EXISTS campaign_schedule_transitions (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  previous_status TEXT NOT NULL,
  current_status TEXT NOT NULL,
  reason TEXT NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_campaign_schedule_transitions_org_time
ON campaign_schedule_transitions (organization_id, occurred_at DESC);

ALTER TABLE campaign_schedule_transitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_schedule_transitions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS campaign_schedule_transitions_isolation ON campaign_schedule_transitions;
CREATE POLICY campaign_schedule_transitions_isolation ON campaign_schedule_transitions
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

CREATE OR REPLACE FUNCTION hooklight_campaign_window_start(local_date DATE)
RETURNS TIMESTAMPTZ
LANGUAGE SQL
STABLE
STRICT
AS $$
  SELECT (local_date + TIME '07:00') AT TIME ZONE 'America/Argentina/Buenos_Aires'
$$;

CREATE OR REPLACE FUNCTION hooklight_campaign_window_end(local_date DATE)
RETURNS TIMESTAMPTZ
LANGUAGE SQL
STABLE
STRICT
AS $$
  SELECT (local_date + TIME '23:00') AT TIME ZONE 'America/Argentina/Buenos_Aires'
$$;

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
      c.is_active AS old_is_active,
      CASE
        WHEN reference_time > c.end_date THEN 'completed'
        WHEN reference_time >= c.start_date AND reference_time <= c.end_date THEN 'running'
        ELSE 'scheduled'
      END AS next_status
    FROM campaigns c
    WHERE c.status IN ('approved', 'scheduled', 'running')
      AND c.start_date IS NOT NULL
      AND c.end_date IS NOT NULL
    FOR UPDATE
  ), changed AS (
    UPDATE campaigns c
    SET
      status = candidates.next_status,
      is_active = (candidates.next_status = 'running'),
      started_at = CASE
        WHEN candidates.next_status = 'running' AND c.started_at IS NULL THEN reference_time
        ELSE c.started_at
      END,
      completed_at = CASE
        WHEN candidates.next_status = 'completed' AND c.completed_at IS NULL THEN reference_time
        ELSE c.completed_at
      END
    FROM candidates
    WHERE c.id = candidates.id
      AND (
        c.status IS DISTINCT FROM candidates.next_status
        OR c.is_active IS DISTINCT FROM (candidates.next_status = 'running')
      )
    RETURNING c.id, c.organization_id, candidates.old_status, c.status, c.is_active
  ), audited AS (
    INSERT INTO campaign_schedule_transitions (
      id,
      organization_id,
      campaign_id,
      previous_status,
      current_status,
      reason,
      occurred_at
    )
    SELECT
      md5(random()::text || clock_timestamp()::text || changed.id)::uuid,
      changed.organization_id,
      changed.id,
      changed.old_status,
      changed.status,
      'automatic_window_07_00_to_23_00_argentina',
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
      AND c.start_date IS NOT NULL
      AND c.end_date IS NOT NULL
      AND reference_time >= c.start_date
      AND reference_time <= c.end_date
  )
$$;
