-- A Mailgun campaign uses the same approved detail policy as Mailpit.
-- Keep editorial editability separate: this does not unlock edits to live mail.
BEGIN;
SELECT pg_advisory_xact_lock(681116);

CREATE OR REPLACE FUNCTION public.hooklight_detail_policy_enabled(cid TEXT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS (
  SELECT 1 FROM public.campaigns c
  JOIN public.campaign_operator_controls k ON k.campaign_id=c.id
  WHERE c.id=cid AND c.status IN ('draft','approved','scheduled','running')
    AND c.results_closed_at IS NULL
    AND c.execution_mode IN ('local_safe','local_live_test')
 )
$$;
REVOKE ALL ON FUNCTION public.hooklight_detail_policy_enabled(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_detail_policy_enabled(TEXT) TO hooklight_rls_runtime;

-- Preserve the complete current validation bodies, including recipient, date,
-- consent, frequency, holiday and approval checks. Change only their policy
-- applicability predicate; older migrations remain immutable.
DO $$
DECLARE signature TEXT; definition TEXT;
BEGIN
 FOREACH signature IN ARRAY ARRAY[
  'public.hooklight_validate_detail_intention(text,uuid,uuid,timestamp with time zone,jsonb)',
  'public.hooklight_detail_activation_gate(text,uuid,integer,boolean)'
 ] LOOP
  definition=pg_get_functiondef(signature::regprocedure);
  IF strpos(definition,'hooklight_detail_editable(cid)')>0 THEN
   EXECUTE replace(definition,'hooklight_detail_editable(cid)','hooklight_detail_policy_enabled(cid)');
  ELSIF strpos(definition,'hooklight_detail_policy_enabled(cid)')=0 THEN
   RAISE EXCEPTION 'Unexpected policy validation body: %',signature;
  END IF;
 END LOOP;
END $$;
COMMIT;
