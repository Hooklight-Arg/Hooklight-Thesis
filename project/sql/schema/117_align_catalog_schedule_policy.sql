-- Preserve all authority/date/frequency guards. Align SQL with the policy
-- snapshot used by the planner; older applied migrations remain immutable.
SELECT pg_advisory_xact_lock(681117);

DO $migration$
DECLARE body text;
 old_hours text := $old$(local_at::time>=TIME '09:00' AND local_at::time<TIME '18:00')$old$;
 new_hours text := $new$(local_at::time>=COALESCE((s.document->'platform_policy'->>'work_start')::time,TIME '09:00') AND local_at::time<COALESCE((s.document->'platform_policy'->>'work_end')::time,TIME '18:00'))$new$;
 selector text := ' SELECT kind INTO h FROM public.campaign_holidays_ar WHERE day=local_at::date;';
 marker text := $marker$ b=lower(doc->>'brand');$marker$;
BEGIN
 body:=pg_get_functiondef('public.hooklight_manifest_schedule_scope()'::regprocedure);
 IF strpos(body,new_hours)=0 THEN
  IF strpos(body,old_hours)=0 THEN RAISE EXCEPTION 'REBASE_REQUIRED: schedule working-hours predicate changed'; END IF;
  body:=replace(body,old_hours,new_hours);
  EXECUTE body;
 END IF;

 body:=pg_get_functiondef('public.hooklight_validate_detail_intention(text,uuid,uuid,timestamp with time zone,jsonb)'::regprocedure);
 IF strpos(body,' IF b NOT IN (')>0 THEN
  IF strpos(body,selector)=0 OR strpos(body,marker)=0 THEN
   RAISE EXCEPTION 'REBASE_REQUIRED: holiday classification predicate changed';
  END IF;
  body:=replace(body,selector,'');
  body:=replace(body,marker,marker||E'\n'||selector);
  body:=replace(body,' IF b NOT IN (',' IF h IS NOT NULL AND b NOT IN (');
  EXECUTE body;
 ELSIF strpos(body,' IF h IS NOT NULL AND b NOT IN (')=0
       OR strpos(body,' IF h IS NOT NULL AND b NOT IN (')>strpos(body,'Marca sin política de feriados') THEN
  RAISE EXCEPTION 'REBASE_REQUIRED: unknown holiday classification body';
 END IF;
END $migration$;
