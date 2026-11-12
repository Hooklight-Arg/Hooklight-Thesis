-- Candidate only. Pending submissions never grant documented-case eligibility.
CREATE TABLE brand_reference_submissions (
 id UUID PRIMARY KEY, brand_id UUID NOT NULL REFERENCES brand_catalog(id),
 dataset_hash TEXT NOT NULL CHECK(dataset_hash ~ '^[a-f0-9]{64}$'),
 item_hash TEXT NOT NULL CHECK(item_hash ~ '^[a-f0-9]{64}$'),
 document JSONB NOT NULL CHECK(jsonb_typeof(document)='object'),
 initial_state TEXT NOT NULL DEFAULT 'pending_human_review' CHECK(initial_state='pending_human_review'),
 created_by UUID NOT NULL REFERENCES app_users(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(brand_id,item_hash)
);
CREATE TABLE brand_submission_reviews (
 id UUID PRIMARY KEY, submission_id UUID NOT NULL REFERENCES brand_reference_submissions(id),
 decision TEXT NOT NULL CHECK(decision IN ('approved','rejected')),
 reviewed_by UUID NOT NULL REFERENCES app_users(id), reviewed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 notes TEXT NOT NULL CHECK(length(trim(notes)) BETWEEN 1 AND 2000),
 reference_id UUID REFERENCES brand_phishing_references(id),
 idempotency_key UUID NOT NULL UNIQUE, request_hash TEXT NOT NULL,
 UNIQUE(submission_id), CHECK((decision='approved')=(reference_id IS NOT NULL))
);
CREATE TABLE brand_submission_sources (
 submission_id UUID NOT NULL REFERENCES brand_reference_submissions(id), source_index INTEGER NOT NULL,
 metadata JSONB NOT NULL, PRIMARY KEY(submission_id,source_index)
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['brand_reference_submissions','brand_submission_reviews','brand_submission_sources'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('CREATE POLICY admin_only ON %I FOR ALL USING (current_setting(''hooklight.token_kind'',true)=''user'' AND hooklight_read_authority(NULL,''platform_admin'')) WITH CHECK (current_setting(''hooklight.token_kind'',true)=''user'' AND hooklight_read_authority(NULL,''platform_admin''))',t);
  EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
 END LOOP;
END $$;
CREATE FUNCTION hooklight_submission_actor() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR NOT hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'La decisión requiere platform_admin y su usuario real.' USING ERRCODE='42501';
 END IF;
 IF NEW.decision='approved' AND NOT EXISTS (
  SELECT 1 FROM brand_reference_submissions s JOIN brand_phishing_references r ON r.id=NEW.reference_id
  JOIN brand_reference_reviews e ON e.approved_reference_id=r.id
  WHERE s.id=NEW.submission_id AND s.brand_id=r.brand_id
    AND s.document->>'case_type'='documented_case' AND s.document->>'channel'='email'
    AND r.document->>'case_type'='documented_case' AND r.document->>'channel'='email'
    AND r.document->>'verification'='human_reviewed' AND r.document->>'reviewed_by'=NEW.reviewed_by::text
    AND e.reviewed_by=NEW.reviewed_by AND e.decision='approved'
 ) THEN RAISE EXCEPTION 'Solo se aprueba evidencia documentada de email.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER submission_actor BEFORE INSERT ON brand_submission_reviews FOR EACH ROW EXECUTE FUNCTION hooklight_submission_actor();
-- Existing reference review entry points and direct SQL receive the same role gate.
CREATE FUNCTION hooklight_catalog_review_admin() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT hooklight_read_authority(NULL,'platform_admin') OR
 NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true) THEN
 RAISE EXCEPTION 'Solo platform_admin puede revisar referencias.' USING ERRCODE='42501'; END IF;
 IF NEW.decision='approved' AND NOT EXISTS (SELECT 1 FROM brand_phishing_references r
 WHERE r.id=NEW.approved_reference_id AND r.document->>'channel'='email'
 AND r.document->>'case_type'='documented_case' AND r.document->>'verification'='human_reviewed') THEN
 RAISE EXCEPTION 'Se requiere documented_case email revisado.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER catalog_review_admin BEFORE INSERT ON brand_reference_reviews FOR EACH ROW EXECUTE FUNCTION hooklight_catalog_review_admin();
CREATE TABLE brand_catalog_events (
 id UUID PRIMARY KEY, actor_user_id UUID NOT NULL REFERENCES app_users(id), actor_email TEXT NOT NULL,
 occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),action TEXT NOT NULL,
 resource_type TEXT NOT NULL,resource_id TEXT NOT NULL,details JSONB NOT NULL
);
ALTER TABLE brand_catalog_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_catalog_events FORCE ROW LEVEL SECURITY;
GRANT SELECT,INSERT ON brand_catalog_events TO hooklight_rls_runtime;
CREATE POLICY catalog_events_read ON brand_catalog_events FOR SELECT USING
 (current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin'));
CREATE POLICY catalog_events_write ON brand_catalog_events FOR INSERT WITH CHECK
 (current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin')
 AND actor_user_id::text=current_setting('hooklight.actor_user_id',true));
CREATE TRIGGER catalog_events_immutable BEFORE UPDATE OR DELETE ON brand_catalog_events FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
