BEGIN;
CREATE TABLE IF NOT EXISTS platform_configuration (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 document jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(document)='object'),
 version integer NOT NULL DEFAULT 1 CHECK(version>0),
 updated_by uuid REFERENCES app_users(id),updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE platform_configuration ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON platform_configuration FROM PUBLIC,hooklight_rls_runtime;
INSERT INTO platform_configuration(singleton) VALUES(true) ON CONFLICT DO NOTHING;
DROP TRIGGER IF EXISTS platform_capture_operation ON platform_configuration;
CREATE TRIGGER platform_capture_operation AFTER INSERT OR UPDATE OR DELETE ON platform_configuration
 FOR EACH ROW EXECUTE FUNCTION hooklight_capture_operation();
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS results_grace_hours integer NOT NULL DEFAULT 72 CHECK(results_grace_hours BETWEEN 24 AND 168);
-- Retain each campaign's existing 72h policy. New confirmed schedules snapshot their own value.
DO $migration$ DECLARE body text; BEGIN
 body:=pg_get_functiondef('public.hooklight_authority_observation_window()'::regprocedure);
 body:=replace(body,$old$NEW.sent_at+INTERVAL '72 hours'$old$,'NEW.sent_at+make_interval(hours => c.results_grace_hours)');
 EXECUTE body;
 body:=pg_get_functiondef('public.hooklight_refresh_campaign_delivery_bounds()'::regprocedure);
 body:=replace(body,$old$bounds.last_email_at + INTERVAL '72 hours'$old$,'bounds.last_email_at + make_interval(hours => c.results_grace_hours)');
 EXECUTE body;
END $migration$;
CREATE OR REPLACE FUNCTION hooklight_validate_platform_policy(cid text,sid uuid,sv integer) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,public,pg_temp AS $policy$
DECLARE p jsonb;tz text;lo time;hi time;
BEGIN
 SELECT document->'platform_policy' INTO p FROM public.campaign_manifest_schedules WHERE id=sid AND version=sv;
 IF p IS NULL THEN RETURN; END IF;
 IF jsonb_typeof(p) IS DISTINCT FROM 'object' OR NOT (p ?& ARRAY['timezone','allowed_start','allowed_end','daily_max','weekly_max','results_hours','holidays_mode','holiday_extras'])
 THEN RAISE EXCEPTION 'Política de plataforma incompleta' USING ERRCODE='23514'; END IF;
 tz:=p->>'timezone';lo:=(p->>'allowed_start')::time;hi:=(p->>'allowed_end')::time;
 IF tz IS NULL OR lo IS NULL OR hi IS NULL OR tz NOT IN ('America/Argentina/Buenos_Aires','America/Argentina/Cordoba','America/Argentina/Mendoza')
  OR lo<'07:00'::time OR hi>'23:00'::time OR lo>=hi
  OR (p->>'daily_max')::int NOT BETWEEN 1 AND 3 OR (p->>'weekly_max')::int NOT BETWEEN 1 AND 5
  OR (p->>'results_hours')::int NOT BETWEEN 24 AND 168 THEN
  RAISE EXCEPTION 'Política de plataforma inválida' USING ERRCODE='23514'; END IF;
 IF EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i WHERE i.schedule_id=sid AND i.schedule_version=sv
   AND ((i.scheduled_for AT TIME ZONE tz)::time<lo OR (i.scheduled_for AT TIME ZONE tz)::time>=hi
    OR coalesce(p->'holiday_extras','{}'::jsonb) ? ((i.scheduled_for AT TIME ZONE tz)::date)::text
    OR (p->>'holidays_mode'='all' AND EXISTS(SELECT 1 FROM public.campaign_holidays_ar h WHERE h.day=(i.scheduled_for AT TIME ZONE tz)::date))))
 THEN RAISE EXCEPTION 'La agenda incumple el horario o los feriados configurados' USING ERRCODE='23514'; END IF;
 IF EXISTS(WITH units AS (
   SELECT r.frequency_key,i.scheduled_for AS at FROM public.campaign_schedule_intentions i
    JOIN public.campaign_recipient_controls r ON r.campaign_id=i.campaign_id AND r.participant_id=i.participant_id
    JOIN public.participants person ON person.id=i.participant_id
    WHERE i.schedule_id=sid AND i.schedule_version=sv AND person.recipient_type='individual'
   UNION ALL
   SELECT r.frequency_key,coalesce(d.sent_at,d.scheduled_for) FROM public.campaign_deliveries d
    JOIN public.campaign_recipient_controls r ON r.campaign_id=d.campaign_id AND r.participant_id=d.participant_id
    JOIN public.participants person ON person.id=d.participant_id
    WHERE d.campaign_id=cid AND d.status='sent' AND person.recipient_type='individual'
  ) SELECT 1 FROM units GROUP BY frequency_key,(at AT TIME ZONE tz)::date HAVING count(*)>(p->>'daily_max')::int)
 OR EXISTS(WITH units AS (
   SELECT r.frequency_key,i.scheduled_for AS at FROM public.campaign_schedule_intentions i
    JOIN public.campaign_recipient_controls r ON r.campaign_id=i.campaign_id AND r.participant_id=i.participant_id
    JOIN public.participants person ON person.id=i.participant_id
    WHERE i.schedule_id=sid AND i.schedule_version=sv AND person.recipient_type='individual'
   UNION ALL
   SELECT r.frequency_key,coalesce(d.sent_at,d.scheduled_for) FROM public.campaign_deliveries d
    JOIN public.campaign_recipient_controls r ON r.campaign_id=d.campaign_id AND r.participant_id=d.participant_id
    JOIN public.participants person ON person.id=d.participant_id
    WHERE d.campaign_id=cid AND d.status='sent' AND person.recipient_type='individual'
  ) SELECT 1 FROM units GROUP BY frequency_key,date_trunc('week',at AT TIME ZONE tz) HAVING count(*)>(p->>'weekly_max')::int)
 THEN RAISE EXCEPTION 'La agenda incumple la frecuencia configurada por persona' USING ERRCODE='23514'; END IF;
END $policy$;
REVOKE ALL ON FUNCTION hooklight_validate_platform_policy(text,uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_validate_platform_policy(text,uuid,integer) TO hooklight_rls_runtime;
DO $migration$ DECLARE body text;start_at integer;end_at integer; BEGIN
 body:=pg_get_functiondef('public.hooklight_validate_detail_schedule(text,uuid,integer)'::regprocedure);
 IF position('PERFORM public.hooklight_validate_platform_policy' IN body)=0 THEN
  start_at:=position('  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_recipient_controls r' IN body);
  end_at:=position('  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions WHERE schedule_id=sid' IN body);
  IF start_at=0 OR end_at<=start_at THEN RAISE EXCEPTION 'REBASE_REQUIRED: SQL schedule validator changed'; END IF;
  body:=left(body,start_at-1)||'  OR (NOT (s.document ? ''platform_policy'') AND ('||substr(body,start_at+5,end_at-start_at-5)||'))'||E'\n'||substr(body,end_at);
  body:=replace(body,$old$THEN RAISE EXCEPTION 'La agenda incumple fechas, frecuencia o integridad' USING ERRCODE='23514'; END IF;$old$,
   $new$THEN RAISE EXCEPTION 'La agenda incumple fechas, frecuencia o integridad' USING ERRCODE='23514'; END IF;
 PERFORM public.hooklight_validate_platform_policy(cid,sid,sv);$new$);
  EXECUTE body;
 END IF;
END $migration$;
-- Replace the old fixed daily unique key with serialized policy admission.
-- Exact artifact, sequence and scheduled instant identities stay unique.
ALTER TABLE campaign_deliveries DROP CONSTRAINT IF EXISTS campaign_deliveries_campaign_id_participant_id_scheduled_lo_key;
CREATE OR REPLACE FUNCTION hooklight_delivery_frequency_limit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $frequency$
DECLARE p jsonb;person_kind text;freq uuid;daily_limit integer;weekly_limit integer;day_count integer;week_count integer;
BEGIN
 IF NEW.status NOT IN ('planned','claimed','sent') THEN RETURN NEW; END IF;
 SELECT document->'platform_policy' INTO p FROM public.campaign_manifest_schedules WHERE campaign_id=NEW.campaign_id ORDER BY version DESC LIMIT 1;
 SELECT person.recipient_type,coalesce(r.frequency_key,person.id) INTO person_kind,freq FROM public.participants person
 LEFT JOIN public.campaign_recipient_controls r ON r.campaign_id=NEW.campaign_id AND r.participant_id=person.id WHERE person.id=NEW.participant_id;
 IF p IS NOT NULL AND person_kind='shared_mailbox' THEN RETURN NEW; END IF;
 freq:=coalesce(freq,NEW.participant_id);daily_limit:=coalesce((p->>'daily_max')::int,1);weekly_limit:=coalesce((p->>'weekly_max')::int,32);
 PERFORM pg_advisory_xact_lock(hashtextextended('delivery-frequency:'||NEW.campaign_id||':'||freq::text,0));
 SELECT count(*) FILTER(WHERE (coalesce(d.sent_at,d.scheduled_for) AT TIME ZONE 'America/Argentina/Buenos_Aires')::date=NEW.scheduled_local_date),
 count(*) FILTER(WHERE date_trunc('week',coalesce(d.sent_at,d.scheduled_for) AT TIME ZONE 'America/Argentina/Buenos_Aires')=date_trunc('week',NEW.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires'))
 INTO day_count,week_count FROM public.campaign_deliveries d
 LEFT JOIN public.campaign_recipient_controls r ON r.campaign_id=d.campaign_id AND r.participant_id=d.participant_id
 WHERE d.campaign_id=NEW.campaign_id AND d.organization_id=NEW.organization_id AND d.id<>NEW.id
  AND coalesce(r.frequency_key,d.participant_id)=freq AND d.status IN ('planned','claimed','sent');
 IF day_count+1>daily_limit OR week_count+1>weekly_limit THEN RAISE EXCEPTION 'Frecuencia por persona excedida' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $frequency$;
REVOKE ALL ON FUNCTION hooklight_delivery_frequency_limit() FROM PUBLIC;
DROP TRIGGER IF EXISTS campaign_delivery_frequency_limit ON campaign_deliveries;
CREATE TRIGGER campaign_delivery_frequency_limit BEFORE INSERT OR UPDATE OF status,scheduled_for,participant_id ON campaign_deliveries
 FOR EACH ROW EXECUTE FUNCTION hooklight_delivery_frequency_limit();
COMMIT;
