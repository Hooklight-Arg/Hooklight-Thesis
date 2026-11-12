-- Additive v2: historical immutable references/bindings are never rewritten.
CREATE TABLE brand_research_candidates (
 id UUID PRIMARY KEY,brand_id UUID NOT NULL REFERENCES brand_catalog(id),
 url TEXT NOT NULL CHECK(url LIKE 'https://%'),publisher TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('pending_verification','retrieved','unavailable')),
 reason TEXT,created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(brand_id,url)
);
ALTER TABLE brand_research_candidates ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_research_candidates FORCE ROW LEVEL SECURITY;
REVOKE ALL ON brand_research_candidates FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON brand_research_candidates TO hooklight_rls_runtime;
CREATE POLICY candidates_public_read ON brand_research_candidates FOR SELECT USING
 (current_setting('hooklight.token_kind',true)='user' AND
 (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager') OR hooklight_read_authority(hooklight_current_organization_id(),'approver')));
DO $$ DECLARE c RECORD; BEGIN
 FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='brand_phishing_references'::regclass
   AND contype='c' AND pg_get_constraintdef(oid) LIKE '%policy_version%' LOOP
  EXECUTE format('ALTER TABLE brand_phishing_references DROP CONSTRAINT %I',c.conname);
 END LOOP;
 FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='campaign_revision_reference_bindings'::regclass
   AND contype='c' AND pg_get_constraintdef(oid) LIKE '%policy_version%' LOOP
  EXECUTE format('ALTER TABLE campaign_revision_reference_bindings DROP CONSTRAINT %I',c.conname);
 END LOOP;
END $$;
ALTER TABLE brand_phishing_references ADD CONSTRAINT research_policy_versions
 CHECK(document->>'policy_version' IN ('hooklight.documented-phishing.v1','hooklight.documented-phishing.v2'));
CREATE UNIQUE INDEX research_candidate_fingerprint ON brand_phishing_references(brand_id,(document->>'case_fingerprint'))
 WHERE document->>'policy_version'='hooklight.documented-phishing.v2' AND document->>'verification'<>'human_reviewed';
ALTER TABLE campaign_revision_reference_bindings ADD CONSTRAINT binding_policy_versions
 CHECK(document->>'policy_version' IN ('hooklight.documented-phishing.v1','hooklight.documented-phishing.v2'));

CREATE TABLE brand_reference_reviews (
 id UUID PRIMARY KEY, reference_id UUID NOT NULL REFERENCES brand_phishing_references(id),
 reference_hash TEXT NOT NULL CHECK(reference_hash ~ '^[a-f0-9]{64}$'),
 approved_reference_id UUID REFERENCES brand_phishing_references(id),
 number INTEGER NOT NULL CHECK(number>0),
 decision TEXT NOT NULL CHECK(decision IN ('approved','rejected','withdrawn')),
 reviewed_by UUID NOT NULL REFERENCES app_users(id),reviewed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 notes TEXT NOT NULL CHECK(length(notes) BETWEEN 1 AND 2000),
 idempotency_key UUID NOT NULL UNIQUE,request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
 UNIQUE(reference_id,number), UNIQUE(approved_reference_id),
 CHECK((decision='approved')=(approved_reference_id IS NOT NULL))
);
ALTER TABLE brand_reference_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_reference_reviews FORCE ROW LEVEL SECURITY;
REVOKE ALL ON brand_reference_reviews FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT,INSERT ON brand_reference_reviews TO hooklight_rls_runtime;
CREATE POLICY reference_review_read ON brand_reference_reviews FOR SELECT USING
 (current_setting('hooklight.token_kind',true)='user' AND
 (hooklight_read_authority(NULL,'platform_admin') OR
  hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager') OR
  hooklight_read_authority(hooklight_current_organization_id(),'approver')));
CREATE POLICY reference_review_write ON brand_reference_reviews FOR INSERT WITH CHECK
 (current_setting('hooklight.token_kind',true)='user' AND reviewed_by::text=current_setting('hooklight.actor_user_id',true) AND
  (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'approver')));
CREATE TRIGGER reference_review_immutable BEFORE UPDATE OR DELETE ON brand_reference_reviews
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
CREATE POLICY research_public_reviewed_insert ON brand_phishing_references FOR INSERT WITH CHECK
 (document->>'policy_version'='hooklight.documented-phishing.v2' AND created_by::text=current_setting('hooklight.actor_user_id',true)
  AND current_setting('hooklight.token_kind',true)='user' AND
  (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'approver')));

CREATE OR REPLACE FUNCTION hooklight_research_v2_insert() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.document->>'policy_version'='hooklight.documented-phishing.v2' THEN
  IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.document->'sources') s WHERE s ? 'excerpt' OR s ? 'html' OR s ? 'logo')
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.document->'features') f WHERE f ? 'evidence' OR f ? 'html' OR f ? 'logo') THEN
   RAISE EXCEPTION 'V2 conserva paráfrasis y huellas, nunca textos ni activos.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'verification'='human_reviewed' AND
   (NEW.document->>'reviewed_by' IS DISTINCT FROM current_setting('hooklight.actor_user_id',true) OR
    NOT (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'approver'))) THEN
   RAISE EXCEPTION 'Sólo una persona revisora puede aprobar referencias.' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER research_v2_insert BEFORE INSERT ON brand_phishing_references
 FOR EACH ROW EXECUTE FUNCTION hooklight_research_v2_insert();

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
  IF source IS NULL OR source IS DISTINCT FROM NEW.document->'reference_snapshot' OR source->>'verification'='insufficient' THEN
   RAISE EXCEPTION 'El caso documentado exacto no coincide.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'policy_version'='hooklight.documented-phishing.v2' AND
   (source->>'verification'<>'human_reviewed' OR source->>'channel'<>'email' OR source->>'case_type'<>'documented_case'
    OR NEW.document->>'target_country'<>'AR' OR NEW.document->>'language'<>'es-AR'
    OR NOT EXISTS(SELECT 1 FROM public.brand_reference_reviews e WHERE e.approved_reference_id=NEW.reference_id
      AND e.decision='approved' AND NOT EXISTS(SELECT 1 FROM public.brand_reference_reviews n WHERE n.reference_id=e.reference_id AND n.number>e.number))) THEN
   RAISE EXCEPTION 'El caso no tiene aprobación humana vigente o contexto AR.' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION hooklight_research_revision_complete() RETURNS trigger
 LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.generation_info->>'research_policy' IN ('hooklight.documented-phishing.v1','hooklight.documented-phishing.v2') AND
 (SELECT count(*) FROM public.campaign_revision_reference_bindings WHERE revision_id=NEW.id)
 <>(SELECT count(*) FROM public.campaign_email_artifacts WHERE revision_id=NEW.id) THEN
  RAISE EXCEPTION 'Falta evidencia por artefacto.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
