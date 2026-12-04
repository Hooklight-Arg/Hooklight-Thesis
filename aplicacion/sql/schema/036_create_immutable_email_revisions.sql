-- B05: append-only content, compatible projections and durable commands.
CREATE UNIQUE INDEX IF NOT EXISTS participants_revision_identity ON participants(organization_id,id);
CREATE TABLE IF NOT EXISTS campaign_email_revisions (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  number INTEGER NOT NULL CHECK(number>0),
  content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  document JSONB NOT NULL CHECK(jsonb_typeof(document)='object'),
  origin TEXT NOT NULL CHECK(origin IN ('ai_provider','offline_fallback','manual','legacy_snapshot')),
  provider TEXT,
  model TEXT,
  generation_info JSONB NOT NULL DEFAULT '{}'::jsonb,
  parent_revision_id UUID,
  parent_revision_hash TEXT,
  legacy_draft_id UUID UNIQUE,
  created_by UUID REFERENCES app_users(id) ON DELETE RESTRICT,
  captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(email_id,number),
  UNIQUE(organization_id,campaign_id,email_id,id,content_hash),
  UNIQUE(organization_id,campaign_id,email_id,id),
  FOREIGN KEY(organization_id,campaign_id,email_id) REFERENCES campaign_emails(organization_id,campaign_id,id) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,parent_revision_id,parent_revision_hash)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id,content_hash) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,legacy_draft_id) REFERENCES ai_campaign_drafts(organization_id,campaign_id,id) ON DELETE RESTRICT,
  CHECK((parent_revision_id IS NULL)=(parent_revision_hash IS NULL)),
  CHECK(origin<>'ai_provider' OR (provider IS NOT NULL AND model IS NOT NULL)),
  CHECK((origin='legacy_snapshot')=(legacy_draft_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS campaign_email_artifacts (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  revision_id UUID NOT NULL,
  participant_id UUID NOT NULL,
  position INTEGER NOT NULL CHECK(position>0),
  content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  document JSONB NOT NULL,
  UNIQUE(revision_id,participant_id),
  UNIQUE(revision_id,position),
  UNIQUE(organization_id,campaign_id,id,participant_id),
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,participant_id) REFERENCES participants(organization_id,id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_revision_requests (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  command TEXT NOT NULL CHECK(command IN ('generate_revision','edit_revision')),
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
  email_id UUID NOT NULL,
  revision_id UUID NOT NULL,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(organization_id,campaign_id,command,idempotency_key),
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_email_revisions','campaign_email_artifacts','campaign_revision_requests'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('DROP POLICY IF EXISTS revision_read ON %I',t);
    EXECUTE format('DROP POLICY IF EXISTS revision_insert ON %I',t);
    EXECUTE format('CREATE POLICY revision_read ON %I FOR SELECT USING (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('CREATE POLICY revision_insert ON %I FOR INSERT WITH CHECK (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
  END LOOP;
END $$;
CREATE OR REPLACE FUNCTION hooklight_revision_immutable() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN RAISE EXCEPTION 'La evidencia de revisión es inmutable.' USING ERRCODE='23514'; END $$;
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_email_revisions','campaign_email_artifacts','campaign_revision_requests'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS revision_immutable ON %I',t);
    EXECUTE format('CREATE TRIGGER revision_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
  END LOOP;
END $$;
CREATE OR REPLACE FUNCTION hooklight_revision_document_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE parent_document JSONB;
BEGIN
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'La organización no está autorizada.' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='campaign_email_revisions' THEN
    PERFORM id FROM public.campaign_emails WHERE id=NEW.email_id FOR UPDATE;
    IF NEW.number<>(SELECT COALESCE(MAX(number),0)+1 FROM public.campaign_email_revisions WHERE email_id=NEW.email_id) THEN
      RAISE EXCEPTION 'La secuencia de revisiones cambió.' USING ERRCODE='23514';
    END IF;
    IF NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
       OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
       OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
       OR NEW.document->>'revision_id' IS DISTINCT FROM NEW.id::text
       OR (NEW.document->>'number')::integer IS DISTINCT FROM NEW.number
       OR NEW.document->>'origin' IS DISTINCT FROM NEW.origin
       OR NEW.document->>'provider' IS DISTINCT FROM NEW.provider
       OR NEW.document->>'model' IS DISTINCT FROM NEW.model
       OR jsonb_typeof(NEW.document->'artifacts') IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.document->'artifacts')<1 THEN
      RAISE EXCEPTION 'Documento de revisión incoherente.' USING ERRCODE='23514';
    END IF;
  ELSE
    SELECT document INTO parent_document FROM public.campaign_email_revisions
      WHERE id=NEW.revision_id AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id AND email_id=NEW.email_id;
    IF parent_document IS NULL OR NEW.document IS DISTINCT FROM parent_document->'artifacts'->(NEW.position-1)
       OR NEW.document->>'artifact_id' IS DISTINCT FROM NEW.id::text
       OR NEW.document->'recipient'->>'participant_id' IS DISTINCT FROM NEW.participant_id::text THEN
      RAISE EXCEPTION 'Artefacto fuera del manifiesto.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS revision_document_scope ON campaign_email_revisions;
CREATE TRIGGER revision_document_scope BEFORE INSERT ON campaign_email_revisions FOR EACH ROW EXECUTE FUNCTION hooklight_revision_document_scope();
DROP TRIGGER IF EXISTS artifact_document_scope ON campaign_email_artifacts;
CREATE TRIGGER artifact_document_scope BEFORE INSERT ON campaign_email_artifacts FOR EACH ROW EXECUTE FUNCTION hooklight_revision_document_scope();
CREATE OR REPLACE FUNCTION hooklight_revision_manifest_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
  IF (SELECT count(*) FROM public.campaign_email_artifacts WHERE revision_id=NEW.id)
      <>jsonb_array_length(NEW.document->'artifacts') THEN
    RAISE EXCEPTION 'El manifiesto de artefactos está incompleto.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS revision_manifest_complete ON campaign_email_revisions;
CREATE CONSTRAINT TRIGGER revision_manifest_complete AFTER INSERT ON campaign_email_revisions
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_revision_manifest_complete();

-- Preserve every old value/ID; variants are legacy slots, never revision numbers.
ALTER TABLE ai_campaign_drafts ADD COLUMN IF NOT EXISTS model_kind TEXT NOT NULL DEFAULT 'legacy';
ALTER TABLE ai_campaign_drafts ADD COLUMN IF NOT EXISTS artifact_id UUID UNIQUE;
ALTER TABLE ai_campaign_drafts ALTER COLUMN variant_number DROP NOT NULL;
ALTER TABLE ai_campaign_drafts DROP CONSTRAINT IF EXISTS ai_campaign_drafts_variant_number_valid;
ALTER TABLE ai_campaign_drafts DROP CONSTRAINT IF EXISTS ai_campaign_drafts_model_valid;
ALTER TABLE ai_campaign_drafts ADD CONSTRAINT ai_campaign_drafts_model_valid CHECK (
  (model_kind='legacy' AND artifact_id IS NULL AND variant_number IS NOT NULL AND variant_number BETWEEN 1 AND 32)
  OR (model_kind='domain_v1' AND artifact_id IS NOT NULL AND variant_number IS NULL
      AND organization_id IS NOT NULL AND campaign_id IS NOT NULL AND participant_id IS NOT NULL));
DO $$ BEGIN
  IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='draft_artifact_scope') THEN
    ALTER TABLE ai_campaign_drafts ADD CONSTRAINT draft_artifact_scope
      FOREIGN KEY(organization_id,campaign_id,artifact_id,participant_id)
      REFERENCES campaign_email_artifacts(organization_id,campaign_id,id,participant_id) ON DELETE RESTRICT;
  END IF;
END $$;
DROP INDEX IF EXISTS idx_ai_campaign_drafts_unique_variant;
CREATE UNIQUE INDEX idx_ai_campaign_drafts_unique_variant ON ai_campaign_drafts(campaign_id,participant_id,variant_number)
  WHERE model_kind='legacy' AND campaign_id IS NOT NULL AND participant_id IS NOT NULL;
CREATE OR REPLACE FUNCTION hooklight_domain_draft_immutable() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE a JSONB;
BEGIN
  IF TG_OP<>'INSERT' THEN
    IF OLD.model_kind='domain_v1' OR (TG_OP='UPDATE' AND NEW.model_kind IS DISTINCT FROM OLD.model_kind) THEN
      RAISE EXCEPTION 'Usá una nueva revisión; el borrador compatible es inmutable.' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  END IF;
  IF NEW.model_kind='domain_v1' THEN
    SELECT document->'content' INTO a FROM public.campaign_email_artifacts WHERE id=NEW.artifact_id;
    IF a IS NULL OR NEW.subject IS DISTINCT FROM a->>'subject' OR NEW.sender_name IS DISTINCT FROM a->>'sender_name'
       OR NEW.sender_email IS DISTINCT FROM a->>'sender_email' OR NEW.html_body IS DISTINCT FROM a->>'html_body'
       OR NEW.landing_html IS DISTINCT FROM a->>'landing_html' OR NEW.approval_status<>'draft'
       OR NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL THEN
      RAISE EXCEPTION 'Proyección incompatible o aprobación prematura.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS domain_draft_immutable ON ai_campaign_drafts;
CREATE TRIGGER domain_draft_immutable BEFORE INSERT OR UPDATE OR DELETE ON ai_campaign_drafts FOR EACH ROW EXECUTE FUNCTION hooklight_domain_draft_immutable();
