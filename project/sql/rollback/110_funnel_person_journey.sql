BEGIN;
DROP FUNCTION hooklight_funnel_registrations(timestamptz,timestamptz);
DROP FUNCTION hooklight_funnel_usage_simple(timestamptz,timestamptz);
DROP FUNCTION hooklight_funnel_journey(timestamptz,timestamptz);
COMMIT;
