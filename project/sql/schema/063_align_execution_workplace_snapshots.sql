-- Current recipient snapshots include a frozen workplace (060). Execution
-- selection/activation must compare that dimension as well as identity/consent.
-- No rows, historical documents, approvals or execution state are rewritten.
CREATE OR REPLACE FUNCTION hooklight_recipient_snapshot_matches(oid UUID,pid UUID,snapshot JSONB)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT COALESCE((SELECT snapshot IS NOT DISTINCT FROM
   (jsonb_build_object('participant_id',p.id::text,'address',p.email,'recipient_type',p.recipient_type,
      'shared_mailbox_label',p.shared_mailbox_label)
    || CASE WHEN snapshot ? 'site' THEN jsonb_build_object('site',
      CASE WHEN s.id IS NOT NULL THEN jsonb_build_object('id',s.id::text,'name',s.name,'country',s.country,
        'province',s.province,'department',s.department,'locality',s.locality) ELSE NULL END)
      ELSE '{}'::jsonb END)
   FROM public.participants p LEFT JOIN public.organization_sites s
     ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
   WHERE p.organization_id=oid AND p.id=pid),false)
$$;
REVOKE ALL ON FUNCTION hooklight_recipient_snapshot_matches(UUID,UUID,JSONB) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_recipient_snapshot_matches(UUID,UUID,JSONB) TO hooklight_rls_runtime;

DO $$ DECLARE fn REGPROCEDURE; definition TEXT; updated TEXT; BEGIN
 FOREACH fn IN ARRAY ARRAY['hooklight_execution_selection_scope()'::regprocedure,
   'hooklight_manifest_schedule_scope()'::regprocedure,
   'hooklight_validate_manifest_execution(text,uuid,integer,boolean)'::regprocedure] LOOP
  definition:=pg_get_functiondef(fn);
  updated:=regexp_replace(definition,
   $rx$m\.document\s+IS\s+DISTINCT\s+FROM\s+jsonb_build_object\(\s*'participant_id',\s*p\.id::text,\s*'address',\s*p\.email,\s*'recipient_type',\s*p\.recipient_type,\s*'shared_mailbox_label',\s*p\.shared_mailbox_label\s*\)$rx$,
   'NOT public.hooklight_recipient_snapshot_matches(c.organization_id,p.id,m.document)','g');
  IF updated=definition AND position('hooklight_recipient_snapshot_matches' IN definition)=0 THEN
   RAISE EXCEPTION 'Unsupported execution recipient predicate in %',fn; END IF;
  updated:=replace(updated,'p.intake_submission_id IS DISTINCT FROM c.authorization_id',
   'NOT public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)');
  IF updated<>definition THEN EXECUTE updated; END IF;
 END LOOP;
END $$;
