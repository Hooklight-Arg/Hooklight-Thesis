BEGIN;
SELECT pg_advisory_xact_lock(681102);
ALTER TABLE public_contact_leads DROP COLUMN addon_selection;
DROP TABLE entitlement_addon_usage;
DROP FUNCTION hooklight_addon_periods(uuid,timestamptz);
DROP TABLE entitlement_subscriber_addons;
DROP TABLE entitlement_addon_products;
COMMIT;
