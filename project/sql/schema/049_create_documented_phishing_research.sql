-- A: public evidence uses the EXISTING catalog. No historical attribution/backfill.
CREATE TABLE IF NOT EXISTS brand_phishing_references (
 id UUID PRIMARY KEY, brand_id UUID NOT NULL REFERENCES brand_catalog(id) ON DELETE RESTRICT,
 content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
 document JSONB NOT NULL CHECK(jsonb_typeof(document)='object'),
 CHECK(document ?& ARRAY['reference_id','brand_id','policy_version','verification','sources','features']),
 created_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(id,brand_id,content_hash), UNIQUE(brand_id,content_hash),
 CHECK(document->>'reference_id'=id::text AND document->>'brand_id'=brand_id::text),
 CHECK(document->>'policy_version'='hooklight.documented-phishing.v1'),
 CHECK(document->>'verification' IN ('insufficient','documented','human_reviewed'))
);
CREATE TABLE IF NOT EXISTS brand_research_runs (
 id UUID PRIMARY KEY, organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 campaign_id TEXT NOT NULL, email_id UUID NOT NULL, brand_id UUID NOT NULL REFERENCES brand_catalog(id) ON DELETE RESTRICT,
 actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'), idempotency_key UUID NOT NULL,
 cache_key TEXT NOT NULL CHECK(cache_key ~ '^[a-f0-9]{64}$'),
 status TEXT NOT NULL CHECK(status IN ('researching','documented','generic','failed')),
 result JSONB NOT NULL DEFAULT '{}'::jsonb,
 reference_id UUID REFERENCES brand_phishing_references(id) ON DELETE RESTRICT,
 queries INTEGER NOT NULL DEFAULT 0 CHECK(queries BETWEEN 0 AND 3),
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), expires_at TIMESTAMPTZ NOT NULL,
 UNIQUE(organization_id,idempotency_key),
 FOREIGN KEY(organization_id,campaign_id,email_id) REFERENCES campaign_emails(organization_id,campaign_id,id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS brand_research_cache ON brand_research_runs(organization_id,cache_key,expires_at);
CREATE TABLE IF NOT EXISTS campaign_revision_reference_bindings (
 organization_id UUID NOT NULL, campaign_id TEXT NOT NULL, email_id UUID NOT NULL,
 revision_id UUID NOT NULL, artifact_id UUID PRIMARY KEY,
 brand_id UUID REFERENCES brand_catalog(id) ON DELETE RESTRICT,
 reference_id UUID, reference_hash TEXT,
 evidence_hash TEXT NOT NULL CHECK(evidence_hash ~ '^[a-f0-9]{64}$'),
 document JSONB NOT NULL CHECK(jsonb_typeof(document)='object'),
 CHECK(document ?& ARRAY['organization_id','campaign_id','email_id','revision_id','artifact_id','policy_version','basis']),
 FOREIGN KEY(organization_id,campaign_id,email_id,revision_id)
  REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id) ON DELETE RESTRICT,
 FOREIGN KEY(reference_id,brand_id,reference_hash)
  REFERENCES brand_phishing_references(id,brand_id,content_hash) ON DELETE RESTRICT,
 CHECK((reference_id IS NULL)=(reference_hash IS NULL)),
 CHECK(document->>'organization_id'=organization_id::text AND document->>'campaign_id'=campaign_id
  AND document->>'email_id'=email_id::text AND document->>'revision_id'=revision_id::text
  AND document->>'artifact_id'=artifact_id::text),
 CHECK(document->>'policy_version'='hooklight.documented-phishing.v1'),
 CHECK((document->>'basis'='generic_educational' AND reference_id IS NULL)
  OR (document->>'basis'='documented_case' AND reference_id IS NOT NULL AND brand_id IS NOT NULL)),
 CHECK(document->>'reference_id' IS NOT DISTINCT FROM reference_id::text
  AND document->>'reference_hash' IS NOT DISTINCT FROM reference_hash
  AND document->>'brand_id' IS NOT DISTINCT FROM brand_id::text)
);
ALTER TABLE brand_phishing_references ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_phishing_references FORCE ROW LEVEL SECURITY;
REVOKE ALL ON brand_phishing_references FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT,INSERT ON brand_phishing_references TO hooklight_rls_runtime;
CREATE POLICY research_public_read ON brand_phishing_references FOR SELECT USING
 (current_setting('hooklight.token_kind',true)='user' AND
  (hooklight_read_authority(NULL,'platform_admin') OR
   hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager') OR
   hooklight_read_authority(hooklight_current_organization_id(),'approver')));
CREATE POLICY research_public_insert ON brand_phishing_references FOR INSERT WITH CHECK
 (created_by::text=current_setting('hooklight.actor_user_id',true) AND current_setting('hooklight.token_kind',true)='user' AND
  (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager')));
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['brand_research_runs','campaign_revision_reference_bindings'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('CREATE POLICY research_tenant_read ON %I FOR SELECT USING (organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('CREATE POLICY research_tenant_write ON %I FOR INSERT WITH CHECK (organization_id=hooklight_current_organization_id())',t);
 END LOOP;
END $$;
GRANT UPDATE(status,result,reference_id,queries,expires_at) ON brand_research_runs TO hooklight_rls_runtime;
CREATE POLICY research_run_update ON brand_research_runs FOR UPDATE USING(organization_id=hooklight_current_organization_id())
 WITH CHECK(organization_id=hooklight_current_organization_id());
CREATE TRIGGER phishing_reference_immutable BEFORE UPDATE OR DELETE ON brand_phishing_references
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
CREATE TRIGGER phishing_binding_immutable BEFORE UPDATE OR DELETE ON campaign_revision_reference_bindings
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

CREATE OR REPLACE FUNCTION hooklight_research_binding_scope() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE info JSONB; artifact JSONB; source JSONB;
BEGIN
 SELECT r.generation_info,a.document INTO info,artifact FROM public.campaign_email_revisions r
  JOIN public.campaign_email_artifacts a ON a.revision_id=r.id
  WHERE r.id=NEW.revision_id AND a.id=NEW.artifact_id AND r.organization_id=NEW.organization_id
   AND r.campaign_id=NEW.campaign_id AND r.email_id=NEW.email_id;
 IF artifact IS NULL OR info->'artifacts'->NEW.artifact_id::text->'research_evidence' IS DISTINCT FROM NEW.document
  OR info->'artifacts'->NEW.artifact_id::text->>'research_evidence_hash' IS DISTINCT FROM NEW.evidence_hash THEN
  RAISE EXCEPTION 'La evidencia no pertenece al artefacto original.' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM public.campaign_revision_requests WHERE revision_id=NEW.revision_id)
  OR EXISTS(SELECT 1 FROM public.campaign_revision_reviews WHERE revision_id=NEW.revision_id) THEN
  RAISE EXCEPTION 'No se puede atribuir evidencia después de crear la revisión.' USING ERRCODE='23514';
 END IF;
 IF NEW.reference_id IS NOT NULL THEN
  SELECT document INTO source FROM public.brand_phishing_references WHERE id=NEW.reference_id;
  IF source IS NULL OR source IS DISTINCT FROM NEW.document->'reference_snapshot'
   OR source->>'verification'='insufficient' THEN
   RAISE EXCEPTION 'El caso documentado exacto no coincide.' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER research_binding_scope BEFORE INSERT ON campaign_revision_reference_bindings
 FOR EACH ROW EXECUTE FUNCTION hooklight_research_binding_scope();
CREATE OR REPLACE FUNCTION hooklight_research_revision_complete() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.generation_info->>'research_policy'='hooklight.documented-phishing.v1' AND
  (SELECT count(*) FROM public.campaign_revision_reference_bindings WHERE revision_id=NEW.id)
   <>(SELECT count(*) FROM public.campaign_email_artifacts WHERE revision_id=NEW.id) THEN
  RAISE EXCEPTION 'Falta evidencia de investigación por artefacto.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE CONSTRAINT TRIGGER research_revision_complete AFTER INSERT ON campaign_email_revisions
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_research_revision_complete();
