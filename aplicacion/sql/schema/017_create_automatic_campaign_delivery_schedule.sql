-- Hooklight - programacion automatica y segura de entregas por participante.
-- Este script no activa workflows ni envia correos. La ejecucion externa debe
-- continuar requiriendo drafts aprobados y reclamar una sola entrega por vez.

ALTER TABLE campaigns
  ADD COLUMN IF NOT EXISTS emails_per_participant SMALLINT NOT NULL DEFAULT 4,
  ADD COLUMN IF NOT EXISTS first_scheduled_email_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS last_scheduled_email_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS results_close_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS results_closed_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS tracking_status TEXT NOT NULL DEFAULT 'pending';

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_emails_per_participant_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_emails_per_participant_valid
      CHECK (emails_per_participant BETWEEN 1 AND 32);
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaigns_tracking_status_valid'
      AND conrelid = 'campaigns'::regclass
  ) THEN
    ALTER TABLE campaigns
      ADD CONSTRAINT campaigns_tracking_status_valid
      CHECK (tracking_status IN ('pending', 'open', 'closed'));
  END IF;
END
$$;

CREATE TABLE IF NOT EXISTS campaign_deliveries (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
  participant_id UUID NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
  draft_id UUID UNIQUE REFERENCES ai_campaign_drafts(id) ON DELETE SET NULL,
  sequence_number SMALLINT NOT NULL CHECK (sequence_number BETWEEN 1 AND 32),
  scheduled_for TIMESTAMPTZ NOT NULL,
  scheduled_local_date DATE NOT NULL,
  scheduled_local_time TIME NOT NULL,
  scheduled_minute SMALLINT NOT NULL CHECK (scheduled_minute BETWEEN 420 AND 1380),
  status TEXT NOT NULL DEFAULT 'planned'
    CHECK (status IN ('planned', 'claimed', 'sent', 'failed', 'cancelled')),
  claimed_at TIMESTAMPTZ,
  claim_owner TEXT,
  sent_at TIMESTAMPTZ,
  failure_reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (campaign_id, participant_id, sequence_number),
  UNIQUE (campaign_id, participant_id, scheduled_local_date),
  UNIQUE (campaign_id, scheduled_for),
  CHECK (scheduled_local_time >= TIME '07:00' AND scheduled_local_time <= TIME '23:00')
);

CREATE INDEX IF NOT EXISTS idx_campaign_deliveries_due
ON campaign_deliveries (scheduled_for, id)
WHERE status = 'planned';

CREATE INDEX IF NOT EXISTS idx_campaign_deliveries_campaign_status
ON campaign_deliveries (campaign_id, status, scheduled_for);

-- Refuerzo para instalaciones que ejecutaron una revision anterior de 017.
ALTER TABLE campaign_deliveries ADD COLUMN IF NOT EXISTS scheduled_minute SMALLINT;
UPDATE campaign_deliveries
SET scheduled_minute = EXTRACT(HOUR FROM scheduled_local_time)::smallint * 60
  + EXTRACT(MINUTE FROM scheduled_local_time)::smallint
WHERE scheduled_minute IS NULL;
ALTER TABLE campaign_deliveries ALTER COLUMN scheduled_minute SET NOT NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'campaign_deliveries_scheduled_minute_valid'
      AND conrelid = 'campaign_deliveries'::regclass
  ) THEN
    ALTER TABLE campaign_deliveries
      ADD CONSTRAINT campaign_deliveries_scheduled_minute_valid
      CHECK (scheduled_minute BETWEEN 420 AND 1380);
  END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_campaign_deliveries_org_local_minute
ON campaign_deliveries (organization_id, scheduled_local_date, scheduled_minute);

ALTER TABLE campaign_deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_deliveries FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS campaign_deliveries_isolation ON campaign_deliveries;
CREATE POLICY campaign_deliveries_isolation ON campaign_deliveries
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE events ADD COLUMN IF NOT EXISTS delivery_id UUID;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.table_constraints
    WHERE constraint_name = 'fk_events_campaign_delivery'
      AND table_name = 'events'
  ) THEN
    ALTER TABLE events
      ADD CONSTRAINT fk_events_campaign_delivery
      FOREIGN KEY (delivery_id) REFERENCES campaign_deliveries(id)
      ON DELETE SET NULL;
  END IF;
END
$$;

-- Un evento sent identifica una entrega, no solo la pareja participante/campana.
-- Asi cuatro correos autorizados no se confunden y un reintento no duplica envio.
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_one_sent_per_delivery
ON events (delivery_id)
WHERE event_type = 'sent' AND delivery_id IS NOT NULL;

CREATE OR REPLACE FUNCTION hooklight_validate_campaign_delivery()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
  campaign_record RECORD;
  local_timestamp TIMESTAMP;
BEGIN
  SELECT organization_id, start_date, end_date, emails_per_participant
  INTO campaign_record
  FROM campaigns
  WHERE id = NEW.campaign_id;

  IF campaign_record.organization_id IS DISTINCT FROM NEW.organization_id THEN
    RAISE EXCEPTION 'delivery organization does not match campaign organization';
  END IF;
  IF NEW.sequence_number > campaign_record.emails_per_participant THEN
    RAISE EXCEPTION 'delivery sequence exceeds campaign emails_per_participant';
  END IF;
  IF campaign_record.start_date IS NULL OR campaign_record.end_date IS NULL
     OR NEW.scheduled_for < campaign_record.start_date
     OR NEW.scheduled_for > campaign_record.end_date THEN
    RAISE EXCEPTION 'delivery is outside the authorized campaign window';
  END IF;

  local_timestamp := NEW.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires';
  IF local_timestamp::date IS DISTINCT FROM NEW.scheduled_local_date
     OR local_timestamp::time(0) IS DISTINCT FROM NEW.scheduled_local_time::time(0)
     OR (EXTRACT(HOUR FROM local_timestamp)::smallint * 60
       + EXTRACT(MINUTE FROM local_timestamp)::smallint) IS DISTINCT FROM NEW.scheduled_minute THEN
    RAISE EXCEPTION 'delivery local date/time does not match America/Argentina/Buenos_Aires';
  END IF;
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS campaign_deliveries_validate ON campaign_deliveries;
CREATE TRIGGER campaign_deliveries_validate
BEFORE INSERT OR UPDATE OF organization_id, campaign_id, sequence_number, scheduled_for,
  scheduled_local_date, scheduled_local_time, scheduled_minute
ON campaign_deliveries
FOR EACH ROW EXECUTE FUNCTION hooklight_validate_campaign_delivery();

CREATE OR REPLACE FUNCTION hooklight_refresh_campaign_delivery_bounds()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
  target_campaign_id TEXT;
BEGIN
  target_campaign_id := COALESCE(NEW.campaign_id, OLD.campaign_id);
  UPDATE campaigns c
  SET
    first_scheduled_email_at = bounds.first_email_at,
    last_scheduled_email_at = bounds.last_email_at,
    results_close_at = bounds.last_email_at + INTERVAL '72 hours'
  FROM (
    SELECT
      MIN(scheduled_for) AS first_email_at,
      MAX(COALESCE(sent_at, scheduled_for)) AS last_email_at
    FROM campaign_deliveries
    WHERE campaign_id = target_campaign_id
      AND status <> 'cancelled'
  ) bounds
  WHERE c.id = target_campaign_id;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS campaign_deliveries_refresh_bounds ON campaign_deliveries;
CREATE TRIGGER campaign_deliveries_refresh_bounds
AFTER INSERT OR UPDATE OF scheduled_for, status, sent_at OR DELETE
ON campaign_deliveries
FOR EACH ROW EXECUTE FUNCTION hooklight_refresh_campaign_delivery_bounds();

-- Reemplaza el avance de 016: la campana sigue recolectando aperturas y clicks
-- las 24 horas hasta 72 horas despues de la ultima entrega programada.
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
        WHEN reference_time >= c.results_close_at THEN 'completed'
        WHEN reference_time >= c.first_scheduled_email_at THEN 'running'
        ELSE 'scheduled'
      END AS next_status,
      CASE
        WHEN reference_time >= c.results_close_at THEN 'closed'
        WHEN reference_time >= c.first_scheduled_email_at THEN 'open'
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
      is_active = (candidates.next_status = 'running'),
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
        OR c.is_active IS DISTINCT FROM (candidates.next_status = 'running')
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
      'automatic_delivery_schedule_and_72_hour_results_close',
      reference_time
    FROM changed
    RETURNING campaign_schedule_transitions.campaign_id
  )
  SELECT changed.id, changed.old_status, changed.status, changed.is_active
  FROM changed
  JOIN audited ON audited.campaign_id = changed.id;
END
$$;

CREATE OR REPLACE FUNCTION hooklight_tracking_may_record(
  requested_campaign_id TEXT,
  requested_delivery_id UUID,
  reference_time TIMESTAMPTZ DEFAULT NOW()
)
RETURNS BOOLEAN
LANGUAGE SQL
STABLE
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM campaigns c
    JOIN campaign_deliveries d ON d.campaign_id = c.id
    WHERE c.id = requested_campaign_id
      AND d.id = requested_delivery_id
      AND d.status = 'sent'
      AND c.tracking_status = 'open'
      AND c.results_close_at IS NOT NULL
      AND reference_time <= c.results_close_at
  )
$$;

-- Reclama como maximo una entrega vencida por ejecucion. SKIP LOCKED y el
-- cambio previo a claimed evitan que dos workers obtengan el mismo correo.
-- Las entregas claimed no se reintentan automaticamente: requieren revision
-- explicita si el proveedor falla, priorizando no duplicar envios reales.
CREATE OR REPLACE FUNCTION hooklight_claim_due_campaign_delivery(
  reference_time TIMESTAMPTZ DEFAULT NOW(),
  requested_claim_owner TEXT DEFAULT 'hooklight-disabled-worker'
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
  -- El avance debe ejecutarse como una sentencia previa. Si se incluye dentro
  -- del mismo CTE que busca la entrega, PostgreSQL puede conservar el snapshot
  -- anterior y no ver que la campana acaba de pasar de scheduled a running.
  PERFORM * FROM hooklight_advance_campaign_schedule(reference_time);

  RETURN QUERY
  WITH candidate AS MATERIALIZED (
    SELECT delivery.id
    FROM campaign_deliveries delivery
    JOIN ai_campaign_drafts draft ON draft.id = delivery.draft_id
    JOIN campaigns campaign ON campaign.id = delivery.campaign_id
    WHERE delivery.status = 'planned'
      AND delivery.scheduled_for <= reference_time
      AND draft.approval_status = 'approved'
      AND campaign.status = 'running'
      AND campaign.is_active = TRUE
      AND hooklight_campaign_may_send(campaign.id, reference_time)
      AND NOT EXISTS (
        SELECT 1 FROM events event
        WHERE event.delivery_id = delivery.id AND event.event_type = 'sent'
      )
    ORDER BY delivery.scheduled_for, delivery.id
    FOR UPDATE OF delivery SKIP LOCKED
    LIMIT 1
  ), claimed AS (
    UPDATE campaign_deliveries delivery
    SET
      status = 'claimed',
      claimed_at = reference_time,
      claim_owner = requested_claim_owner,
      updated_at = reference_time
    FROM candidate
    WHERE delivery.id = candidate.id
    RETURNING delivery.*
  )
  SELECT
    claimed.id,
    draft.id,
    participant.id,
    claimed.campaign_id,
    participant.email,
    draft.subject,
    draft.sender_name,
    draft.sender_email,
    draft.html_body,
    draft.approval_status,
    claimed.scheduled_for
  FROM claimed
  JOIN ai_campaign_drafts draft ON draft.id = claimed.draft_id
  JOIN participants participant ON participant.id = claimed.participant_id;
END
$$;
