-- Every catalog brand inherits research. No reference or email is approved here.
ALTER TABLE brand_research_candidates
 ADD COLUMN final_url TEXT, ADD COLUMN content_sha256 TEXT CHECK(content_sha256 ~ '^[a-f0-9]{64}$'),
 ADD COLUMN published_on DATE, ADD COLUMN retrieved_at TIMESTAMPTZ,
 ADD COLUMN date_status TEXT NOT NULL DEFAULT 'not_verified' CHECK(date_status IN ('not_verified','published','not_stated'));
CREATE TABLE brand_research_enrollment (
 brand_id UUID PRIMARY KEY REFERENCES brand_catalog(id) ON DELETE CASCADE,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0),
 last_discovered_at TIMESTAMPTZ,last_error TEXT
);
ALTER TABLE brand_research_enrollment ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_research_enrollment FORCE ROW LEVEL SECURITY;
REVOKE ALL ON brand_research_enrollment FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON brand_research_enrollment TO hooklight_rls_runtime;
CREATE POLICY research_enrollment_read ON brand_research_enrollment FOR SELECT USING
 (current_setting('hooklight.token_kind',true)='user' AND
 (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'campaign_manager') OR hooklight_read_authority(hooklight_current_organization_id(),'approver')));
INSERT INTO brand_research_enrollment(brand_id) SELECT id FROM brand_catalog ON CONFLICT DO NOTHING;
CREATE FUNCTION hooklight_enroll_catalog_research() RETURNS trigger
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 INSERT INTO public.brand_research_enrollment(brand_id) VALUES(NEW.id) ON CONFLICT DO NOTHING;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hooklight_enroll_catalog_research() FROM PUBLIC,hooklight_rls_runtime;
CREATE TRIGGER catalog_inherits_research AFTER INSERT ON brand_catalog
 FOR EACH ROW EXECUTE FUNCTION hooklight_enroll_catalog_research();
