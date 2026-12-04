BEGIN;

ALTER TABLE app_users ADD COLUMN IF NOT EXISTS unlimited_product_usage boolean NOT NULL DEFAULT false;
ALTER TABLE entitlement_subscribers ADD COLUMN IF NOT EXISTS evaluation boolean NOT NULL DEFAULT false
    CHECK (NOT evaluation OR kind = 'person');
ALTER TABLE entitlement_subscribers ADD COLUMN IF NOT EXISTS demo_product text
    CHECK (demo_product IS NULL OR (kind = 'person' AND demo_product IN ('guard', 'academy')));

COMMIT;
