-- B03: additive receipt, tenant-consistent links and durable retry protection.
-- No historical updates, inferred consent, organization creation or sending.
CREATE UNIQUE INDEX IF NOT EXISTS campaigns_contextual_identity
  ON campaigns(id,organization_id,authorization_id);
CREATE UNIQUE INDEX IF NOT EXISTS authorizations_contextual_identity
  ON organization_authorizations(id,organization_id);
CREATE UNIQUE INDEX IF NOT EXISTS intakes_contextual_identity
  ON intake_submissions(id,organization_id);

CREATE TABLE IF NOT EXISTS campaign_creation_requests (
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK (request_hash ~ '^[a-f0-9]{64}$'),
  campaign_id TEXT NOT NULL UNIQUE,
  authorization_id UUID NOT NULL,
  intake_submission_id UUID,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (organization_id,idempotency_key),
  FOREIGN KEY (campaign_id,organization_id,authorization_id)
    REFERENCES campaigns(id,organization_id,authorization_id) ON DELETE RESTRICT,
  FOREIGN KEY (authorization_id,organization_id)
    REFERENCES organization_authorizations(id,organization_id) ON DELETE RESTRICT,
  FOREIGN KEY (intake_submission_id,organization_id)
    REFERENCES intake_submissions(id,organization_id) ON DELETE RESTRICT,
  CHECK (intake_submission_id IS NULL OR intake_submission_id=authorization_id)
);
ALTER TABLE campaign_creation_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_creation_requests FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS contextual_campaign_read ON campaign_creation_requests;
CREATE POLICY contextual_campaign_read ON campaign_creation_requests FOR SELECT
  USING (organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS contextual_campaign_insert ON campaign_creation_requests;
CREATE POLICY contextual_campaign_insert ON campaign_creation_requests FOR INSERT
  WITH CHECK (organization_id=hooklight_current_organization_id());
REVOKE ALL ON campaign_creation_requests FROM PUBLIC, hooklight_rls_runtime;
GRANT SELECT, INSERT ON campaign_creation_requests TO hooklight_rls_runtime;

-- New contextual campaigns remain non-executable until B10 supplies the new
-- execution contract. Legacy campaigns are untouched, including closed/live ones.
CREATE OR REPLACE FUNCTION hooklight_contextual_campaign_execution_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
  IF (NEW.is_active OR NEW.status='running' OR NEW.activation_status='authorized')
     AND EXISTS (SELECT 1 FROM public.campaign_creation_requests WHERE campaign_id=NEW.id) THEN
    RAISE EXCEPTION 'La ejecución de esta campaña aún no está habilitada.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS contextual_campaign_execution_gate ON campaigns;
CREATE TRIGGER contextual_campaign_execution_gate
BEFORE UPDATE OF is_active,status,activation_status ON campaigns
FOR EACH ROW EXECUTE FUNCTION hooklight_contextual_campaign_execution_gate();
