SELECT pg_advisory_xact_lock(681102);

UPDATE entitlement_plans
SET verify_limit = 30, verify_window_hours = 720, revision = revision + 1
WHERE code IN ('plus', 'pro', 'clients') AND verify_limit IS NULL;

ALTER TABLE entitlement_plans DROP CONSTRAINT entitlement_plans_free_verify_limit_required;
ALTER TABLE entitlement_plans ALTER COLUMN verify_limit SET NOT NULL;
