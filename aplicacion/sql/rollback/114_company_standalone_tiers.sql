BEGIN;
SELECT pg_advisory_xact_lock(681102);
DROP TABLE entitlement_company_product_prices;
COMMIT;
