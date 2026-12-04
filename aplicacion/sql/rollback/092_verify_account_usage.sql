BEGIN;
ALTER TABLE entitlement_subscribers DROP COLUMN IF EXISTS demo_product, DROP COLUMN IF EXISTS evaluation;
ALTER TABLE app_users DROP COLUMN IF EXISTS unlimited_product_usage;
COMMIT;
