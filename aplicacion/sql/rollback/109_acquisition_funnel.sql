BEGIN;
DROP FUNCTION hooklight_funnel_usage(timestamptz,timestamptz);
DROP FUNCTION hooklight_funnel_conversion(timestamptz,timestamptz);
DROP FUNCTION hooklight_funnel_totals(timestamptz,timestamptz);
DROP VIEW funnel_daily_totals;
DROP VIEW funnel_events;
DROP VIEW funnel_person_activity;
ALTER TABLE verify_accounts DROP COLUMN subscriber_id, DROP COLUMN audience;
DROP TABLE funnel_counters;
-- Reader role may belong to a Grafana login: leave the empty role in place.
COMMIT;
