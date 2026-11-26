SELECT pg_advisory_xact_lock(681102);

ALTER TABLE entitlement_plans ALTER COLUMN verify_limit DROP NOT NULL;
ALTER TABLE entitlement_plans ADD CONSTRAINT entitlement_plans_free_verify_limit_required
    CHECK (code <> 'free' OR verify_limit IS NOT NULL);

UPDATE entitlement_plans
SET verify_limit = NULL, revision = revision + 1
WHERE code IN ('plus', 'pro', 'clients') AND verify_limit IS NOT NULL;
