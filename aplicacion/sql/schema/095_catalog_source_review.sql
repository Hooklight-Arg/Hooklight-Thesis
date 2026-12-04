-- Append-only retries retain the original source check and every human action.
CREATE TABLE brand_submission_source_checks (
 id uuid PRIMARY KEY, submission_id uuid NOT NULL REFERENCES brand_reference_submissions(id),
 source_index integer NOT NULL CHECK(source_index BETWEEN 0 AND 4), metadata jsonb NOT NULL,
 checked_by uuid NOT NULL REFERENCES app_users(id), checked_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX brand_submission_source_checks_latest ON brand_submission_source_checks(submission_id,source_index,checked_at DESC);
ALTER TABLE brand_submission_source_checks ENABLE ROW LEVEL SECURITY;
ALTER TABLE brand_submission_source_checks FORCE ROW LEVEL SECURITY;
GRANT SELECT,INSERT ON brand_submission_source_checks TO hooklight_rls_runtime;
CREATE POLICY admin_only ON brand_submission_source_checks FOR ALL
 USING(current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin'))
 WITH CHECK(current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin')
  AND checked_by::text=current_setting('hooklight.actor_user_id',true));
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON brand_submission_source_checks
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
ALTER TABLE brand_submission_reviews ADD COLUMN manual_verification boolean NOT NULL DEFAULT false;
ALTER TABLE brand_submission_reviews ADD COLUMN manual_reason text;
ALTER TABLE brand_submission_reviews ADD CONSTRAINT manual_review_reason CHECK
 ((manual_verification AND decision='approved' AND manual_reason IS NOT NULL AND length(trim(manual_reason))>=20)
  OR (NOT manual_verification AND manual_reason IS NULL));
