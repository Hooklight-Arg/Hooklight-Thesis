ALTER TABLE entitlement_plans ALTER COLUMN verify_daily_limit DROP NOT NULL;
ALTER TABLE entitlement_plans ALTER COLUMN verify_daily_limit DROP DEFAULT;
UPDATE entitlement_plans SET verify_daily_limit=CASE code
 WHEN 'free' THEN NULL WHEN 'plus' THEN 20 WHEN 'pro' THEN 100 WHEN 'clients' THEN 100 END,
 revision=revision+1 WHERE code IN ('free','plus','pro','clients');

-- Shared across personal/company/internal contexts. No raw identity or message.
CREATE TABLE verify_security_consultations (
 consultation_id uuid PRIMARY KEY, actor_hash text NOT NULL CHECK(actor_hash ~ '^[a-f0-9]{64}$'),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX verify_security_actor_recent ON verify_security_consultations(actor_hash,created_at DESC);
REVOKE ALL ON verify_security_consultations FROM PUBLIC,hooklight_rls_runtime,hooklight_research_runtime;
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON verify_security_consultations
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

ALTER TABLE brand_submission_reviews DROP CONSTRAINT brand_submission_reviews_notes_check;
ALTER TABLE brand_submission_reviews ADD CONSTRAINT brand_submission_reviews_notes_check CHECK(length(trim(notes))<=2000);
ALTER TABLE brand_reference_reviews DROP CONSTRAINT brand_reference_reviews_notes_check;
ALTER TABLE brand_reference_reviews ADD CONSTRAINT brand_reference_reviews_notes_check CHECK(length(notes)<=2000);
ALTER TABLE brand_submission_reviews DROP CONSTRAINT manual_review_reason;
ALTER TABLE brand_submission_reviews ADD CONSTRAINT manual_review_reason CHECK
 ((manual_verification AND manual_reason IS NOT NULL AND length(trim(manual_reason)) BETWEEN 10 AND 2000)
 OR (NOT manual_verification AND manual_reason IS NULL));
