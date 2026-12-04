-- B07: explicit decisions on immutable bytes/scope. No execution authority.
CREATE UNIQUE INDEX IF NOT EXISTS revision_recipient_review_identity
  ON campaign_revision_recipient_sets(organization_id,campaign_id,email_id,revision_id,set_id,set_version);
CREATE UNIQUE INDEX IF NOT EXISTS recipient_set_review_identity
  ON campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version,content_hash);
CREATE TABLE IF NOT EXISTS campaign_revision_reviews (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  revision_id UUID NOT NULL,
  revision_hash TEXT NOT NULL,
  set_id UUID NOT NULL,
  set_version INTEGER NOT NULL,
  set_hash TEXT NOT NULL,
  number INTEGER NOT NULL CHECK(number>0),
  email_version_before INTEGER NOT NULL CHECK(email_version_before>0),
  decision TEXT NOT NULL CHECK(decision IN ('approved','rejected','correction_requested')),
  reviewed_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  reviewed_at TIMESTAMPTZ NOT NULL,
  notes TEXT NOT NULL DEFAULT '' CHECK(length(notes)<=2000),
  document JSONB NOT NULL,
  UNIQUE(email_id,number),
  UNIQUE(organization_id,campaign_id,email_id,id),
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id,revision_hash)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id,content_hash) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id,set_id,set_version)
    REFERENCES campaign_revision_recipient_sets(organization_id,campaign_id,email_id,revision_id,set_id,set_version) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,set_id,set_version,set_hash)
    REFERENCES campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version,content_hash) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_review_requests (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  command TEXT NOT NULL CHECK(command IN ('approve_revision','reject_revision','request_correction')),
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
  email_id UUID NOT NULL,
  review_id UUID NOT NULL,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(organization_id,campaign_id,command,idempotency_key),
  FOREIGN KEY(organization_id,campaign_id,email_id,review_id)
    REFERENCES campaign_revision_reviews(organization_id,campaign_id,email_id,id) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_revision_reviews','campaign_review_requests'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('DROP POLICY IF EXISTS review_read ON %I',t);
    EXECUTE format('DROP POLICY IF EXISTS review_insert ON %I',t);
    EXECUTE format('CREATE POLICY review_read ON %I FOR SELECT USING (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('CREATE POLICY review_insert ON %I FOR INSERT WITH CHECK (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
    EXECUTE format('DROP TRIGGER IF EXISTS review_immutable ON %I',t);
    EXECUTE format('CREATE TRIGGER review_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
  END LOOP;
END $$;
CREATE OR REPLACE FUNCTION hooklight_review_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE v INTEGER;
BEGIN
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE) THEN
    RAISE EXCEPTION 'Actor de revisión no autorizado.' USING ERRCODE='42501';
  END IF;
  SELECT version INTO v FROM public.campaign_emails WHERE id=NEW.email_id
    AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id FOR UPDATE;
  IF v IS NULL THEN RAISE EXCEPTION 'Correo inexistente.' USING ERRCODE='23503'; END IF;
  IF NOT EXISTS(SELECT 1 FROM public.campaigns c WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id
      AND c.status='draft' AND NOT c.is_active AND c.execution_mode='local_safe' AND c.results_closed_at IS NULL)
      OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=NEW.campaign_id) THEN
    RAISE EXCEPTION 'La campaña conserva su lectura histórica.' USING ERRCODE='23514';
  END IF;
  IF v<>NEW.email_version_before OR NEW.number<>(SELECT COALESCE(max(number),0)+1 FROM public.campaign_revision_reviews WHERE email_id=NEW.email_id) THEN
    RAISE EXCEPTION 'Versión de revisión obsoleta.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
     OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
     OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
     OR NEW.document->>'approval_id' IS DISTINCT FROM NEW.id::text
     OR NEW.document->>'revision_id' IS DISTINCT FROM NEW.revision_id::text
     OR NEW.document->>'revision_hash' IS DISTINCT FROM NEW.revision_hash
     OR NEW.document->>'decision' IS DISTINCT FROM NEW.decision
     OR NEW.document->>'reviewed_by' IS DISTINCT FROM NEW.reviewed_by::text
     OR (NEW.document->>'reviewed_at')::timestamptz IS DISTINCT FROM NEW.reviewed_at THEN
    RAISE EXCEPTION 'Decisión incoherente.' USING ERRCODE='23514';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
      WHERE m.user_id=NEW.reviewed_by AND u.is_active AND m.is_active
        AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','approver')) OR m.role='platform_admin')) THEN
    RAISE EXCEPTION 'Aprobador no autorizado.' USING ERRCODE='42501';
  END IF;
  IF EXISTS(SELECT 1 FROM public.campaign_email_revisions WHERE id=NEW.revision_id AND origin='legacy_snapshot') THEN
    RAISE EXCEPTION 'Snapshot legacy no constituye aprobación nueva.' USING ERRCODE='23514';
  END IF;
  IF NEW.decision='approved' AND NEW.set_version IS DISTINCT FROM
      (SELECT max(version) FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id) THEN
    RAISE EXCEPTION 'El alcance de destinatarios cambió.' USING ERRCODE='23514';
  END IF;
  UPDATE public.campaign_emails SET version=version+1,updated_at=NOW() WHERE id=NEW.email_id;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS review_scope ON campaign_revision_reviews;
CREATE TRIGGER review_scope BEFORE INSERT ON campaign_revision_reviews FOR EACH ROW EXECUTE FUNCTION hooklight_review_scope();
