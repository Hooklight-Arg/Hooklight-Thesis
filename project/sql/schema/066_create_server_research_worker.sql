-- Automated ingestion has a separate role: pending public evidence only.
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='hooklight_research_runtime') THEN
  CREATE ROLE hooklight_research_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
 END IF;
 EXECUTE format('GRANT hooklight_research_runtime TO %I',current_user);
END $$;
ALTER TABLE brand_phishing_references ALTER COLUMN created_by DROP NOT NULL;
ALTER TABLE brand_phishing_references ADD COLUMN ingestion_origin TEXT NOT NULL DEFAULT 'human_command'
 CHECK(ingestion_origin IN ('human_command','catalog_research'));
ALTER TABLE brand_phishing_references ADD CONSTRAINT research_ingestion_actor CHECK
 ((ingestion_origin='human_command' AND created_by IS NOT NULL) OR
  (ingestion_origin='catalog_research' AND created_by IS NULL AND
   document->>'policy_version'='hooklight.documented-phishing.v2' AND
   document->>'verification' IN ('documented','insufficient') AND
   document->>'reviewed_by' IS NULL AND document->>'reviewed_at' IS NULL));
CREATE POLICY research_worker_read ON brand_phishing_references FOR SELECT TO hooklight_research_runtime
 USING(document->>'verification'<>'human_reviewed');
CREATE POLICY research_worker_insert ON brand_phishing_references FOR INSERT TO hooklight_research_runtime
 WITH CHECK(ingestion_origin='catalog_research' AND created_by IS NULL AND
  document->>'policy_version'='hooklight.documented-phishing.v2' AND
  document->>'verification' IN ('documented','insufficient') AND
  document->>'reviewed_by' IS NULL AND document->>'reviewed_at' IS NULL);
ALTER POLICY research_public_read ON brand_phishing_references TO hooklight_rls_runtime;
ALTER POLICY research_public_insert ON brand_phishing_references TO hooklight_rls_runtime;
ALTER POLICY research_public_reviewed_insert ON brand_phishing_references TO hooklight_rls_runtime;
ALTER POLICY candidates_public_read ON brand_research_candidates TO hooklight_rls_runtime;
ALTER POLICY research_enrollment_read ON brand_research_enrollment TO hooklight_rls_runtime;
ALTER TABLE brand_research_enrollment
 ADD COLUMN next_research_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 ADD COLUMN lease_token UUID, ADD COLUMN lease_until TIMESTAMPTZ,
 ADD COLUMN last_research_status TEXT NOT NULL DEFAULT 'pending_discovery'
 CHECK(last_research_status IN ('pending_discovery','researching','pending_human_review','generic','failed'));
CREATE TABLE brand_catalog_research_runs (
 id UUID PRIMARY KEY,brand_id UUID NOT NULL REFERENCES brand_catalog(id),
 started_at TIMESTAMPTZ NOT NULL DEFAULT now(),finished_at TIMESTAMPTZ,
 status TEXT NOT NULL CHECK(status IN ('researching','pending_human_review','generic','failed','lease_expired')),
 reference_id UUID REFERENCES brand_phishing_references(id),
 queries INTEGER NOT NULL DEFAULT 0 CHECK(queries BETWEEN 0 AND 3),
 error_code TEXT CHECK(error_code ~ '^[a-z_]{1,80}$'),
 CHECK((status='pending_human_review')=(reference_id IS NOT NULL))
);
CREATE INDEX catalog_research_due ON brand_research_enrollment(next_research_at,brand_id);
CREATE FUNCTION hooklight_catalog_research_run_finish() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF TG_OP='DELETE' THEN
  RAISE EXCEPTION 'La investigación conserva su historial.' USING ERRCODE='23514';
 END IF;
 IF OLD.status<>'researching' OR (NEW.id,NEW.brand_id,NEW.started_at) IS DISTINCT FROM (OLD.id,OLD.brand_id,OLD.started_at)
    OR NEW.finished_at IS NULL OR NEW.status='researching' THEN
  RAISE EXCEPTION 'Un intento finalizado no se reescribe.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER catalog_research_run_finish BEFORE UPDATE OR DELETE ON brand_catalog_research_runs
 FOR EACH ROW EXECUTE FUNCTION hooklight_catalog_research_run_finish();
ALTER TABLE brand_catalog_research_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_catalog_research_runs FORCE ROW LEVEL SECURITY;
REVOKE ALL ON brand_catalog_research_runs FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON brand_catalog_research_runs TO hooklight_rls_runtime;
CREATE POLICY catalog_research_human_read ON brand_catalog_research_runs FOR SELECT TO hooklight_rls_runtime USING
 (current_setting('hooklight.token_kind',true)='user' AND
 (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager') OR hooklight_read_authority(hooklight_current_organization_id(),'approver')));
GRANT USAGE ON SCHEMA public TO hooklight_research_runtime;
-- Existing INSERT validation plans its authority expression even for pending rows.
-- This boolean check grants no write authority; worker INSERT policy still rejects human_reviewed.
GRANT EXECUTE ON FUNCTION hooklight_read_authority(UUID,TEXT) TO hooklight_research_runtime;
GRANT SELECT ON brand_catalog,brand_aliases,brand_phishing_references,brand_research_candidates,
 brand_research_enrollment,brand_catalog_research_runs TO hooklight_research_runtime;
GRANT INSERT ON brand_phishing_references,brand_research_candidates,brand_catalog_research_runs TO hooklight_research_runtime;
GRANT UPDATE ON brand_research_enrollment,brand_research_candidates,brand_catalog_research_runs TO hooklight_research_runtime;
CREATE POLICY research_worker_enrollment ON brand_research_enrollment TO hooklight_research_runtime USING(true) WITH CHECK(true);
CREATE POLICY research_worker_candidates ON brand_research_candidates TO hooklight_research_runtime USING(true) WITH CHECK(true);
CREATE POLICY research_worker_runs ON brand_catalog_research_runs TO hooklight_research_runtime USING(true) WITH CHECK(true);
-- No grants on reviews, bindings, recipients, campaigns or deliveries; no worker approval path.
