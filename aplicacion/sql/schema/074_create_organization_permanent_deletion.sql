-- Candidate 074. AFTER seed. Isolated restore tested; installation requires approval.;

BEGIN;

SELECT pg_advisory_xact_lock(hashtextextended('organization-permanent-deletion-migration',0));

CREATE FUNCTION hooklight_evidence_detach(old_row jsonb,new_row jsonb) RETURNS boolean LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$
DECLARE k text; changed boolean:=false;
BEGIN
 IF pg_trigger_depth()<2 THEN RETURN false; END IF;
 FOR k IN SELECT jsonb_object_keys(old_row||new_row) LOOP
  IF old_row->k IS DISTINCT FROM new_row->k THEN
   IF k !~ '^_live_' AND k<>'organization_live_id' AND k<>'organization_id' AND k<>'partner_organization_id' THEN RETURN false; END IF;
   IF new_row->k IS DISTINCT FROM 'null'::jsonb OR old_row->k='null'::jsonb THEN RETURN false; END IF;
   IF k IN ('organization_id','partner_organization_id') AND EXISTS(SELECT 1 FROM public.organizations WHERE id=(old_row->>k)::uuid) THEN RETURN false; END IF;
   changed:=true;
  END IF;
 END LOOP;
 RETURN changed;
END $$; REVOKE ALL ON FUNCTION hooklight_evidence_detach(jsonb,jsonb) FROM PUBLIC; GRANT EXECUTE ON FUNCTION hooklight_evidence_detach(jsonb,jsonb) TO hooklight_rls_runtime;

CREATE FUNCTION hooklight_live_mirror() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$ DECLARE i int; patch jsonb:='{}'; BEGIN FOR i IN 0..TG_NARGS/2-1 LOOP IF TG_OP='INSERT' OR to_jsonb(OLD)->TG_ARGV[i*2] IS DISTINCT FROM to_jsonb(NEW)->TG_ARGV[i*2] THEN patch:=patch||jsonb_build_object(TG_ARGV[i*2+1],to_jsonb(NEW)->TG_ARGV[i*2]); END IF; END LOOP; NEW:=jsonb_populate_record(NEW,patch); RETURN NEW; END $$; REVOKE ALL ON FUNCTION hooklight_live_mirror() FROM PUBLIC;

CREATE FUNCTION hooklight_organization_snapshot() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE oid uuid; data jsonb:=to_jsonb(NEW);
BEGIN
 IF TG_OP='UPDATE' AND NOT(TG_ARGV[0]<>'' AND to_jsonb(OLD)->>TG_ARGV[0] IS NULL AND data->>TG_ARGV[0] IS NOT NULL) THEN RETURN NEW; END IF;
 IF TG_ARGV[0]<>'' THEN oid:=(data->>TG_ARGV[0])::uuid;
 ELSIF data->>'campaign_id' IS NOT NULL THEN SELECT organization_id INTO oid FROM campaigns WHERE id=data->>'campaign_id';
 ELSIF data->>'request_id' IS NOT NULL THEN SELECT organization_id INTO oid FROM institutional_requests WHERE id=(data->>'request_id')::uuid; END IF;
 IF TG_TABLE_NAME='platform_operation_audit' AND oid IS NULL AND data->>'resource_type'='organizations' THEN oid:=(data->>'resource_id')::uuid; END IF;
 IF TG_TABLE_NAME='entitlement_audit' THEN SELECT organization_id INTO oid FROM entitlement_subscribers WHERE id::text=data->>'resource'; END IF;
 IF TG_TABLE_NAME='security_audit_logs' AND data->>'action'='organization_permanently_deleted' THEN SELECT organization_id INTO oid FROM organization_deletion_transactions WHERE tx=txid_current() AND organization_id::text=data->>'resource_id'; IF oid IS NULL THEN RAISE EXCEPTION 'Missing permanent deletion receipt' USING ERRCODE='42501'; END IF; END IF;
 NEW.organization_id_snapshot:=oid;
 SELECT id,name INTO NEW.organization_live_id,NEW.organization_name_snapshot FROM organizations WHERE id=oid;
 IF NEW.organization_name_snapshot IS NULL THEN SELECT organization_name INTO NEW.organization_name_snapshot FROM organization_deletion_transactions WHERE tx=txid_current() AND organization_id=oid; END IF;
 RETURN NEW;
END $$; REVOKE ALL ON FUNCTION hooklight_organization_snapshot() FROM PUBLIC,hooklight_rls_runtime;

CREATE TABLE organization_deletion_migration_witness(tx bigint PRIMARY KEY); REVOKE ALL ON organization_deletion_migration_witness FROM PUBLIC,hooklight_rls_runtime; INSERT INTO organization_deletion_migration_witness VALUES(txid_current());
CREATE FUNCTION hooklight_evidence_backfill(old_row jsonb,new_row jsonb) RETURNS boolean LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$ BEGIN
 IF current_user<>session_user OR current_user='hooklight_rls_runtime' THEN RETURN false; END IF;
 RETURN EXISTS(SELECT 1 FROM organization_deletion_migration_witness WHERE tx=txid_current()) AND
 (old_row - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(old_row) k WHERE k ~ '^_live_')) =
 (new_row - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(new_row) k WHERE k ~ '^_live_'));
END $$; REVOKE ALL ON FUNCTION hooklight_evidence_backfill(jsonb,jsonb) FROM PUBLIC; GRANT EXECUTE ON FUNCTION hooklight_evidence_backfill(jsonb,jsonb) TO hooklight_rls_runtime;

CREATE TABLE organization_deletion_transactions(tx bigint PRIMARY KEY,organization_id uuid NOT NULL,organization_name text NOT NULL); REVOKE ALL ON organization_deletion_transactions FROM PUBLIC,hooklight_rls_runtime;
CREATE FUNCTION hooklight_operational_delete(tab text,old_row jsonb) RETURNS boolean LANGUAGE plpgsql STABLE SET search_path=pg_catalog,public AS $$ BEGIN
 IF current_user='hooklight_rls_runtime' THEN RETURN false; END IF;
 RETURN tab=ANY(ARRAY['organizations','academy_organization_progress','adaptive_training_recommendations','authorization_renewal_links','brand_research_runs','campaign_creation_requests','campaign_deliveries','campaign_execution_units','campaign_operator_controls','campaign_recipient_controls','campaigns','company_systems','email_ai_analyses','entitlement_subscribers','events','intake_submissions','live_test_authorizations','live_test_runs','live_test_send_guard','local_test_execution_runs','local_test_send_intents','mailgun_webhook_receipts','manual_organization_requests','organization_authorizations','organization_classifications','organization_entitlements','organization_memberships','organization_operator_profiles','organization_pending_request_edits','organization_reviews','organization_simulation_requests','organization_site_keys','organization_sites','participants','partner_client_authorizations','partner_client_products','partner_clients','partner_team_members','personal_guard_analyses','simulation_workbook_sync','approval_actions','approval_tokens','campaign_authority_notification_enrollments','campaign_authority_notifications','campaign_automatic_preparations','campaign_batch_review_requests','campaign_emails','campaign_legacy_draft_links','campaign_email_requests']) AND EXISTS(SELECT 1 FROM organization_deletion_transactions WHERE tx=txid_current() AND organization_id::text=CASE WHEN tab='organizations' THEN old_row->>'id' ELSE coalesce(old_row->>'organization_id',old_row->>'partner_organization_id') END);
END $$; REVOKE ALL ON FUNCTION hooklight_operational_delete(text,jsonb) FROM PUBLIC; GRANT EXECUTE ON FUNCTION hooklight_operational_delete(text,jsonb) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION public.hooklight_revision_immutable()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF; RAISE EXCEPTION 'La evidencia de revisión es inmutable.' USING ERRCODE='23514'; END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_all_campaign_emails_approved()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF (NEW.is_active OR NEW.status='running' OR (NEW.activation_status='authorized' AND OLD.activation_status IS DISTINCT FROM 'authorized')) AND (NOT public.hooklight_detail_editable(NEW.id) OR (OLD.status,OLD.is_active,OLD.activation_status,OLD.activation_approved_at) IS DISTINCT FROM (NEW.status,NEW.is_active,NEW.activation_status,NEW.activation_approved_at)) AND EXISTS(
  SELECT 1 FROM public.campaign_emails e WHERE e.campaign_id=NEW.id
   AND (e.origin='explicit' OR EXISTS(SELECT 1 FROM public.campaign_email_revisions r WHERE r.email_id=e.id AND r.origin<>'legacy_snapshot')) AND NOT EXISTS(
   SELECT 1 FROM public.campaign_email_revisions r
   JOIN public.campaign_revision_reviews v ON v.revision_id=r.id AND v.email_id=e.id
   WHERE r.id=(SELECT id FROM public.campaign_email_revisions WHERE email_id=e.id ORDER BY number DESC LIMIT 1)
    AND v.id=(SELECT id FROM public.campaign_revision_reviews WHERE email_id=e.id ORDER BY number DESC LIMIT 1)
    AND v.decision='approved' AND v.revision_hash=r.content_hash
    AND (NEW.content_review_required_at IS NULL OR r.captured_at>=NEW.content_review_required_at)
    AND v.set_hash=(SELECT content_hash FROM public.campaign_email_recipient_sets WHERE email_id=e.id ORDER BY version DESC LIMIT 1)))
 THEN RAISE EXCEPTION 'Todos los correos requieren aprobación humana vigente antes del inicio.' USING ERRCODE='23514'; END IF;
 IF (NEW.is_active OR NEW.status='running' OR (NEW.activation_status='authorized' AND OLD.activation_status IS DISTINCT FROM 'authorized')) AND (NOT public.hooklight_detail_editable(NEW.id) OR (OLD.status,OLD.is_active,OLD.activation_status,OLD.activation_approved_at) IS DISTINCT FROM (NEW.status,NEW.is_active,NEW.activation_status,NEW.activation_approved_at)) AND EXISTS(
  SELECT 1 FROM public.ai_campaign_drafts d WHERE d.campaign_id=NEW.id AND d.model_kind='legacy'
   AND d.approval_status NOT IN ('approved','sent')
   AND NOT EXISTS(SELECT 1 FROM public.campaign_legacy_draft_links l JOIN public.campaign_email_revisions r ON r.email_id=l.email_id
    WHERE l.legacy_draft_id=d.id AND r.origin<>'legacy_snapshot'))
 THEN RAISE EXCEPTION 'Todos los borradores requieren aprobación humana antes del inicio.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_revision_document_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE parent_document JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'La organización no está autorizada.' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='campaign_email_revisions' THEN
    PERFORM id FROM public.campaign_emails WHERE id=NEW.email_id FOR UPDATE;
    IF NEW.number<>(SELECT COALESCE(MAX(number),0)+1 FROM public.campaign_email_revisions WHERE email_id=NEW.email_id) THEN
      RAISE EXCEPTION 'La secuencia de revisiones cambió.' USING ERRCODE='23514';
    END IF;
    IF NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
       OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
       OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
       OR NEW.document->>'revision_id' IS DISTINCT FROM NEW.id::text
       OR (NEW.document->>'number')::integer IS DISTINCT FROM NEW.number
       OR NEW.document->>'origin' IS DISTINCT FROM NEW.origin
       OR NEW.document->>'provider' IS DISTINCT FROM NEW.provider
       OR NEW.document->>'model' IS DISTINCT FROM NEW.model
       OR jsonb_typeof(NEW.document->'artifacts') IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.document->'artifacts')<1 THEN
      RAISE EXCEPTION 'Documento de revisión incoherente.' USING ERRCODE='23514';
    END IF;
  ELSE
    SELECT document INTO parent_document FROM public.campaign_email_revisions
      WHERE id=NEW.revision_id AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id AND email_id=NEW.email_id;
    IF parent_document IS NULL OR NEW.document IS DISTINCT FROM parent_document->'artifacts'->(NEW.position-1)
       OR NEW.document->>'artifact_id' IS DISTINCT FROM NEW.id::text
       OR NEW.document->'recipient'->>'participant_id' IS DISTINCT FROM NEW.participant_id::text THEN
      RAISE EXCEPTION 'Artefacto fuera del manifiesto.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_authorized_local_delivery_gate()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE address TEXT;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.transport='mailgun' AND (TG_OP='INSERT' OR (NEW.status='claimed' AND OLD.status IS DISTINCT FROM 'claimed')) THEN
  SELECT u.payload->'recipient'->>'address' INTO address FROM public.campaign_execution_units u
    WHERE u.id=NEW.execution_unit_id AND u.delivery_id=NEW.id AND u.organization_id=NEW.organization_id AND u.campaign_id=NEW.campaign_id;
  IF address IS NULL OR NOT public.hooklight_local_address_authorized(address) THEN
   RAISE EXCEPTION 'Real LOCAL delivery requires B10 and prior exact address permission' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_authorized_local_unit_gate()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.payload->'configuration'->>'transport'='mailgun' AND NEW.state='dispatching' THEN
  IF NOT EXISTS(SELECT 1 FROM public.local_test_send_intents WHERE execution_id=NEW.id)
   OR NOT public.hooklight_local_address_authorized(NEW.payload->'recipient'->>'address') THEN
   RAISE EXCEPTION 'Real dispatch requires human intent and active address permission' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_enroll_authority_notifications()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.activation_status='authorized' AND NEW.status IN ('scheduled','running')
  AND NEW.organization_id IS NOT NULL AND NEW.authorization_id IS NOT NULL THEN
  INSERT INTO public.campaign_authority_notification_enrollments(organization_id,campaign_id,authorization_id)
  SELECT NEW.organization_id,NEW.id,NEW.authorization_id WHERE EXISTS(
   SELECT 1 FROM public.organization_authorizations a WHERE a.id=NEW.authorization_id
    AND a.organization_id=NEW.organization_id AND a.authorization_confirmed)
  ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_authority_observation_window()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.status='sent' AND NEW.sent_at IS NOT NULL THEN
  UPDATE public.campaigns c SET results_close_at=GREATEST(c.results_close_at,NEW.sent_at+make_interval(hours => c.results_grace_hours))
  WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id AND c.results_closed_at IS NULL
   AND EXISTS(SELECT 1 FROM public.campaign_authority_notification_enrollments n
    WHERE n.campaign_id=c.id AND n.organization_id=c.organization_id AND n.authorization_id=c.authorization_id);
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_campaign_edit_guard()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE cid TEXT; oid UUID; c public.campaigns;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='campaigns' THEN
  IF TG_OP='DELETE' THEN cid=OLD.id; ELSE cid=NEW.id; END IF;
 ELSE
  IF TG_OP='DELETE' THEN cid=OLD.campaign_id; ELSE cid=NEW.campaign_id; END IF;
 END IF;
 SELECT * INTO c FROM public.campaigns WHERE id=cid FOR UPDATE;
 IF c.id IS NULL THEN RAISE EXCEPTION 'Campaña inexistente' USING ERRCODE='23503'; END IF;
 IF c.status IN ('completed','cancelled','archived') OR c.results_closed_at IS NOT NULL THEN
  -- Scheduled lifecycle closure itself is permitted once; subsequent editorial
  -- writes are blocked. Delivery completion/events retain their own state guards.
  RAISE EXCEPTION 'La campaña terminó.' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME IN ('campaign_operator_controls','campaign_recipient_controls') THEN
  IF NEW.organization_id IS DISTINCT FROM c.organization_id THEN RAISE EXCEPTION 'Contexto incompatible' USING ERRCODE='42501'; END IF;
  IF current_user='hooklight_rls_runtime' AND NOT EXISTS(SELECT 1 FROM public.organization_memberships m
   JOIN public.app_users u ON u.id=m.user_id WHERE m.user_id::text=current_setting('hooklight.actor_user_id',true)
   AND m.is_active AND u.is_active AND (m.organization_id=c.organization_id OR m.role='platform_admin')
   AND m.role IN ('platform_admin','campaign_manager')) THEN RAISE EXCEPTION 'Gestor humano requerido' USING ERRCODE='42501'; END IF;
 END IF;
 IF TG_TABLE_NAME='campaign_recipient_controls' THEN
  IF NOT public.hooklight_recipient_in_authorization(c.organization_id,NEW.participant_id,c.authorization_id)
   OR NOT EXISTS(SELECT 1 FROM public.participants p WHERE p.id=NEW.participant_id
      AND (p.campaign_scope_id IS NULL OR p.campaign_scope_id=cid)) THEN
   RAISE EXCEPTION 'Destinatario fuera de autorización' USING ERRCODE='23514'; END IF;
  UPDATE public.campaign_operator_controls SET approved_schedule_hash=NULL WHERE campaign_id=cid;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_refresh_campaign_delivery_bounds()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
  target_campaign_id TEXT;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  target_campaign_id := COALESCE(NEW.campaign_id, OLD.campaign_id);
  UPDATE campaigns c
  SET
    first_scheduled_email_at = bounds.first_email_at,
    last_scheduled_email_at = bounds.last_email_at,
    results_close_at = bounds.last_email_at + make_interval(hours => c.results_grace_hours)
  FROM (
    SELECT
      MIN(scheduled_for) AS first_email_at,
      MAX(COALESCE(sent_at, scheduled_for)) AS last_email_at
    FROM campaign_deliveries
    WHERE campaign_id = target_campaign_id
      AND status <> 'cancelled'
  ) bounds
  WHERE c.id = target_campaign_id;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END
$function$;

CREATE OR REPLACE FUNCTION public.hooklight_delivery_site()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE frozen JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_OP='UPDATE' THEN
  IF NEW.site_snapshot IS DISTINCT FROM OLD.site_snapshot THEN RAISE EXCEPTION 'Immutable delivery workplace' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 SELECT payload->'recipient'->'site' INTO frozen FROM public.campaign_execution_units
 WHERE id=NEW.execution_unit_id AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id;
 IF frozen IS NULL OR frozen='null'::jsonb THEN
  SELECT jsonb_build_object('id',s.id,'name',s.name,'country',s.country,'province',s.province,'department',s.department,'locality',s.locality)
  INTO frozen FROM public.participants p JOIN public.organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
  WHERE p.id=NEW.participant_id AND p.organization_id=NEW.organization_id;
 END IF;
 NEW.site_snapshot:=frozen; RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_validate_campaign_delivery()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
  campaign_record RECORD;
  local_timestamp TIMESTAMP;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  SELECT organization_id, start_date, end_date, emails_per_participant
  INTO campaign_record
  FROM campaigns
  WHERE id = NEW.campaign_id;

  IF campaign_record.organization_id IS DISTINCT FROM NEW.organization_id THEN
    RAISE EXCEPTION 'delivery organization does not match campaign organization';
  END IF;
  IF NEW.sequence_number > campaign_record.emails_per_participant THEN
    RAISE EXCEPTION 'delivery sequence exceeds campaign emails_per_participant';
  END IF;
  IF campaign_record.start_date IS NULL OR campaign_record.end_date IS NULL
     OR NEW.scheduled_for < campaign_record.start_date
     OR NEW.scheduled_for > campaign_record.end_date THEN
    RAISE EXCEPTION 'delivery is outside the authorized campaign window';
  END IF;

  local_timestamp := NEW.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires';
  IF local_timestamp::date IS DISTINCT FROM NEW.scheduled_local_date
     OR local_timestamp::time(0) IS DISTINCT FROM NEW.scheduled_local_time::time(0)
     OR (EXTRACT(HOUR FROM local_timestamp)::smallint * 60
       + EXTRACT(MINUTE FROM local_timestamp)::smallint) IS DISTINCT FROM NEW.scheduled_minute THEN
    RAISE EXCEPTION 'delivery local date/time does not match America/Argentina/Buenos_Aires';
  END IF;
  RETURN NEW;
END
$function$;

CREATE OR REPLACE FUNCTION public.hooklight_delivery_frequency_limit()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE p jsonb;person_kind text;freq uuid;daily_limit integer;weekly_limit integer;day_count integer;week_count integer;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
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
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_require_human_activation()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF NEW.is_active = TRUE AND (
    NEW.activation_status <> 'authorized'
    OR NEW.activation_approved_by IS NULL
    OR NEW.activation_approved_at IS NULL
  ) THEN
    RAISE EXCEPTION 'campaign requires explicit human activation';
  END IF;
  RETURN NEW;
END
$function$;

CREATE OR REPLACE FUNCTION public.hooklight_catalog_review_admin()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NOT hooklight_read_authority(NULL,'platform_admin') OR
 NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true) THEN
 RAISE EXCEPTION 'Solo platform_admin puede revisar referencias.' USING ERRCODE='42501'; END IF;
 IF NEW.decision='approved' AND NOT EXISTS (SELECT 1 FROM brand_phishing_references r
 WHERE r.id=NEW.approved_reference_id AND r.document->>'channel'='email'
 AND r.document->>'case_type'='documented_case' AND r.document->>'verification'='human_reviewed') THEN
 RAISE EXCEPTION 'Se requiere documented_case email revisado.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_classify_new_live_organization()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE previous public.organization_classifications%ROWTYPE;
DECLARE current_value public.organization_classifications%ROWTYPE;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  SELECT * INTO previous FROM public.organization_classifications
    WHERE organization_id=NEW.organization_id FOR UPDATE;
  IF previous.source='legacy_unclassified'
     AND EXISTS (SELECT 1 FROM public.campaigns WHERE id=NEW.campaign_id AND organization_id=NEW.organization_id)
     AND NOT EXISTS (SELECT 1 FROM public.campaigns c WHERE c.organization_id=NEW.organization_id
       AND NOT EXISTS (SELECT 1 FROM public.live_test_runs r WHERE r.campaign_id=c.id AND r.organization_id=c.organization_id)) THEN
    UPDATE public.organization_classifications SET classification='live_test',source='live_test_runs',
      reason='Vínculo exclusivo acreditado con live_test_runs.',version=version+1,updated_at=NOW()
      WHERE organization_id=NEW.organization_id RETURNING * INTO current_value;
    INSERT INTO public.organization_classification_history(organization_id,previous_value,new_value,reason)
      VALUES(NEW.organization_id,to_jsonb(previous),to_jsonb(current_value),current_value.reason);
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_contextual_campaign_execution_gate()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF (NEW.is_active OR NEW.status='running' OR NEW.activation_status='authorized')
 AND EXISTS(SELECT 1 FROM public.campaign_creation_requests WHERE campaign_id=NEW.id)
 AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_activations a
   JOIN public.campaign_manifest_schedules s ON (s.organization_id,s.campaign_id,s.id,s.version,s.content_hash)=
     (a.organization_id,a.campaign_id,a.schedule_id,a.schedule_version,a.schedule_hash)
   WHERE a.organization_id=NEW.organization_id AND a.campaign_id=NEW.id
    AND a.configuration->>'mode'=NEW.execution_mode AND ((NEW.execution_mode='local_safe' AND a.configuration->>'transport'='mailpit') OR (NEW.execution_mode='local_live_test' AND a.configuration->>'transport'='mailgun'))) THEN
  RAISE EXCEPTION 'La campaña requiere una autorización B10 exacta.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_domain_draft_immutable()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE a JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF TG_OP<>'INSERT' THEN
    IF OLD.model_kind='domain_v1' OR (TG_OP='UPDATE' AND NEW.model_kind IS DISTINCT FROM OLD.model_kind) THEN
      RAISE EXCEPTION 'Usá una nueva revisión; el borrador compatible es inmutable.' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  END IF;
  IF NEW.model_kind='domain_v1' THEN
    SELECT document->'content' INTO a FROM public.campaign_email_artifacts WHERE id=NEW.artifact_id;
    IF a IS NULL OR NEW.subject IS DISTINCT FROM a->>'subject' OR NEW.sender_name IS DISTINCT FROM a->>'sender_name'
       OR NEW.sender_email IS DISTINCT FROM a->>'sender_email' OR NEW.html_body IS DISTINCT FROM a->>'html_body'
       OR NEW.landing_html IS DISTINCT FROM a->>'landing_html' OR NEW.approval_status<>'draft'
       OR NEW.approved_by IS NOT NULL OR NEW.approved_at IS NOT NULL THEN
      RAISE EXCEPTION 'Proyección incompatible o aprobación prematura.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_execution_selection_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE actual JSONB; excluded JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  SELECT jsonb_agg(document ORDER BY position) INTO actual FROM public.campaign_execution_items WHERE selection_id=NEW.id AND selection_version=NEW.version;
  SELECT COALESCE(jsonb_agg(id::text ORDER BY id),'[]'::jsonb) INTO excluded FROM public.campaign_emails e WHERE campaign_id=NEW.campaign_id
    AND (NEW.state='not_selected' OR NOT EXISTS(SELECT 1 FROM public.campaign_execution_items i
      WHERE i.selection_id=NEW.id AND i.selection_version=NEW.version AND i.email_id=e.id));
  IF actual IS DISTINCT FROM NEW.document->'items' OR excluded IS DISTINCT FROM NEW.excluded_email_ids THEN
    RAISE EXCEPTION 'Manifiesto incompleto o exclusiones incoherentes.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_execution_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE i public.campaign_schedule_intentions;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_OP='INSERT' THEN
  PERFORM public.hooklight_validate_manifest_execution(NEW.campaign_id,NEW.schedule_id,NEW.schedule_version,TG_TABLE_NAME='campaign_execution_units');
  IF TG_TABLE_NAME='campaign_execution_activations' THEN
   IF NEW.actor_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
    OR NOT (public.hooklight_read_authority(NEW.organization_id,'platform_admin') OR public.hooklight_read_authority(NEW.organization_id,'approver'))
    OR NEW.schedule_hash IS DISTINCT FROM (SELECT content_hash FROM public.campaign_manifest_schedules WHERE id=NEW.schedule_id AND version=NEW.schedule_version)
   THEN RAISE EXCEPTION 'Activación no autorizada.' USING ERRCODE='42501'; END IF;
  ELSE
   SELECT * INTO i FROM public.campaign_schedule_intentions WHERE schedule_id=NEW.schedule_id AND schedule_version=NEW.schedule_version AND intention_id=NEW.intention_id;
   IF i.organization_id IS DISTINCT FROM NEW.organization_id OR i.campaign_id IS DISTINCT FROM NEW.campaign_id
    OR i.scheduled_for>public.hooklight_execution_now() OR NEW.state<>'claimed'
    OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions earlier WHERE earlier.schedule_id=i.schedule_id
     AND earlier.schedule_version=i.schedule_version AND earlier.participant_id=i.participant_id AND earlier.sequence_number<i.sequence_number
     AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_units u WHERE u.intention_id=earlier.intention_id AND u.schedule_id=earlier.schedule_id AND u.schedule_version=earlier.schedule_version AND u.state='sent'))
   THEN RAISE EXCEPTION 'Intención no ejecutable.' USING ERRCODE='23514'; END IF;
   IF (NEW.payload-'schema_version'-'organization_id'-'campaign_id'-'schedule_id'-'schedule_version'-'execution_id'-'delivery_id'-'recipient'-'content'-'rendered_html'-'configuration') IS DISTINCT FROM i.document
    OR NEW.payload->>'schema_version' IS DISTINCT FROM 'hooklight.execution.payload.v1'
    OR NEW.payload->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
    OR NEW.payload->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
    OR NEW.payload->>'schedule_id' IS DISTINCT FROM NEW.schedule_id::text
    OR (NEW.payload->>'schedule_version')::integer IS DISTINCT FROM NEW.schedule_version
    OR NEW.payload->>'execution_id' IS DISTINCT FROM NEW.id::text OR NEW.payload->>'delivery_id' IS DISTINCT FROM NEW.delivery_id::text
    OR NEW.payload->'content' IS DISTINCT FROM (SELECT document->'content' FROM public.campaign_email_artifacts WHERE id=i.artifact_id)
    OR NEW.payload->'recipient' IS DISTINCT FROM (SELECT document->'recipient' FROM public.campaign_email_artifacts WHERE id=i.artifact_id)
    OR NEW.payload->'configuration' IS DISTINCT FROM (SELECT configuration FROM public.campaign_execution_activations WHERE campaign_id=NEW.campaign_id AND schedule_version=NEW.schedule_version)
   THEN RAISE EXCEPTION 'Payload fuera del snapshot autorizado.' USING ERRCODE='23514'; END IF;
  END IF;
 ELSE
  IF (to_jsonb(NEW)-'state'-'completion'-'updated_at'-'transition_log') IS DISTINCT FROM (to_jsonb(OLD)-'state'-'completion'-'updated_at'-'transition_log')
   OR NOT ((OLD.state='claimed' AND NEW.state IN ('dispatching','cancelled'))
    OR (OLD.state='dispatching' AND NEW.state IN ('sent','failed','uncertain')))
  THEN RAISE EXCEPTION 'Transición de ejecución inválida.' USING ERRCODE='23514'; END IF;
  IF NEW.state='dispatching' THEN PERFORM public.hooklight_validate_manifest_execution(NEW.campaign_id,NEW.schedule_id,NEW.schedule_version,true); END IF;
 END IF;
 IF TG_TABLE_NAME='campaign_execution_units' THEN
  NEW.transition_log=CASE WHEN TG_OP='INSERT' THEN '[]'::jsonb ELSE OLD.transition_log END
   || jsonb_build_array(jsonb_build_object('from',CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.state END,
      'to',NEW.state,'at',clock_timestamp()));
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_execution_selection_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE v INTEGER; previous public.campaign_execution_selections; s public.campaign_execution_selections;
  r JSONB; a JSONB; recipients JSONB; effective UUID;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='campaign_execution_selections' THEN
    PERFORM pg_advisory_xact_lock(hashtextextended('b08:'||NEW.organization_id::text||':'||NEW.campaign_id,0));
    SELECT * INTO previous FROM public.campaign_execution_selections WHERE campaign_id=NEW.campaign_id ORDER BY version DESC LIMIT 1;
    IF NEW.version<>COALESCE(previous.version,1)+1 OR (previous.id IS NOT NULL AND previous.id<>NEW.id) THEN
      RAISE EXCEPTION 'Versión del manifiesto obsoleta.' USING ERRCODE='23514';
    END IF;
    PERFORM id FROM public.campaigns WHERE id=NEW.campaign_id AND organization_id=NEW.organization_id FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Campaña inexistente.' USING ERRCODE='23503'; END IF;
    IF NOT public.hooklight_detail_editable(NEW.campaign_id) AND (NOT EXISTS(SELECT 1 FROM public.campaigns WHERE id=NEW.campaign_id AND status='draft' AND NOT is_active
        AND execution_mode IN ('local_safe','local_live_test') AND results_closed_at IS NULL)
        OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=NEW.campaign_id)) THEN
      RAISE EXCEPTION 'Campaña histórica o con entregas incompatibles.' USING ERRCODE='23514';
    END IF;
    IF current_user='hooklight_rls_runtime' AND NEW.created_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE) THEN
      RAISE EXCEPTION 'Actor no autorizado.' USING ERRCODE='42501';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
        WHERE m.user_id=NEW.created_by AND u.is_active AND m.is_active
        AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','campaign_manager')) OR m.role='platform_admin')) THEN
      RAISE EXCEPTION 'Gestor no autorizado.' USING ERRCODE='42501';
    END IF;
    IF NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
       OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
       OR NEW.document->>'selection_id' IS DISTINCT FROM NEW.id::text
       OR (NEW.document->>'version')::integer IS DISTINCT FROM NEW.version
       OR jsonb_typeof(NEW.document->'items') IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.document->'items') NOT BETWEEN 1 AND 10000 THEN
      RAISE EXCEPTION 'Manifiesto incoherente.' USING ERRCODE='23514';
    END IF;
    IF NEW.state='not_selected' AND (previous.id IS NULL OR previous.state<>'selected'
        OR (NEW.document-'version') IS DISTINCT FROM (previous.document-'version') OR NEW.authority IS DISTINCT FROM previous.authority) THEN
      RAISE EXCEPTION 'Retiro sin selección vigente.' USING ERRCODE='23514';
    END IF;
    IF NEW.state='selected' AND EXISTS(SELECT 1 FROM public.live_test_runs WHERE campaign_id=NEW.campaign_id)
        AND (SELECT sum(jsonb_array_length(i->'recipients'->'recipients')) FROM jsonb_array_elements(NEW.document->'items') i)<>1 THEN
      RAISE EXCEPTION 'Live Test requiere intención unitaria.' USING ERRCODE='23514';
    END IF;
  ELSIF TG_TABLE_NAME='campaign_execution_items' THEN
    SELECT * INTO s FROM public.campaign_execution_selections WHERE id=NEW.selection_id AND version=NEW.selection_version;
    IF s.id IS NULL THEN RAISE EXCEPTION 'Manifiesto inexistente.' USING ERRCODE='23503'; END IF;
    PERFORM id FROM public.campaign_emails WHERE id=NEW.email_id AND campaign_id=NEW.campaign_id AND organization_id=NEW.organization_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Correo inexistente.' USING ERRCODE='23503'; END IF;
    SELECT document INTO r FROM public.campaign_email_revisions WHERE id=NEW.revision_id AND content_hash=NEW.revision_hash;
    SELECT document INTO a FROM public.campaign_revision_reviews WHERE id=NEW.approval_id AND revision_id=NEW.revision_id AND revision_hash=NEW.revision_hash
      AND set_id=NEW.set_id AND set_version=NEW.set_version AND set_hash=NEW.set_hash;
    SELECT document INTO recipients FROM public.campaign_email_recipient_sets WHERE id=NEW.set_id AND version=NEW.set_version AND content_hash=NEW.set_hash;
    IF r IS NULL OR a IS NULL OR recipients IS NULL THEN
      RAISE EXCEPTION 'Referencia de contenido, aprobación o destinatarios inexistente.' USING ERRCODE='23503';
    END IF;
    IF a->>'decision'<>'approved' OR NEW.document IS DISTINCT FROM jsonb_build_object('revision',r,'approval',a,'recipients',recipients)
        OR NEW.document IS DISTINCT FROM s.document->'items'->(NEW.position-1) THEN
      RAISE EXCEPTION 'Elemento fuera del manifiesto aprobado.' USING ERRCODE='23514';
    END IF;
    IF s.state='selected' THEN
      SELECT id INTO effective FROM public.campaign_revision_reviews WHERE email_id=NEW.email_id AND decision='approved' ORDER BY number DESC LIMIT 1;
      IF effective IS DISTINCT FROM NEW.approval_id OR NEW.approval_id IS DISTINCT FROM
          (SELECT id FROM public.campaign_revision_reviews WHERE email_id=NEW.email_id AND revision_id=NEW.revision_id ORDER BY number DESC LIMIT 1)
          OR NEW.set_version IS DISTINCT FROM (SELECT max(version) FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id) THEN
        RAISE EXCEPTION 'Aprobación o destinatarios obsoletos.' USING ERRCODE='23514';
      END IF;
      PERFORM a.id FROM public.organization_authorizations a JOIN public.campaigns c ON c.authorization_id=a.id
        JOIN public.intake_submissions i ON i.id=a.id WHERE c.id=NEW.campaign_id AND a.authorization_confirmed
        AND a.authorized_scope='simulacion_controlada_de_phishing' AND a.accepts_no_real_credentials AND a.accepts_educational_use
        AND a.accepts_aggregate_reporting AND a.accepts_data_minimization AND a.allowed_start_date IS NOT NULL
        AND a.allowed_end_date>=clock_timestamp() AND a.allowed_end_date>=a.allowed_start_date AND i.operator_review_status='approved'
        FOR SHARE OF a,i;
      IF NOT FOUND OR EXISTS(SELECT 1 FROM public.company_systems WHERE organization_id=NEW.organization_id AND approval_status<>'approved') THEN
        RAISE EXCEPTION 'Autorización institucional inválida.' USING ERRCODE='23514';
      END IF;
      PERFORM p.id FROM public.participants p JOIN public.campaign_email_recipient_members m ON m.participant_id=p.id
        WHERE m.set_id=NEW.set_id AND m.set_version=NEW.set_version FOR SHARE OF p;
      IF EXISTS(SELECT 1 FROM public.campaign_email_recipient_members m JOIN public.participants p ON p.id=m.participant_id
          JOIN public.campaigns c ON c.id=NEW.campaign_id WHERE m.set_id=NEW.set_id AND m.set_version=NEW.set_version
          AND (NOT p.consent OR NOT public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id) OR p.organization_id<>NEW.organization_id
            OR NOT public.hooklight_recipient_snapshot_matches(c.organization_id,p.id,m.document))) THEN
        RAISE EXCEPTION 'Destinatario sin consentimiento o modificado.' USING ERRCODE='23514';
      END IF;
    END IF;
  ELSE
    IF current_user='hooklight_rls_runtime' AND NEW.actor_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE) THEN
      RAISE EXCEPTION 'Actor de recibo no autorizado.' USING ERRCODE='42501';
    END IF;
    SELECT * INTO s FROM public.campaign_execution_selections WHERE id=NEW.selection_id AND version=NEW.selection_version;
    IF NEW.actor_user_id IS DISTINCT FROM s.created_by OR (NEW.command='select_execution') IS DISTINCT FROM (s.state='selected') THEN
      RAISE EXCEPTION 'Recibo incoherente.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_entitlement_audit_immutable()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$ BEGIN IF TG_OP='UPDATE' AND current_user=session_user AND current_user<>'hooklight_rls_runtime' AND EXISTS(SELECT 1 FROM public.organization_deletion_migration_witness WHERE tx=txid_current()) THEN RETURN NULL; END IF; RAISE EXCEPTION 'Entitlement audit is append-only' USING ERRCODE='42501'; END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_audit_immutable()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN IF TG_OP='UPDATE' AND current_user=session_user AND current_user<>'hooklight_rls_runtime' AND EXISTS(SELECT 1 FROM public.organization_deletion_migration_witness WHERE tx=txid_current()) THEN RETURN NULL; END IF; RAISE EXCEPTION 'Audit history is append-only' USING ERRCODE='42501'; END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_initialize_organization_classification()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  WITH inserted AS (
    INSERT INTO public.organization_classifications(organization_id) VALUES(NEW.id)
    ON CONFLICT DO NOTHING RETURNING *
  ) INSERT INTO public.organization_classification_history(organization_id,new_value,reason)
    SELECT organization_id,to_jsonb(inserted),reason FROM inserted;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_initialize_organization_review()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 INSERT INTO public.organization_reviews(organization_id,waiting_since)
 VALUES(NEW.id,COALESCE(NEW.created_at,now())) ON CONFLICT DO NOTHING;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_notify_institutional_request()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE nid UUID;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 INSERT INTO public.operator_notifications(request_id,kind,title,created_at)
 VALUES(NEW.id,'request_received','Nueva solicitud recibida',NEW.created_at)
 ON CONFLICT(request_id,kind) DO NOTHING RETURNING id INTO nid;
 IF nid IS NOT NULL THEN
  INSERT INTO public.administrative_email_notifications(notification_id,recipient_user_id,recipient_email)
  SELECT DISTINCT nid,u.id,lower(u.email) FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
  WHERE u.is_active AND m.is_active AND m.role='platform_admin';
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_prepare_intake_sites()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$ BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 PERFORM public.hooklight_materialize_sites(NEW.organization_id,NEW.payload); RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_sync_intake_recipients()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE item JSONB; kind TEXT;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF public.hooklight_is_admitted_request(NEW.id,NEW.organization_id) THEN RETURN NEW; END IF;
 FOR kind IN SELECT unnest(ARRAY['participants','shared_mailboxes']) LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(COALESCE(NEW.payload->kind,'[]')) LOOP
   INSERT INTO participants(id,organization_id,intake_submission_id,name,email,consent,first_name,last_name,
     area,role,age_range,recipient_type,shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users,site_id)
   VALUES(md5(NEW.id::text||':'||lower(item->>'email'))::uuid,NEW.organization_id,NEW.id,
    CASE WHEN kind='participants' THEN concat_ws(' ',item->>'first_name',item->>'last_name') ELSE item->>'label' END,
    lower(item->>'email'),true,COALESCE(item->>'first_name',item->>'label'),item->>'last_name',item->>'area',
    COALESCE(item->>'role','Casilla compartida'),item->>'age',CASE WHEN kind='participants' THEN 'individual' ELSE 'shared_mailbox' END,
    item->>'label',CASE WHEN kind='shared_mailboxes' THEN COALESCE(item->>'usage_scope','single_area') END,
    (item->>'estimated_users')::int,public.hooklight_payload_site(NEW.organization_id,item))
   ON CONFLICT(organization_id,email) WHERE organization_id IS NOT NULL AND campaign_scope_id IS NULL DO UPDATE SET
    name=EXCLUDED.name,consent=true,first_name=EXCLUDED.first_name,last_name=EXCLUDED.last_name,area=EXCLUDED.area,
    role=EXCLUDED.role,age_range=EXCLUDED.age_range,recipient_type=EXCLUDED.recipient_type,
    shared_mailbox_label=EXCLUDED.shared_mailbox_label,shared_mailbox_usage_scope=EXCLUDED.shared_mailbox_usage_scope,
    shared_mailbox_estimated_users=EXCLUDED.shared_mailbox_estimated_users,site_id=EXCLUDED.site_id,intake_submission_id=NEW.id;
  END LOOP;
 END LOOP;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_local_send_intent_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='local_test_execution_runs' THEN
  IF NEW.actor_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
   OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
   OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
   RAISE EXCEPTION 'Human real execution required' USING ERRCODE='42501'; END IF;
 ELSE
  IF NOT EXISTS(SELECT 1 FROM public.campaign_execution_units u JOIN public.local_test_execution_runs r ON r.id=NEW.run_id
   WHERE u.id=NEW.execution_id AND u.organization_id=NEW.organization_id AND r.organization_id=u.organization_id
   AND r.campaign_id=u.campaign_id AND r.state='running' AND u.payload->'configuration'->>'transport'='mailgun') THEN
   RAISE EXCEPTION 'Real intent outside exact execution scope' USING ERRCODE='23514'; END IF;
  IF TG_OP='UPDATE' AND (OLD.prepared_at IS NOT NULL OR NEW.prepared_at IS NULL) THEN
   RAISE EXCEPTION 'Real payload already released' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_manifest_schedule_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE actual JSONB; expected INTEGER;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF public.hooklight_detail_editable(NEW.campaign_id) THEN
  PERFORM public.hooklight_validate_detail_schedule(NEW.campaign_id,NEW.id,NEW.version);
  RETURN NEW;
 END IF;
 SELECT jsonb_agg(document ORDER BY position) INTO actual FROM public.campaign_schedule_intentions WHERE schedule_id=NEW.id AND schedule_version=NEW.version;
 SELECT sum(jsonb_array_length(document->'recipients'->'recipients')) INTO expected FROM public.campaign_execution_items
  WHERE selection_id=NEW.selection_id AND selection_version=NEW.selection_version;
 IF actual IS DISTINCT FROM NEW.document->'items' OR jsonb_array_length(actual) IS DISTINCT FROM expected
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions WHERE schedule_id=NEW.id AND schedule_version=NEW.version
    GROUP BY participant_id,(scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::date HAVING count(*)>1)
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions WHERE schedule_id=NEW.id AND schedule_version=NEW.version
    GROUP BY date_trunc('minute',scheduled_for) HAVING count(*)>1)
  OR EXISTS(SELECT 1 FROM (SELECT sequence_number,row_number() OVER(PARTITION BY participant_id ORDER BY scheduled_for) AS n
    FROM public.campaign_schedule_intentions WHERE schedule_id=NEW.id AND schedule_version=NEW.version) q WHERE sequence_number<>n)
  OR EXISTS(SELECT 1 FROM (SELECT i.sequence_number,row_number() OVER(PARTITION BY i.participant_id ORDER BY e.position) AS n
    FROM public.campaign_schedule_intentions i JOIN public.campaign_execution_items e
      ON (i.selection_id,i.selection_version,i.email_id)=(e.selection_id,e.selection_version,e.email_id)
    WHERE i.schedule_id=NEW.id AND i.schedule_version=NEW.version) q WHERE sequence_number<>n)
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_schedule_intentions other
    ON i.organization_id=other.organization_id AND i.campaign_id<>other.campaign_id
    AND date_trunc('minute',i.scheduled_for)=date_trunc('minute',other.scheduled_for)
    WHERE i.schedule_id=NEW.id AND i.schedule_version=NEW.version AND other.schedule_version=
      (SELECT max(version) FROM public.campaign_manifest_schedules s WHERE s.campaign_id=other.campaign_id))
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_deliveries d
    ON i.organization_id=d.organization_id AND i.campaign_id<>d.campaign_id AND d.status NOT IN ('cancelled','failed')
    AND date_trunc('minute',i.scheduled_for)=date_trunc('minute',d.scheduled_for)
    WHERE i.schedule_id=NEW.id AND i.schedule_version=NEW.version) THEN
  RAISE EXCEPTION 'Agenda incompleta, duplicada u orden incoherente.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_manifest_schedule_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE s public.campaign_manifest_schedules; previous public.campaign_manifest_schedules;
 chosen public.campaign_execution_selections; item public.campaign_execution_items;
 c public.campaigns; a public.organization_authorizations; auth_doc JSONB; r JSONB;
 local_at TIMESTAMP; actual JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
  RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
 END IF;
 IF TG_TABLE_NAME='campaign_manifest_schedules' THEN
  PERFORM pg_advisory_xact_lock(hashtextextended('b09:slots:'||NEW.organization_id::text,0));
  PERFORM pg_advisory_xact_lock(hashtextextended('b08:'||NEW.organization_id::text||':'||NEW.campaign_id,0));
  PERFORM id FROM public.campaign_emails WHERE campaign_id=NEW.campaign_id ORDER BY id FOR UPDATE;
  SELECT * INTO previous FROM public.campaign_manifest_schedules WHERE campaign_id=NEW.campaign_id ORDER BY version DESC LIMIT 1;
  IF NEW.version<>COALESCE(previous.version,1)+1 OR (previous.id IS NOT NULL AND previous.id<>NEW.id) THEN
   RAISE EXCEPTION 'Versión de agenda obsoleta.' USING ERRCODE='23514';
  END IF;
  SELECT * INTO c FROM public.campaigns WHERE id=NEW.campaign_id AND organization_id=NEW.organization_id FOR SHARE;
  IF c.id IS NULL THEN RAISE EXCEPTION 'Campaña inexistente.' USING ERRCODE='23503'; END IF;
  IF NOT public.hooklight_detail_editable(c.id) AND (c.status<>'draft' OR c.is_active OR c.execution_mode NOT IN ('local_safe','local_live_test') OR c.results_closed_at IS NOT NULL
   OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=c.id)) THEN
   RAISE EXCEPTION 'Campaña histórica o con entregas incompatibles.' USING ERRCODE='23514';
  END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.created_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true) THEN
   RAISE EXCEPTION 'Actor no autorizado.' USING ERRCODE='42501';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
   WHERE m.user_id=NEW.created_by AND m.is_active AND u.is_active
   AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','campaign_manager')) OR m.role='platform_admin')) THEN
   RAISE EXCEPTION 'Gestor no autorizado.' USING ERRCODE='42501';
  END IF;
  SELECT * INTO chosen FROM public.campaign_execution_selections WHERE campaign_id=c.id ORDER BY version DESC LIMIT 1;
  IF chosen.id IS NULL OR chosen.id<>NEW.selection_id OR chosen.version<>NEW.selection_version OR chosen.state<>'selected'
   OR chosen.content_hash<>NEW.selection_hash THEN
   RAISE EXCEPTION 'Selección inexistente, retirada u obsoleta.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'schema_version' IS DISTINCT FROM 'hooklight.schedule.v1'
   OR NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
   OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
   OR NEW.document->>'schedule_id' IS DISTINCT FROM NEW.id::text
   OR (NEW.document->>'version')::integer IS DISTINCT FROM NEW.version
   OR NEW.document->>'selection_id' IS DISTINCT FROM chosen.id::text
   OR (NEW.document->>'selection_version')::integer IS DISTINCT FROM chosen.version
   OR NEW.document->>'selection_hash' IS DISTINCT FROM chosen.content_hash
   OR NEW.document->>'timezone' IS DISTINCT FROM 'America/Argentina/Buenos_Aires'
   OR jsonb_typeof(NEW.document->'items') IS DISTINCT FROM 'array'
   OR jsonb_array_length(NEW.document->'items')<1
   OR COALESCE(length(NEW.document->>'randomization_seed'),0) NOT BETWEEN 1 AND 200
   OR (NEW.document->>'allowed_start_date')::date < (clock_timestamp() AT TIME ZONE 'America/Argentina/Buenos_Aires')::date
   OR (NEW.document->>'allowed_end_date')::date < (NEW.document->>'allowed_start_date')::date
   THEN
   RAISE EXCEPTION 'Documento de agenda incoherente.' USING ERRCODE='23514';
  END IF;
  SELECT * INTO a FROM public.organization_authorizations WHERE id=c.authorization_id FOR SHARE;
  PERFORM id FROM public.intake_submissions WHERE id=a.id FOR SHARE;
  PERFORM id FROM public.company_systems WHERE organization_id=c.organization_id FOR SHARE;
  SELECT jsonb_build_object('id',a.id::text,'authorization_confirmed',a.authorization_confirmed,'authorized_scope',a.authorized_scope,
   'allowed_start_date',to_jsonb(a.allowed_start_date),'allowed_end_date',to_jsonb(a.allowed_end_date),
   'accepts_no_real_credentials',a.accepts_no_real_credentials,'accepts_educational_use',a.accepts_educational_use,
   'accepts_aggregate_reporting',a.accepts_aggregate_reporting,'accepts_data_minimization',a.accepts_data_minimization,
   'operator_review_status',i.operator_review_status) INTO auth_doc FROM public.intake_submissions i WHERE i.id=a.id;
  -- Python freezes datetime ISO strings; compare timestamps independently of JSON formatting.
  IF (auth_doc-'allowed_start_date'-'allowed_end_date') IS DISTINCT FROM (chosen.authority-'allowed_start_date'-'allowed_end_date')
   OR a.allowed_start_date IS DISTINCT FROM (chosen.authority->>'allowed_start_date')::timestamptz
   OR a.allowed_end_date IS DISTINCT FROM (chosen.authority->>'allowed_end_date')::timestamptz
   OR NOT a.authorization_confirmed OR a.allowed_end_date<=clock_timestamp()
   OR EXISTS(SELECT 1 FROM public.company_systems WHERE organization_id=c.organization_id AND approval_status<>'approved') THEN
   RAISE EXCEPTION 'Autorización institucional modificada o inválida.' USING ERRCODE='23514';
  END IF;
  FOR item IN SELECT * FROM public.campaign_execution_items WHERE selection_id=chosen.id AND selection_version=chosen.version LOOP
   IF item.approval_id IS DISTINCT FROM (SELECT id FROM public.campaign_revision_reviews WHERE email_id=item.email_id
      AND decision='approved' ORDER BY number DESC LIMIT 1)
    OR item.approval_id IS DISTINCT FROM (SELECT id FROM public.campaign_revision_reviews WHERE email_id=item.email_id
      AND revision_id=item.revision_id ORDER BY number DESC LIMIT 1)
    OR item.set_version IS DISTINCT FROM (SELECT max(version) FROM public.campaign_email_recipient_sets WHERE email_id=item.email_id) THEN
    RAISE EXCEPTION 'Aprobación o destinatarios obsoletos.' USING ERRCODE='23514';
   END IF;
   PERFORM p.id FROM public.participants p JOIN public.campaign_email_recipient_members m ON m.participant_id=p.id
    WHERE m.set_id=item.set_id AND m.set_version=item.set_version FOR SHARE OF p;
   IF EXISTS(SELECT 1 FROM public.campaign_email_recipient_members m JOIN public.participants p ON p.id=m.participant_id
    WHERE m.set_id=item.set_id AND m.set_version=item.set_version AND (NOT p.consent OR p.organization_id<>c.organization_id
     OR NOT public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id) OR NOT public.hooklight_recipient_snapshot_matches(c.organization_id,p.id,m.document))) THEN
    RAISE EXCEPTION 'Destinatario modificado o sin consentimiento.' USING ERRCODE='23514';
   END IF;
  END LOOP;
 ELSIF TG_TABLE_NAME='campaign_schedule_intentions' THEN
  SELECT * INTO s FROM public.campaign_manifest_schedules WHERE id=NEW.schedule_id AND version=NEW.schedule_version;
  IF s.id IS NULL THEN RAISE EXCEPTION 'Agenda inexistente.' USING ERRCODE='23503'; END IF;
  SELECT * INTO item FROM public.campaign_execution_items WHERE selection_id=NEW.selection_id
   AND selection_version=NEW.selection_version AND email_id=NEW.email_id;
  SELECT document INTO r FROM public.campaign_email_artifacts WHERE id=NEW.artifact_id;
  IF item.email_id IS NULL OR r IS NULL THEN RAISE EXCEPTION 'Elemento inexistente.' USING ERRCODE='23503'; END IF;
  IF NOT EXISTS(SELECT 1 FROM public.campaign_email_recipient_members WHERE set_id=item.set_id
    AND set_version=item.set_version AND participant_id=NEW.participant_id)
   OR NEW.document IS DISTINCT FROM s.document->'items'->(NEW.position-1)
   OR NEW.document->>'intention_id' IS DISTINCT FROM NEW.intention_id::text
   OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
   OR NEW.document->>'revision_id' IS DISTINCT FROM NEW.revision_id::text
   OR NEW.document->>'revision_hash' IS DISTINCT FROM item.revision_hash
   OR NEW.document->>'approval_id' IS DISTINCT FROM item.approval_id::text
   OR NEW.document->>'recipient_set_id' IS DISTINCT FROM item.set_id::text
   OR (NEW.document->>'recipient_set_version')::integer IS DISTINCT FROM item.set_version
   OR NEW.document->>'recipient_set_hash' IS DISTINCT FROM item.set_hash
   OR NEW.document->>'artifact_id' IS DISTINCT FROM NEW.artifact_id::text
   OR NEW.document->>'artifact_hash' IS DISTINCT FROM (SELECT content_hash FROM public.campaign_email_artifacts WHERE id=NEW.artifact_id)
   OR NEW.document->>'participant_id' IS DISTINCT FROM NEW.participant_id::text
   OR NEW.document->>'draft_id' IS DISTINCT FROM NEW.draft_id::text
   OR (NEW.document->>'sequence_number')::integer IS DISTINCT FROM NEW.sequence_number
   OR (NEW.document->>'scheduled_at')::timestamptz IS DISTINCT FROM NEW.scheduled_for
   OR NEW.document->>'status' IS DISTINCT FROM 'planned' THEN
   RAISE EXCEPTION 'Intención fuera del snapshot seleccionado.' USING ERRCODE='23514';
  END IF;
  PERFORM public.hooklight_validate_detail_intention(NEW.campaign_id,NEW.participant_id,NEW.email_id,NEW.scheduled_for,NEW.document);
  local_at=NEW.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires';
  SELECT * INTO c FROM public.campaigns WHERE id=NEW.campaign_id;
  SELECT * INTO a FROM public.organization_authorizations WHERE id=c.authorization_id;
  IF NEW.scheduled_for<=clock_timestamp() OR NEW.scheduled_for<c.start_date OR NEW.scheduled_for>c.end_date
   OR NEW.scheduled_for<a.allowed_start_date OR NEW.scheduled_for>a.allowed_end_date
   OR local_at::time<TIME '07:00' OR local_at::time>=TIME '23:00'
   OR local_at::date<(s.document->>'allowed_start_date')::date OR local_at::date>(s.document->>'allowed_end_date')::date
   OR local_at::date IS DISTINCT FROM (NEW.document->>'local_date')::date
   OR (NEW.document->>'is_working_hours')::boolean IS DISTINCT FROM (local_at::time>=TIME '09:00' AND local_at::time<TIME '18:00') THEN
   RAISE EXCEPTION 'Horario inválido o fuera de ventana.' USING ERRCODE='23514';
  END IF;
 ELSE
  SELECT * INTO s FROM public.campaign_manifest_schedules WHERE id=NEW.schedule_id AND version=NEW.schedule_version;
  IF s.organization_id IS DISTINCT FROM NEW.organization_id OR s.campaign_id IS DISTINCT FROM NEW.campaign_id
   OR s.created_by IS DISTINCT FROM NEW.actor_user_id OR (current_user='hooklight_rls_runtime'
    AND NEW.actor_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)) THEN
   RAISE EXCEPTION 'Recibo de agenda incoherente.' USING ERRCODE='42501';
  END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_block_new_schedule_execution()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE u public.campaign_execution_units; i public.campaign_schedule_intentions;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='campaign_deliveries' THEN
  IF public.hooklight_requires_manifest_schedule(NEW.campaign_id) THEN
   SELECT * INTO u FROM public.campaign_execution_units WHERE id=NEW.execution_unit_id;
   SELECT * INTO i FROM public.campaign_schedule_intentions WHERE schedule_id=u.schedule_id AND schedule_version=u.schedule_version AND intention_id=u.intention_id;
   IF u.id IS NULL OR (NEW.organization_id,NEW.campaign_id,NEW.id,NEW.participant_id,NEW.draft_id,NEW.sequence_number,NEW.scheduled_for)
     IS DISTINCT FROM (u.organization_id,u.campaign_id,u.delivery_id,i.participant_id,i.draft_id,i.sequence_number,i.scheduled_for)
    OR NEW.status<>'claimed' THEN RAISE EXCEPTION 'Delivery fuera de la intención reclamada.' USING ERRCODE='23514'; END IF;
  ELSIF NEW.execution_unit_id IS NOT NULL THEN RAISE EXCEPTION 'Modelo incompatible.' USING ERRCODE='23514'; END IF;
 ELSIF public.hooklight_requires_manifest_schedule(NEW.id) AND (NEW.is_active OR NEW.status IN ('scheduled','running') OR NEW.activation_status='authorized') THEN
  IF NOT EXISTS(SELECT 1 FROM public.campaign_execution_activations a WHERE a.campaign_id=NEW.id AND a.organization_id=NEW.organization_id)
   THEN RAISE EXCEPTION 'Se requiere activación explícita B10.' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_organization_detail_write_guard()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE oid UUID; previous_oid UUID; blocked BOOLEAN;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='organizations' THEN
  oid:=CASE WHEN TG_OP='DELETE' THEN OLD.id ELSE NEW.id END;
  previous_oid:=CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.id END;
 ELSE
  oid:=CASE WHEN TG_OP='DELETE' THEN OLD.organization_id ELSE NEW.organization_id END;
  previous_oid:=CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.organization_id END;
 END IF;
 -- Shared lock serializes writes with the directory's archive/restore update.
 FOR blocked IN SELECT archived OR deleted_at IS NOT NULL OR purged_at IS NOT NULL
  FROM public.organization_classifications WHERE organization_id IN (oid,previous_oid) FOR SHARE LOOP
  IF blocked THEN RAISE EXCEPTION 'Archived organization is read only' USING ERRCODE='42501'; END IF;
 END LOOP;
 IF TG_TABLE_NAME='campaigns' AND TG_OP='INSERT'
 AND current_setting('hooklight.organization_detail_enabled',true)='true'
 AND NOT EXISTS(SELECT 1 FROM public.organization_reviews WHERE organization_id=oid AND state='approved') THEN
  RAISE EXCEPTION 'Confirm organization data before creating campaign' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_site_minimum()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE oid UUID;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 oid:=CASE WHEN TG_OP='DELETE' THEN OLD.organization_id ELSE NEW.organization_id END;
 -- Serialize competing removals; deferred check sees this transaction's final state.
 PERFORM pg_advisory_xact_lock(hashtextextended('sites:'||oid::text,0));
 IF EXISTS(SELECT 1 FROM public.organizations WHERE id=oid) AND
   (NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid)
    OR NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid AND is_default)) THEN
  RAISE EXCEPTION 'An organization requires a default site' USING ERRCODE='23514';
 END IF;
 IF TG_OP='UPDATE' AND NEW.organization_id<>OLD.organization_id THEN
  RAISE EXCEPTION 'A workplace site cannot move between organizations' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_initialize_site()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$ BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_OP='INSERT' THEN
  INSERT INTO public.organization_sites(id,organization_id,name,country,province,department,is_default,legacy_incomplete)
  VALUES(md5('hooklight-default-site:'||NEW.id)::uuid,NEW.id,'Sede principal',NEW.country,NEW.province,NEW.department,true,true);
 ELSE
  UPDATE public.organization_sites SET country=COALESCE(NEW.country,country),province=COALESCE(NEW.province,province),department=COALESCE(NEW.department,department)
   WHERE organization_id=NEW.id AND is_default AND legacy_incomplete;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_require_site()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$ BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.organization_id IS NULL THEN RAISE EXCEPTION 'Organization required' USING ERRCODE='23514'; END IF;
 IF NEW.site_id IS NULL THEN
  IF (SELECT count(*) FROM public.organization_sites WHERE organization_id=NEW.organization_id)<>1 THEN
   RAISE EXCEPTION 'Choose a workplace site' USING ERRCODE='23514';
  END IF;
  SELECT id INTO NEW.site_id FROM public.organization_sites WHERE organization_id=NEW.organization_id;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_recipient_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF (SELECT count(*) FROM public.campaign_email_recipient_members WHERE set_id=NEW.id AND set_version=NEW.version)
      <>jsonb_array_length(NEW.document->'recipients') THEN
    RAISE EXCEPTION 'Conjunto de destinatarios incompleto.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_recipient_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE s JSONB; provenance TEXT; draft UUID; actual JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF TG_TABLE_NAME='campaign_email_recipient_sets' THEN
    PERFORM id FROM public.campaign_emails WHERE id=NEW.email_id FOR UPDATE;
    IF NEW.version<>(SELECT COALESCE(max(version),0)+1 FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id)
       OR EXISTS(SELECT 1 FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id AND id<>NEW.id)
       OR NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
       OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
       OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
       OR NEW.document->>'recipient_set_id' IS DISTINCT FROM NEW.id::text
       OR (NEW.document->>'version')::integer IS DISTINCT FROM NEW.version
       OR NEW.document->>'basis' IS DISTINCT FROM NEW.basis
       OR jsonb_typeof(NEW.document->'recipients') IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.document->'recipients') NOT BETWEEN 1 AND 10000 THEN
      RAISE EXCEPTION 'Conjunto de destinatarios incoherente.' USING ERRCODE='23514';
    END IF;
    IF NEW.provenance='legacy_draft_snapshot' AND NOT EXISTS(
        SELECT 1 FROM public.campaign_legacy_draft_links l
        WHERE (l.organization_id,l.campaign_id,l.email_id,l.legacy_draft_id)=(NEW.organization_id,NEW.campaign_id,NEW.email_id,NEW.legacy_draft_id)) THEN
      RAISE EXCEPTION 'Puente legacy no acreditado.' USING ERRCODE='23514';
    END IF;
    IF EXISTS(SELECT 1 FROM public.live_test_runs r WHERE r.campaign_id=NEW.campaign_id)
        AND jsonb_array_length(NEW.document->'recipients')<>1 THEN
      RAISE EXCEPTION 'Live Test requiere un destinatario.' USING ERRCODE='23514';
    END IF;
  ELSIF TG_TABLE_NAME='campaign_email_recipient_members' THEN
    SELECT document, campaign_email_recipient_sets.provenance,legacy_draft_id INTO s,provenance,draft
      FROM public.campaign_email_recipient_sets WHERE id=NEW.set_id AND version=NEW.set_version;
    IF s IS NULL OR NEW.document IS DISTINCT FROM s->'recipients'->(NEW.position-1)
       OR NEW.document->>'participant_id' IS DISTINCT FROM NEW.participant_id::text
       OR NEW.document->>'address' IS DISTINCT FROM NEW.address
       OR NEW.document->>'recipient_type' IS DISTINCT FROM NEW.recipient_type THEN
      RAISE EXCEPTION 'Miembro fuera del conjunto.' USING ERRCODE='23514';
    END IF;
    SELECT jsonb_build_object('participant_id',p.id::text,'address',p.email,'recipient_type',p.recipient_type,
      'shared_mailbox_label',p.shared_mailbox_label) INTO actual FROM public.participants p
      WHERE p.organization_id=NEW.organization_id AND p.id=NEW.participant_id FOR SHARE;
    IF actual IS NULL OR actual IS DISTINCT FROM (NEW.document-'site') THEN
      RAISE EXCEPTION 'Participante o snapshot inválido.' USING ERRCODE='23514';
    END IF;
    IF provenance='legacy_draft_snapshot' THEN
      IF jsonb_array_length(s->'recipients')<>1 OR NOT EXISTS(SELECT 1 FROM public.ai_campaign_drafts d
          WHERE d.id=draft AND d.participant_id=NEW.participant_id AND d.organization_id=NEW.organization_id AND d.campaign_id=NEW.campaign_id) THEN
        RAISE EXCEPTION 'El draft conserva exclusivamente su participante.' USING ERRCODE='23514';
      END IF;
    ELSE
      IF NOT EXISTS(SELECT 1 FROM public.campaigns c JOIN public.participants p
          ON p.organization_id=c.organization_id AND public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)
          WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id AND p.id=NEW.participant_id AND p.consent) THEN
        RAISE EXCEPTION 'Participante fuera del roster o sin consentimiento.' USING ERRCODE='23514';
      END IF;
    END IF;
  ELSE
    SELECT document->'recipients' INTO s FROM public.campaign_email_recipient_sets WHERE id=NEW.set_id AND version=NEW.set_version;
    SELECT jsonb_agg(a.document->'recipient' ORDER BY a.position) INTO actual
      FROM public.campaign_email_artifacts a WHERE a.revision_id=NEW.revision_id;
    IF s IS NULL OR actual IS DISTINCT FROM s THEN
      RAISE EXCEPTION 'Artefactos fuera del conjunto congelado.' USING ERRCODE='23514';
    END IF;
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_recipient_workplace_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE actual JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.document ? 'site' THEN
  SELECT jsonb_build_object('id',s.id::text,'name',s.name,'country',s.country,'province',s.province,
   'department',s.department,'locality',s.locality) INTO actual
  FROM public.participants p JOIN public.organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
  WHERE p.organization_id=NEW.organization_id AND p.id=NEW.participant_id FOR SHARE OF p;
  IF actual IS NULL OR actual IS DISTINCT FROM NEW.document->'site' THEN
   RAISE EXCEPTION 'La sede no coincide con el destinatario autorizado.' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_protect_institutional_request()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF TG_OP='DELETE' OR NEW.id IS DISTINCT FROM OLD.id OR NEW.payload IS DISTINCT FROM OLD.payload
 OR NEW.payload_hash IS DISTINCT FROM OLD.payload_hash OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'Institutional request evidence is immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_research_binding_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE info JSONB; artifact JSONB; source JSONB;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 SELECT r.generation_info,a.document INTO info,artifact FROM public.campaign_email_revisions r
 JOIN public.campaign_email_artifacts a ON a.revision_id=r.id
 WHERE r.id=NEW.revision_id AND a.id=NEW.artifact_id AND r.organization_id=NEW.organization_id
 AND r.campaign_id=NEW.campaign_id AND r.email_id=NEW.email_id;
 IF artifact IS NULL OR info->'artifacts'->NEW.artifact_id::text->'research_evidence' IS DISTINCT FROM NEW.document
 OR info->'artifacts'->NEW.artifact_id::text->>'research_evidence_hash' IS DISTINCT FROM NEW.evidence_hash THEN
  RAISE EXCEPTION 'La evidencia no pertenece al artefacto original.' USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT 1 FROM public.campaign_revision_requests WHERE revision_id=NEW.revision_id)
 OR EXISTS(SELECT 1 FROM public.campaign_revision_reviews WHERE revision_id=NEW.revision_id) THEN
  RAISE EXCEPTION 'No se puede atribuir evidencia después de crear la revisión.' USING ERRCODE='23514';
 END IF;
 IF NEW.reference_id IS NOT NULL THEN
  SELECT document INTO source FROM public.brand_phishing_references WHERE id=NEW.reference_id;
  IF source IS NULL OR source IS DISTINCT FROM NEW.document->'reference_snapshot' OR source->>'verification'='insufficient' THEN
   RAISE EXCEPTION 'El caso documentado exacto no coincide.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'policy_version'='hooklight.documented-phishing.v2' AND
   (source->>'verification'<>'human_reviewed' OR source->>'channel'<>'email' OR source->>'case_type'<>'documented_case'
    OR NEW.document->>'target_country'<>'AR' OR NEW.document->>'language'<>'es-AR'
    OR NOT EXISTS(SELECT 1 FROM public.brand_reference_reviews e WHERE e.approved_reference_id=NEW.reference_id
      AND e.decision='approved' AND NOT EXISTS(SELECT 1 FROM public.brand_reference_reviews n WHERE n.reference_id=e.reference_id AND n.number>e.number))) THEN
   RAISE EXCEPTION 'El caso no tiene aprobación humana vigente o contexto AR.' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_research_revision_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.generation_info->>'research_policy' IN ('hooklight.documented-phishing.v1','hooklight.documented-phishing.v2') AND
 (SELECT count(*) FROM public.campaign_revision_reference_bindings WHERE revision_id=NEW.id)
 <>(SELECT count(*) FROM public.campaign_email_artifacts WHERE revision_id=NEW.id) THEN
  RAISE EXCEPTION 'Falta evidencia por artefacto.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_research_v2_insert()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.document->>'policy_version'='hooklight.documented-phishing.v2' THEN
  IF EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.document->'sources') s WHERE s ? 'excerpt' OR s ? 'html' OR s ? 'logo')
    OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.document->'features') f WHERE f ? 'evidence' OR f ? 'html' OR f ? 'logo') THEN
   RAISE EXCEPTION 'V2 conserva paráfrasis y huellas, nunca textos ni activos.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'verification'='human_reviewed' AND
   (NEW.document->>'reviewed_by' IS DISTINCT FROM current_setting('hooklight.actor_user_id',true) OR
    NOT (hooklight_read_authority(NULL,'platform_admin') OR hooklight_read_authority(hooklight_current_organization_id(),'approver'))) THEN
   RAISE EXCEPTION 'Sólo una persona revisora puede aprobar referencias.' USING ERRCODE='23514';
  END IF;
 END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_review_scope()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE v INTEGER;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE) THEN
    RAISE EXCEPTION 'Actor de revisión no autorizado.' USING ERRCODE='42501';
  END IF;
  SELECT version INTO v FROM public.campaign_emails WHERE id=NEW.email_id
    AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id FOR UPDATE;
  IF v IS NULL THEN RAISE EXCEPTION 'Correo inexistente.' USING ERRCODE='23503'; END IF;
  IF NOT public.hooklight_detail_editable(NEW.campaign_id) AND (NOT EXISTS(SELECT 1 FROM public.campaigns c WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id
      AND c.status='draft' AND NOT c.is_active AND c.execution_mode IN ('local_safe','local_live_test') AND c.results_closed_at IS NULL)
      OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=NEW.campaign_id)) THEN
    RAISE EXCEPTION 'La campaña conserva su lectura histórica.' USING ERRCODE='23514';
  END IF;
  IF v<>NEW.email_version_before OR NEW.number<>(SELECT COALESCE(max(number),0)+1 FROM public.campaign_revision_reviews WHERE email_id=NEW.email_id) THEN
    RAISE EXCEPTION 'Versión de revisión obsoleta.' USING ERRCODE='23514';
  END IF;
  IF NEW.document->>'organization_id' IS DISTINCT FROM NEW.organization_id::text
     OR NEW.document->>'campaign_id' IS DISTINCT FROM NEW.campaign_id
     OR NEW.document->>'email_id' IS DISTINCT FROM NEW.email_id::text
     OR NEW.document->>'approval_id' IS DISTINCT FROM NEW.id::text
     OR NEW.document->>'revision_id' IS DISTINCT FROM NEW.revision_id::text
     OR NEW.document->>'revision_hash' IS DISTINCT FROM NEW.revision_hash
     OR NEW.document->>'decision' IS DISTINCT FROM NEW.decision
     OR NEW.document->>'reviewed_by' IS DISTINCT FROM NEW.reviewed_by::text
     OR (NEW.document->>'reviewed_at')::timestamptz IS DISTINCT FROM NEW.reviewed_at THEN
    RAISE EXCEPTION 'Decisión incoherente.' USING ERRCODE='23514';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
      WHERE m.user_id=NEW.reviewed_by AND u.is_active AND m.is_active
        AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','approver')) OR m.role='platform_admin')) THEN
    RAISE EXCEPTION 'Aprobador no autorizado.' USING ERRCODE='42501';
  END IF;
  IF EXISTS(SELECT 1 FROM public.campaign_email_revisions WHERE id=NEW.revision_id AND origin='legacy_snapshot') THEN
    RAISE EXCEPTION 'Snapshot legacy no constituye aprobación nueva.' USING ERRCODE='23514';
  END IF;
  IF NEW.decision='approved' AND NEW.set_version IS DISTINCT FROM
      (SELECT max(version) FROM public.campaign_email_recipient_sets WHERE email_id=NEW.email_id) THEN
    RAISE EXCEPTION 'El alcance de destinatarios cambió.' USING ERRCODE='23514';
  END IF;
  UPDATE public.campaign_emails SET version=version+1,updated_at=NOW() WHERE id=NEW.email_id;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_revision_manifest_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF (SELECT count(*) FROM public.campaign_email_artifacts WHERE revision_id=NEW.id)
      <>jsonb_array_length(NEW.document->'artifacts') THEN
    RAISE EXCEPTION 'El manifiesto de artefactos está incompleto.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_revision_recipient_complete()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF NEW.origin<>'legacy_snapshot' AND NOT EXISTS(SELECT 1 FROM public.campaign_revision_recipient_sets WHERE revision_id=NEW.id) THEN
    RAISE EXCEPTION 'Revisión sin conjunto de destinatarios acreditado.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_submission_actor()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR NOT hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'La decisión requiere platform_admin y su usuario real.' USING ERRCODE='42501';
 END IF;
 IF NEW.decision='approved' AND NOT EXISTS (
  SELECT 1 FROM brand_reference_submissions s JOIN brand_phishing_references r ON r.id=NEW.reference_id
  JOIN brand_reference_reviews e ON e.approved_reference_id=r.id
  WHERE s.id=NEW.submission_id AND s.brand_id=r.brand_id
    AND s.document->>'case_type'='documented_case' AND s.document->>'channel'='email'
    AND r.document->>'case_type'='documented_case' AND r.document->>'channel'='email'
    AND r.document->>'verification'='human_reviewed' AND r.document->>'reviewed_by'=NEW.reviewed_by::text
    AND e.reviewed_by=NEW.reviewed_by AND e.decision='approved'
 ) THEN RAISE EXCEPTION 'Solo se aprueba evidencia documentada de email.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_entitlement_projection()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public'
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 SELECT id INTO NEW.subscription_id FROM entitlement_subscribers WHERE organization_id=NEW.organization_id;
 IF NEW.subscription_id IS NOT NULL THEN NEW.email_analysis_enabled=hooklight_subscription_guard(NEW.subscription_id); END IF;
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_validate_new_live_test()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
  IF NOT EXISTS (SELECT 1 FROM campaigns c WHERE c.id=NEW.campaign_id
      AND c.organization_id=NEW.organization_id AND c.execution_mode='local_live_test'
      AND c.status='draft' AND NOT c.is_active AND c.results_closed_at IS NULL
      AND c.created_at=transaction_timestamp())
    OR EXISTS (SELECT 1 FROM campaign_deliveries WHERE campaign_id=NEW.campaign_id)
    OR EXISTS (SELECT 1 FROM live_test_authorizations WHERE campaign_id=NEW.campaign_id)
  THEN RAISE EXCEPTION 'Only new empty live campaigns may be enrolled'; END IF;
  RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_campaign_lifecycle_news()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE k TEXT; label TEXT;
BEGIN IF TG_OP='DELETE' AND public.hooklight_operational_delete(TG_TABLE_NAME,to_jsonb(OLD)) THEN RETURN OLD; END IF; IF TG_OP='UPDATE' AND (public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) OR public.hooklight_evidence_backfill(to_jsonb(OLD),to_jsonb(NEW))) THEN RETURN NEW; END IF;
 IF NEW.status IS NOT DISTINCT FROM OLD.status OR NEW.status NOT IN ('running','completed')
  OR NEW.authorization_id IS NULL OR NEW.organization_id IS NULL THEN RETURN NEW; END IF;
 -- Existing enrollment proves explicit execution activation. No historical backfill.
 IF NOT EXISTS(SELECT 1 FROM public.campaign_authority_notification_enrollments n
   WHERE (n.organization_id,n.campaign_id,n.authorization_id)=(NEW.organization_id,NEW.id,NEW.authorization_id))
 THEN RETURN NEW; END IF;
 k:=CASE NEW.status WHEN 'running' THEN 'started' ELSE 'completed' END;
 SELECT name INTO label FROM public.organizations WHERE id=NEW.organization_id;
 INSERT INTO public.campaign_authority_notifications(organization_id,campaign_id,authorization_id,kind,due_at)
 VALUES(NEW.organization_id,NEW.id,NEW.authorization_id,k,clock_timestamp()) ON CONFLICT DO NOTHING;
 INSERT INTO public.operator_notifications(campaign_id,kind,title)
 VALUES(NEW.id,'campaign_'||k,CASE k WHEN 'started' THEN 'Comenzó la campaña de ' ELSE 'Finalizó la campaña de ' END||label)
 ON CONFLICT DO NOTHING;
 INSERT INTO public.security_audit_logs(id,organization_id,actor_email,actor_role,action,resource_type,resource_id,details)
 VALUES(gen_random_uuid(),NEW.organization_id,'system@hooklight.local','system','campaign_'||k,'campaign',NEW.id,
   jsonb_build_object('campaign_id',NEW.id,'previous_status',OLD.status,'status',NEW.status));
 RETURN NEW;
END $function$;

CREATE OR REPLACE FUNCTION public.hooklight_capture_operation()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
 old_row jsonb := CASE WHEN TG_OP='INSERT' THEN '{}'::jsonb ELSE to_jsonb(OLD) END;
 new_row jsonb := CASE WHEN TG_OP='DELETE' THEN '{}'::jsonb ELSE to_jsonb(NEW) END;
 row_data jsonb; aid uuid; actor_email text; actor_name text; fields jsonb;
 before_values jsonb; after_values jsonb; key text; category text; request_action text;
 allowed text[] := ARRAY['email','display_name','role','is_active','status','decision','plan','plan_code',
 'product','product_code','enabled','email_analysis_enabled','verification','commercial_reference',
 'valid_from','valid_until','approved_by','reviewed_by','review_number','number','name','canonical_name',
 'daily_limit','monthly_limit','quota','schedule_timezone','individual_detail_allowed','reason','removed_by','removed_at'];
BEGIN IF TG_OP='UPDATE' AND
 (to_jsonb(OLD) - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(to_jsonb(OLD)) k WHERE k ~ '^_live_')) =
 (to_jsonb(NEW) - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(to_jsonb(NEW)) k WHERE k ~ '^_live_')) THEN RETURN NEW; END IF;
 IF TG_OP='UPDATE' AND old_row=new_row THEN RETURN NEW; END IF;
 row_data:=CASE WHEN TG_OP='DELETE' THEN old_row ELSE new_row END;
 aid:=nullif(current_setting('hooklight.audit_actor_id',true),'')::uuid;
 IF aid IS NOT NULL THEN
  SELECT u.email,coalesce(nullif(u.display_name,''),u.email) INTO actor_email,actor_name FROM app_users u WHERE u.id=aid;
  IF actor_email IS NULL THEN RAISE EXCEPTION 'Audit actor does not exist' USING ERRCODE='42501'; END IF;
 ELSE actor_email:='Sistema';actor_name:='Proceso del sistema'; END IF;
 SELECT coalesce(jsonb_agg(k ORDER BY k),'[]'::jsonb) INTO fields FROM (
  SELECT k FROM jsonb_object_keys(old_row||new_row) k WHERE old_row->k IS DISTINCT FROM new_row->k
 ) changed;
 before_values:='{}';after_values:='{}';
 FOREACH key IN ARRAY allowed LOOP
  IF old_row->key IS DISTINCT FROM new_row->key THEN
   IF old_row ? key THEN before_values:=before_values||jsonb_build_object(key,old_row->key); END IF;
   IF new_row ? key THEN after_values:=after_values||jsonb_build_object(key,new_row->key); END IF;
  END IF;
 END LOOP;
 category:=CASE
  WHEN TG_TABLE_NAME IN ('app_users','organization_memberships','partner_team_members','platform_operator_removals') THEN 'users'
  WHEN TG_TABLE_NAME LIKE '%reference%' OR TG_TABLE_NAME='brand_catalog' THEN 'references'
  WHEN TG_TABLE_NAME LIKE '%plan%' OR TG_TABLE_NAME LIKE '%entitlement%' OR TG_TABLE_NAME LIKE '%product%' THEN 'plans'
  WHEN TG_TABLE_NAME LIKE '%config%' OR TG_TABLE_NAME LIKE '%setting%' THEN 'configuration'
  ELSE 'operations' END;
 request_action:=nullif(current_setting('hooklight.audit_action',true),'');
 IF request_action ~* 'config|setting|guard/authorization' THEN category:='configuration'; END IF;
 INSERT INTO platform_operation_audit(actor_user_id,actor_email,actor_name,actor_role,actor_kind,request_id,
  action,category,resource_type,resource_id,organization_id,details)
 VALUES(aid,actor_email,actor_name,coalesce(nullif(current_setting('hooklight.audit_role',true),''),'system'),
  coalesce(nullif(current_setting('hooklight.audit_kind',true),''),'system'),
  nullif(current_setting('hooklight.audit_request_id',true),''),coalesce(request_action,TG_OP),category,
  TG_TABLE_NAME,coalesce(row_data->>'id',row_data->>'user_id',row_data->>'organization_id'),
  coalesce(row_data->>'organization_id',row_data->>'partner_organization_id')::uuid,
  jsonb_build_object('operation',TG_OP,'changed_fields',fields,'before',before_values,'after',after_values));
 RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
END $function$;

ALTER TABLE "campaign_execution_activations" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_execution_activations" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_execution_activations"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_execution_activations" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_execution_activations" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_execution_activations" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_execution_activations" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_execution_activations" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_execution_activations" TO hooklight_rls_runtime;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "institutional_recipient_authorizations" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "institutional_recipient_authorizations"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "institutional_recipient_authorizations" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "institutional_recipient_authorizations" ENABLE ROW LEVEL SECURITY; ALTER TABLE "institutional_recipient_authorizations" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "institutional_recipient_authorizations" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "institutional_recipient_authorizations" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "institutional_recipient_authorizations" TO hooklight_rls_runtime;

ALTER TABLE "campaign_detail_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_detail_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_detail_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_detail_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_detail_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_detail_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_detail_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_detail_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_detail_requests" TO hooklight_rls_runtime;

ALTER TABLE "ai_campaign_drafts" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "ai_campaign_drafts" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "ai_campaign_drafts"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "ai_campaign_drafts" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "ai_campaign_drafts" ENABLE ROW LEVEL SECURITY; ALTER TABLE "ai_campaign_drafts" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "ai_campaign_drafts" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "ai_campaign_drafts" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "ai_campaign_drafts" TO hooklight_rls_runtime;

ALTER TABLE "platform_operation_audit" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "platform_operation_audit" s SET organization_id_snapshot=coalesce(organization_id,CASE WHEN resource_type='organizations' THEN nullif(resource_id,'')::uuid END), organization_live_id=coalesce(organization_id,CASE WHEN resource_type='organizations' THEN nullif(resource_id,'')::uuid END), organization_name_snapshot=(SELECT name FROM organizations WHERE id=coalesce(organization_id,CASE WHEN resource_type='organizations' THEN nullif(resource_id,'')::uuid END)) WHERE (coalesce(organization_id,CASE WHEN resource_type='organizations' THEN nullif(resource_id,'')::uuid END)) IS NOT NULL;

CREATE INDEX ON "platform_operation_audit"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "platform_operation_audit" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "platform_operation_audit" ENABLE ROW LEVEL SECURITY; ALTER TABLE "platform_operation_audit" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "platform_operation_audit" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "platform_operation_audit" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "platform_operation_audit" TO hooklight_rls_runtime;

ALTER TABLE "operator_notifications" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "operator_notifications" s SET organization_id_snapshot=(SELECT organization_id FROM campaigns WHERE id=s.campaign_id), organization_live_id=(SELECT organization_id FROM campaigns WHERE id=s.campaign_id), organization_name_snapshot=(SELECT name FROM organizations WHERE id=(SELECT organization_id FROM campaigns WHERE id=s.campaign_id)) WHERE ((SELECT organization_id FROM campaigns WHERE id=s.campaign_id)) IS NOT NULL;

CREATE INDEX ON "operator_notifications"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "operator_notifications" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('');

ALTER TABLE "operator_notifications" ENABLE ROW LEVEL SECURITY; ALTER TABLE "operator_notifications" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "operator_notifications" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "operator_notifications" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "operator_notifications" TO hooklight_rls_runtime;

ALTER TABLE "campaign_revision_reference_bindings" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_revision_reference_bindings" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_revision_reference_bindings"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_revision_reference_bindings" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_revision_reference_bindings" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_revision_reference_bindings" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_revision_reference_bindings" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_revision_reference_bindings" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_revision_reference_bindings" TO hooklight_rls_runtime;

ALTER TABLE "campaign_email_recipient_members" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_email_recipient_members" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_email_recipient_members"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_email_recipient_members" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_email_recipient_members" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_email_recipient_members" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_email_recipient_members" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_email_recipient_members" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_email_recipient_members" TO hooklight_rls_runtime;

ALTER TABLE "campaign_email_recipient_sets" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_email_recipient_sets" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_email_recipient_sets"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_email_recipient_sets" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_email_recipient_sets" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_email_recipient_sets" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_email_recipient_sets" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_email_recipient_sets" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_email_recipient_sets" TO hooklight_rls_runtime;

ALTER TABLE "campaign_recipient_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_recipient_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_recipient_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_recipient_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_recipient_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_recipient_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_recipient_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_recipient_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_recipient_requests" TO hooklight_rls_runtime;

ALTER TABLE "campaign_revision_recipient_sets" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_revision_recipient_sets" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_revision_recipient_sets"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_revision_recipient_sets" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_revision_recipient_sets" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_revision_recipient_sets" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_revision_recipient_sets" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_revision_recipient_sets" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_revision_recipient_sets" TO hooklight_rls_runtime;

ALTER TABLE "institutional_request_decisions" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "institutional_request_decisions" s SET organization_id_snapshot=(SELECT organization_id FROM institutional_requests WHERE id=s.request_id), organization_live_id=(SELECT organization_id FROM institutional_requests WHERE id=s.request_id), organization_name_snapshot=(SELECT name FROM organizations WHERE id=(SELECT organization_id FROM institutional_requests WHERE id=s.request_id)) WHERE ((SELECT organization_id FROM institutional_requests WHERE id=s.request_id)) IS NOT NULL;

CREATE INDEX ON "institutional_request_decisions"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "institutional_request_decisions" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('');

ALTER TABLE "institutional_request_decisions" ENABLE ROW LEVEL SECURITY; ALTER TABLE "institutional_request_decisions" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "institutional_request_decisions" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "institutional_request_decisions" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "institutional_request_decisions" TO hooklight_rls_runtime;

ALTER TABLE "institutional_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "institutional_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "institutional_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "institutional_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "institutional_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "institutional_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "institutional_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "institutional_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "institutional_requests" TO hooklight_rls_runtime;

ALTER TABLE "campaign_review_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_review_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_review_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_review_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_review_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_review_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_review_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_review_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_review_requests" TO hooklight_rls_runtime;

ALTER TABLE "campaign_revision_reviews" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_revision_reviews" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_revision_reviews"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_revision_reviews" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_revision_reviews" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_revision_reviews" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_revision_reviews" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_revision_reviews" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_revision_reviews" TO hooklight_rls_runtime;

ALTER TABLE "campaign_email_artifacts" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_email_artifacts" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_email_artifacts"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_email_artifacts" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_email_artifacts" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_email_artifacts" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_email_artifacts" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_email_artifacts" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_email_artifacts" TO hooklight_rls_runtime;

ALTER TABLE "campaign_email_revisions" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_email_revisions" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_email_revisions"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_email_revisions" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_email_revisions" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_email_revisions" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_email_revisions" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_email_revisions" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_email_revisions" TO hooklight_rls_runtime;

ALTER TABLE "campaign_revision_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_revision_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_revision_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_revision_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_revision_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_revision_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_revision_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_revision_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_revision_requests" TO hooklight_rls_runtime;

ALTER TABLE "campaign_manifest_schedules" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_manifest_schedules" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_manifest_schedules"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_manifest_schedules" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_manifest_schedules" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_manifest_schedules" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_manifest_schedules" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_manifest_schedules" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_manifest_schedules" TO hooklight_rls_runtime;

ALTER TABLE "campaign_schedule_intentions" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_schedule_intentions" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_schedule_intentions"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_schedule_intentions" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_schedule_intentions" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_schedule_intentions" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_schedule_intentions" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_schedule_intentions" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_schedule_intentions" TO hooklight_rls_runtime;

ALTER TABLE "campaign_schedule_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_schedule_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_schedule_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_schedule_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_schedule_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_schedule_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_schedule_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_schedule_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_schedule_requests" TO hooklight_rls_runtime;

ALTER TABLE "campaign_execution_items" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_execution_items" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_execution_items"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_execution_items" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_execution_items" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_execution_items" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_execution_items" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_execution_items" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_execution_items" TO hooklight_rls_runtime;

ALTER TABLE "campaign_execution_selections" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_execution_selections" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_execution_selections"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_execution_selections" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_execution_selections" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_execution_selections" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_execution_selections" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_execution_selections" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_execution_selections" TO hooklight_rls_runtime;

ALTER TABLE "campaign_selection_requests" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_selection_requests" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_selection_requests"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_selection_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_selection_requests" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_selection_requests" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_selection_requests" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_selection_requests" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_selection_requests" TO hooklight_rls_runtime;

ALTER TABLE "security_audit_logs" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "security_audit_logs" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "security_audit_logs"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "security_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "partner_audit_logs" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "partner_audit_logs" s SET organization_id_snapshot="partner_organization_id", organization_live_id="partner_organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="partner_organization_id") WHERE ("partner_organization_id") IS NOT NULL;

CREATE INDEX ON "partner_audit_logs"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "partner_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('partner_organization_id');

ALTER TABLE "organization_review_history" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "organization_review_history" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "organization_review_history"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "organization_review_history" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "organization_review_history" ENABLE ROW LEVEL SECURITY; ALTER TABLE "organization_review_history" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "organization_review_history" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "organization_review_history" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "organization_review_history" TO hooklight_rls_runtime;

ALTER TABLE "organization_classification_history" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "organization_classification_history" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "organization_classification_history"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "organization_classification_history" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "organization_classification_history" ENABLE ROW LEVEL SECURITY; ALTER TABLE "organization_classification_history" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "organization_classification_history" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "organization_classification_history" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "organization_classification_history" TO hooklight_rls_runtime;

ALTER TABLE "individual_detail_access_logs" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "individual_detail_access_logs" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "individual_detail_access_logs"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "individual_detail_access_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "individual_detail_access_logs" ENABLE ROW LEVEL SECURITY; ALTER TABLE "individual_detail_access_logs" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "individual_detail_access_logs" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "individual_detail_access_logs" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "individual_detail_access_logs" TO hooklight_rls_runtime;

ALTER TABLE "campaign_schedule_transitions" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "campaign_schedule_transitions" s SET organization_id_snapshot="organization_id", organization_live_id="organization_id", organization_name_snapshot=(SELECT name FROM organizations WHERE id="organization_id") WHERE ("organization_id") IS NOT NULL;

CREATE INDEX ON "campaign_schedule_transitions"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "campaign_schedule_transitions" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('organization_id');

ALTER TABLE "campaign_schedule_transitions" ENABLE ROW LEVEL SECURITY; ALTER TABLE "campaign_schedule_transitions" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "campaign_schedule_transitions" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "campaign_schedule_transitions" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "campaign_schedule_transitions" TO hooklight_rls_runtime;

ALTER TABLE "entitlement_audit" ADD COLUMN organization_id_snapshot uuid, ADD COLUMN organization_name_snapshot text, ADD COLUMN organization_live_id uuid REFERENCES organizations(id) ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

UPDATE "entitlement_audit" s SET organization_id_snapshot=(SELECT organization_id FROM entitlement_subscribers WHERE id::text=s.resource), organization_live_id=(SELECT organization_id FROM entitlement_subscribers WHERE id::text=s.resource), organization_name_snapshot=(SELECT name FROM organizations WHERE id=(SELECT organization_id FROM entitlement_subscribers WHERE id::text=s.resource)) WHERE ((SELECT organization_id FROM entitlement_subscribers WHERE id::text=s.resource)) IS NOT NULL;

CREATE INDEX ON "entitlement_audit"(organization_id_snapshot); CREATE TRIGGER deletion_snapshot BEFORE INSERT OR UPDATE ON "entitlement_audit" FOR EACH ROW EXECUTE FUNCTION hooklight_organization_snapshot('');

ALTER TABLE "entitlement_audit" ENABLE ROW LEVEL SECURITY; ALTER TABLE "entitlement_audit" FORCE ROW LEVEL SECURITY; CREATE POLICY deletion_evidence_boundary ON "entitlement_audit" AS RESTRICTIVE FOR SELECT TO hooklight_rls_runtime USING (organization_live_id=(SELECT hooklight_current_organization_id()) OR (SELECT hooklight_global_read_allowed())); CREATE POLICY deletion_admin_history ON "entitlement_audit" FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed())); GRANT SELECT ON "entitlement_audit" TO hooklight_rls_runtime;

ALTER TABLE "adaptive_training_recommendations" DROP CONSTRAINT "adaptive_training_recommendations_campaign_id_fkey", ADD CONSTRAINT "adaptive_training_recommendations_campaign_id_fkey" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "adaptive_training_recommendations" DROP CONSTRAINT "adaptive_training_recommendations_organization_id_fkey", ADD CONSTRAINT "adaptive_training_recommendations_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "adaptive_training_recommendations" DROP CONSTRAINT "adaptive_training_recommendations_participant_id_fkey", ADD CONSTRAINT "adaptive_training_recommendations_participant_id_fkey" FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE;

ALTER TABLE "ai_campaign_drafts" ADD COLUMN "_live_7_0" text;

UPDATE "ai_campaign_drafts" SET "_live_7_0"="campaign_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_7" BEFORE INSERT OR UPDATE ON "ai_campaign_drafts" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('campaign_id','_live_7_0');

ALTER TABLE "ai_campaign_drafts" DROP CONSTRAINT "ai_campaign_drafts_campaign_id_fkey", ADD CONSTRAINT "ai_campaign_drafts_campaign_id_fkey" FOREIGN KEY ("_live_7_0") REFERENCES "campaigns" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "ai_campaign_drafts" ADD COLUMN "_live_8_0" uuid;

UPDATE "ai_campaign_drafts" SET "_live_8_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_8" BEFORE INSERT OR UPDATE ON "ai_campaign_drafts" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_8_0');

ALTER TABLE "ai_campaign_drafts" DROP CONSTRAINT "ai_campaign_drafts_organization_id_fkey", ADD CONSTRAINT "ai_campaign_drafts_organization_id_fkey" FOREIGN KEY ("_live_8_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "ai_campaign_drafts" ADD COLUMN "_live_9_0" uuid;

UPDATE "ai_campaign_drafts" SET "_live_9_0"="participant_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_9" BEFORE INSERT OR UPDATE ON "ai_campaign_drafts" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('participant_id','_live_9_0');

ALTER TABLE "ai_campaign_drafts" DROP CONSTRAINT "ai_campaign_drafts_participant_id_fkey", ADD CONSTRAINT "ai_campaign_drafts_participant_id_fkey" FOREIGN KEY ("_live_9_0") REFERENCES "participants" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "authorization_renewal_links" DROP CONSTRAINT "authorization_renewal_links_organization_id_fkey", ADD CONSTRAINT "authorization_renewal_links_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "brand_research_runs" DROP CONSTRAINT "brand_research_runs_organization_id_campaign_id_email_id_fkey", ADD CONSTRAINT "brand_research_runs_organization_id_campaign_id_email_id_fkey" FOREIGN KEY (organization_id, campaign_id, email_id) REFERENCES campaign_emails(organization_id, campaign_id, id) ON DELETE CASCADE;

ALTER TABLE "brand_research_runs" DROP CONSTRAINT "brand_research_runs_organization_id_fkey", ADD CONSTRAINT "brand_research_runs_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "campaign_authority_notification_enrollments" DROP CONSTRAINT "campaign_authority_notificati_organization_id_authorizatio_fkey", ADD CONSTRAINT "campaign_authority_notificati_organization_id_authorizatio_fkey" FOREIGN KEY (organization_id, authorization_id) REFERENCES organization_authorizations(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_authority_notifications" DROP CONSTRAINT "campaign_authority_notificati_organization_id_campaign_id__fkey", ADD CONSTRAINT "campaign_authority_notificati_organization_id_campaign_id__fkey" FOREIGN KEY (organization_id, campaign_id, authorization_id) REFERENCES campaign_authority_notification_enrollments(organization_id, campaign_id, authorization_id) ON DELETE CASCADE;

ALTER TABLE "campaign_authority_notification_enrollments" DROP CONSTRAINT "campaign_authority_notificatio_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_authority_notificatio_organization_id_campaign_id_fkey" FOREIGN KEY (organization_id, campaign_id) REFERENCES campaigns(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_authority_notification_receipts" ADD COLUMN "_live_39_0" uuid;

UPDATE "campaign_authority_notification_receipts" SET "_live_39_0"="notification_id";

CREATE TRIGGER "deletion_fk_39" BEFORE INSERT OR UPDATE ON "campaign_authority_notification_receipts" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('notification_id','_live_39_0');

ALTER TABLE "campaign_authority_notification_receipts" DROP CONSTRAINT "campaign_authority_notification_receipts_notification_id_fkey", ADD CONSTRAINT "campaign_authority_notification_receipts_notification_id_fkey" FOREIGN KEY ("_live_39_0") REFERENCES "campaign_authority_notifications" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_automatic_preparations" DROP CONSTRAINT "campaign_automatic_preparatio_campaign_id_organization_id__fkey", ADD CONSTRAINT "campaign_automatic_preparatio_campaign_id_organization_id__fkey" FOREIGN KEY (campaign_id, organization_id, authorization_id) REFERENCES campaigns(id, organization_id, authorization_id) ON DELETE CASCADE;

ALTER TABLE "campaign_batch_review_requests" DROP CONSTRAINT "campaign_batch_review_requests_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_batch_review_requests_organization_id_campaign_id_fkey" FOREIGN KEY (organization_id, campaign_id) REFERENCES campaigns(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_creation_requests" DROP CONSTRAINT "campaign_creation_requests_authorization_id_organization_i_fkey", ADD CONSTRAINT "campaign_creation_requests_authorization_id_organization_i_fkey" FOREIGN KEY (authorization_id, organization_id) REFERENCES organization_authorizations(id, organization_id) ON DELETE CASCADE;

ALTER TABLE "campaign_creation_requests" DROP CONSTRAINT "campaign_creation_requests_campaign_id_organization_id_aut_fkey", ADD CONSTRAINT "campaign_creation_requests_campaign_id_organization_id_aut_fkey" FOREIGN KEY (campaign_id, organization_id, authorization_id) REFERENCES campaigns(id, organization_id, authorization_id) ON DELETE CASCADE;

ALTER TABLE "campaign_creation_requests" DROP CONSTRAINT "campaign_creation_requests_intake_submission_id_organizati_fkey", ADD CONSTRAINT "campaign_creation_requests_intake_submission_id_organizati_fkey" FOREIGN KEY (intake_submission_id, organization_id) REFERENCES intake_submissions(id, organization_id) ON DELETE CASCADE;

ALTER TABLE "campaign_creation_requests" DROP CONSTRAINT "campaign_creation_requests_organization_id_fkey", ADD CONSTRAINT "campaign_creation_requests_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "campaign_detail_requests" ADD COLUMN "_live_54_0" uuid;

ALTER TABLE "campaign_detail_requests" ADD COLUMN "_live_54_1" text;

UPDATE "campaign_detail_requests" SET "_live_54_0"="organization_id","_live_54_1"="campaign_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_54" BEFORE INSERT OR UPDATE ON "campaign_detail_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_54_0','campaign_id','_live_54_1');

ALTER TABLE "campaign_detail_requests" DROP CONSTRAINT "campaign_detail_requests_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_detail_requests_organization_id_campaign_id_fkey" FOREIGN KEY ("_live_54_0","_live_54_1") REFERENCES "campaign_operator_controls" ("organization_id","campaign_id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_email_artifacts" ADD COLUMN "_live_56_0" uuid;

ALTER TABLE "campaign_email_artifacts" ADD COLUMN "_live_56_1" uuid;

UPDATE "campaign_email_artifacts" SET "_live_56_0"="organization_id","_live_56_1"="participant_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_56" BEFORE INSERT OR UPDATE ON "campaign_email_artifacts" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_56_0','participant_id','_live_56_1');

ALTER TABLE "campaign_email_artifacts" DROP CONSTRAINT "campaign_email_artifacts_organization_id_participant_id_fkey", ADD CONSTRAINT "campaign_email_artifacts_organization_id_participant_id_fkey" FOREIGN KEY ("_live_56_0","_live_56_1") REFERENCES "participants" ("organization_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_email_recipient_members" ADD COLUMN "_live_58_0" uuid;

ALTER TABLE "campaign_email_recipient_members" ADD COLUMN "_live_58_1" uuid;

UPDATE "campaign_email_recipient_members" SET "_live_58_0"="organization_id","_live_58_1"="participant_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_58" BEFORE INSERT OR UPDATE ON "campaign_email_recipient_members" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_58_0','participant_id','_live_58_1');

ALTER TABLE "campaign_email_recipient_members" DROP CONSTRAINT "campaign_email_recipient_memb_organization_id_participant__fkey", ADD CONSTRAINT "campaign_email_recipient_memb_organization_id_participant__fkey" FOREIGN KEY ("_live_58_0","_live_58_1") REFERENCES "participants" ("organization_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_email_recipient_sets" ADD COLUMN "_live_61_0" uuid;

ALTER TABLE "campaign_email_recipient_sets" ADD COLUMN "_live_61_1" text;

ALTER TABLE "campaign_email_recipient_sets" ADD COLUMN "_live_61_2" uuid;

UPDATE "campaign_email_recipient_sets" SET "_live_61_0"="organization_id","_live_61_1"="campaign_id","_live_61_2"="email_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_61" BEFORE INSERT OR UPDATE ON "campaign_email_recipient_sets" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_61_0','campaign_id','_live_61_1','email_id','_live_61_2');

ALTER TABLE "campaign_email_recipient_sets" DROP CONSTRAINT "campaign_email_recipient_sets_organization_id_campaign_id__fkey", ADD CONSTRAINT "campaign_email_recipient_sets_organization_id_campaign_id__fkey" FOREIGN KEY ("_live_61_0","_live_61_1","_live_61_2") REFERENCES "campaign_emails" ("organization_id","campaign_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_email_requests" DROP CONSTRAINT "campaign_email_requests_organization_id_campaign_id_email__fkey", ADD CONSTRAINT "campaign_email_requests_organization_id_campaign_id_email__fkey" FOREIGN KEY (organization_id, campaign_id, email_id) REFERENCES campaign_emails(organization_id, campaign_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_email_revisions" ADD COLUMN "_live_66_0" uuid;

ALTER TABLE "campaign_email_revisions" ADD COLUMN "_live_66_1" text;

ALTER TABLE "campaign_email_revisions" ADD COLUMN "_live_66_2" uuid;

UPDATE "campaign_email_revisions" SET "_live_66_0"="organization_id","_live_66_1"="campaign_id","_live_66_2"="email_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_66" BEFORE INSERT OR UPDATE ON "campaign_email_revisions" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_66_0','campaign_id','_live_66_1','email_id','_live_66_2');

ALTER TABLE "campaign_email_revisions" DROP CONSTRAINT "campaign_email_revisions_organization_id_campaign_id_email_fkey", ADD CONSTRAINT "campaign_email_revisions_organization_id_campaign_id_email_fkey" FOREIGN KEY ("_live_66_0","_live_66_1","_live_66_2") REFERENCES "campaign_emails" ("organization_id","campaign_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_emails" DROP CONSTRAINT "campaign_emails_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_emails_organization_id_campaign_id_fkey" FOREIGN KEY (organization_id, campaign_id) REFERENCES campaigns(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_execution_selections" ADD COLUMN "_live_76_0" uuid;

ALTER TABLE "campaign_execution_selections" ADD COLUMN "_live_76_1" text;

UPDATE "campaign_execution_selections" SET "_live_76_0"="organization_id","_live_76_1"="campaign_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_76" BEFORE INSERT OR UPDATE ON "campaign_execution_selections" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_76_0','campaign_id','_live_76_1');

ALTER TABLE "campaign_execution_selections" DROP CONSTRAINT "campaign_execution_selections_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_execution_selections_organization_id_campaign_id_fkey" FOREIGN KEY ("_live_76_0","_live_76_1") REFERENCES "campaigns" ("organization_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_execution_units" DROP CONSTRAINT "campaign_execution_units_delivery_id_fkey", ADD CONSTRAINT "campaign_execution_units_delivery_id_fkey" FOREIGN KEY (delivery_id) REFERENCES campaign_deliveries(id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE "campaign_legacy_draft_links" DROP CONSTRAINT "campaign_legacy_draft_links_organization_id_campaign_id_em_fkey", ADD CONSTRAINT "campaign_legacy_draft_links_organization_id_campaign_id_em_fkey" FOREIGN KEY (organization_id, campaign_id, email_id) REFERENCES campaign_emails(organization_id, campaign_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_operator_controls" DROP CONSTRAINT "campaign_operator_controls_campaign_id_fkey", ADD CONSTRAINT "campaign_operator_controls_campaign_id_fkey" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "campaign_operator_controls" DROP CONSTRAINT "campaign_operator_controls_organization_id_fkey", ADD CONSTRAINT "campaign_operator_controls_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "campaign_recipient_controls" DROP CONSTRAINT "campaign_recipient_controls_organization_id_campaign_id_fkey", ADD CONSTRAINT "campaign_recipient_controls_organization_id_campaign_id_fkey" FOREIGN KEY (organization_id, campaign_id) REFERENCES campaign_operator_controls(organization_id, campaign_id) ON DELETE CASCADE;

ALTER TABLE "campaign_recipient_controls" DROP CONSTRAINT "campaign_recipient_controls_organization_id_participant_id_fkey", ADD CONSTRAINT "campaign_recipient_controls_organization_id_participant_id_fkey" FOREIGN KEY (organization_id, participant_id) REFERENCES participants(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "campaign_recipient_controls" DROP CONSTRAINT "campaign_recipient_controls_supersedes_fkey", ADD CONSTRAINT "campaign_recipient_controls_supersedes_fkey" FOREIGN KEY (supersedes) REFERENCES participants(id) ON DELETE CASCADE;

ALTER TABLE "campaign_schedule_transitions" ADD COLUMN "_live_110_0" text;

UPDATE "campaign_schedule_transitions" SET "_live_110_0"="campaign_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_110" BEFORE INSERT OR UPDATE ON "campaign_schedule_transitions" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('campaign_id','_live_110_0');

ALTER TABLE "campaign_schedule_transitions" DROP CONSTRAINT "campaign_schedule_transitions_campaign_id_fkey", ADD CONSTRAINT "campaign_schedule_transitions_campaign_id_fkey" FOREIGN KEY ("_live_110_0") REFERENCES "campaigns" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaign_schedule_transitions" ADD COLUMN "_live_111_0" uuid;

UPDATE "campaign_schedule_transitions" SET "_live_111_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_111" BEFORE INSERT OR UPDATE ON "campaign_schedule_transitions" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_111_0');

ALTER TABLE "campaign_schedule_transitions" DROP CONSTRAINT "campaign_schedule_transitions_organization_id_fkey", ADD CONSTRAINT "campaign_schedule_transitions_organization_id_fkey" FOREIGN KEY ("_live_111_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "campaigns" DROP CONSTRAINT "campaigns_authorization_id_fkey", ADD CONSTRAINT "campaigns_authorization_id_fkey" FOREIGN KEY (authorization_id) REFERENCES organization_authorizations(id) ON DELETE CASCADE;

ALTER TABLE "campaigns" DROP CONSTRAINT "campaigns_organization_id_fkey", ADD CONSTRAINT "campaigns_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "campaign_deliveries" DROP CONSTRAINT "delivery_execution_unit_scope", ADD CONSTRAINT "delivery_execution_unit_scope" FOREIGN KEY (organization_id, campaign_id, execution_unit_id, id) REFERENCES campaign_execution_units(organization_id, campaign_id, id, delivery_id) ON DELETE CASCADE;

ALTER TABLE "email_ai_analyses" DROP CONSTRAINT "email_ai_analyses_organization_id_fkey", ADD CONSTRAINT "email_ai_analyses_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "entitlement_subscribers" DROP CONSTRAINT "entitlement_subscribers_organization_id_fkey", ADD CONSTRAINT "entitlement_subscribers_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "events" DROP CONSTRAINT "fk_events_campaign", ADD CONSTRAINT "fk_events_campaign" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "events" DROP CONSTRAINT "fk_events_campaign_delivery", ADD CONSTRAINT "fk_events_campaign_delivery" FOREIGN KEY (delivery_id) REFERENCES campaign_deliveries(id) ON DELETE CASCADE;

ALTER TABLE "events" DROP CONSTRAINT "fk_events_participant", ADD CONSTRAINT "fk_events_participant" FOREIGN KEY (user_id) REFERENCES participants(id) ON DELETE CASCADE;

ALTER TABLE "individual_detail_access_logs" ADD COLUMN "_live_132_0" uuid;

UPDATE "individual_detail_access_logs" SET "_live_132_0"="authorization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_132" BEFORE INSERT OR UPDATE ON "individual_detail_access_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('authorization_id','_live_132_0');

ALTER TABLE "individual_detail_access_logs" DROP CONSTRAINT "individual_detail_access_logs_authorization_id_fkey", ADD CONSTRAINT "individual_detail_access_logs_authorization_id_fkey" FOREIGN KEY ("_live_132_0") REFERENCES "organization_authorizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "individual_detail_access_logs" ADD COLUMN "_live_133_0" uuid;

UPDATE "individual_detail_access_logs" SET "_live_133_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_133" BEFORE INSERT OR UPDATE ON "individual_detail_access_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_133_0');

ALTER TABLE "individual_detail_access_logs" DROP CONSTRAINT "individual_detail_access_logs_organization_id_fkey", ADD CONSTRAINT "individual_detail_access_logs_organization_id_fkey" FOREIGN KEY ("_live_133_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN "_live_134_0" uuid;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN "_live_134_1" uuid;

UPDATE "institutional_recipient_authorizations" SET "_live_134_0"="authorization_id","_live_134_1"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_134" BEFORE INSERT OR UPDATE ON "institutional_recipient_authorizations" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('authorization_id','_live_134_0','organization_id','_live_134_1');

ALTER TABLE "institutional_recipient_authorizations" DROP CONSTRAINT "institutional_recipient_autho_authorization_id_organizatio_fkey", ADD CONSTRAINT "institutional_recipient_autho_authorization_id_organizatio_fkey" FOREIGN KEY ("_live_134_0","_live_134_1") REFERENCES "organization_authorizations" ("id","organization_id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN "_live_135_0" uuid;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN "_live_135_1" uuid;

UPDATE "institutional_recipient_authorizations" SET "_live_135_0"="organization_id","_live_135_1"="participant_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_135" BEFORE INSERT OR UPDATE ON "institutional_recipient_authorizations" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_135_0','participant_id','_live_135_1');

ALTER TABLE "institutional_recipient_authorizations" DROP CONSTRAINT "institutional_recipient_autho_organization_id_participant__fkey", ADD CONSTRAINT "institutional_recipient_autho_organization_id_participant__fkey" FOREIGN KEY ("_live_135_0","_live_135_1") REFERENCES "participants" ("organization_id","id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "institutional_recipient_authorizations" ADD COLUMN "_live_136_0" uuid;

UPDATE "institutional_recipient_authorizations" SET "_live_136_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_136" BEFORE INSERT OR UPDATE ON "institutional_recipient_authorizations" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_136_0');

ALTER TABLE "institutional_recipient_authorizations" DROP CONSTRAINT "institutional_recipient_authorizations_organization_id_fkey", ADD CONSTRAINT "institutional_recipient_authorizations_organization_id_fkey" FOREIGN KEY ("_live_136_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "institutional_requests" ADD COLUMN "_live_139_0" uuid;

UPDATE "institutional_requests" SET "_live_139_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_139" BEFORE INSERT OR UPDATE ON "institutional_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_139_0');

ALTER TABLE "institutional_requests" DROP CONSTRAINT "institutional_requests_organization_id_fkey", ADD CONSTRAINT "institutional_requests_organization_id_fkey" FOREIGN KEY ("_live_139_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "intake_submissions" DROP CONSTRAINT "intake_submissions_organization_id_fkey", ADD CONSTRAINT "intake_submissions_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "live_test_authorizations" DROP CONSTRAINT "live_test_authorizations_consumed_delivery_id_fkey", ADD CONSTRAINT "live_test_authorizations_consumed_delivery_id_fkey" FOREIGN KEY (consumed_delivery_id) REFERENCES campaign_deliveries(id) ON DELETE CASCADE;

ALTER TABLE "live_test_runs" DROP CONSTRAINT "live_test_runs_campaign_id_fkey", ADD CONSTRAINT "live_test_runs_campaign_id_fkey" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "live_test_runs" DROP CONSTRAINT "live_test_runs_delivery_id_fkey", ADD CONSTRAINT "live_test_runs_delivery_id_fkey" FOREIGN KEY (delivery_id) REFERENCES campaign_deliveries(id) ON DELETE CASCADE;

ALTER TABLE "live_test_runs" DROP CONSTRAINT "live_test_runs_organization_id_fkey", ADD CONSTRAINT "live_test_runs_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "live_test_send_guard" DROP CONSTRAINT "live_test_send_guard_delivery_id_fkey", ADD CONSTRAINT "live_test_send_guard_delivery_id_fkey" FOREIGN KEY (delivery_id) REFERENCES campaign_deliveries(id) ON DELETE CASCADE;

ALTER TABLE "local_test_execution_runs" DROP CONSTRAINT "local_test_execution_runs_campaign_id_fkey", ADD CONSTRAINT "local_test_execution_runs_campaign_id_fkey" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "local_test_execution_runs" DROP CONSTRAINT "local_test_execution_runs_organization_id_fkey", ADD CONSTRAINT "local_test_execution_runs_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "local_test_send_intents" DROP CONSTRAINT "local_test_send_intents_execution_id_fkey", ADD CONSTRAINT "local_test_send_intents_execution_id_fkey" FOREIGN KEY (execution_id) REFERENCES campaign_execution_units(id) ON DELETE CASCADE;

ALTER TABLE "local_test_send_intents" DROP CONSTRAINT "local_test_send_intents_run_id_organization_id_fkey", ADD CONSTRAINT "local_test_send_intents_run_id_organization_id_fkey" FOREIGN KEY (run_id, organization_id) REFERENCES local_test_execution_runs(id, organization_id) ON DELETE CASCADE;

ALTER TABLE "manual_organization_requests" DROP CONSTRAINT "manual_organization_requests_organization_id_fkey", ADD CONSTRAINT "manual_organization_requests_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "operator_notifications" ADD COLUMN "_live_168_0" text;

UPDATE "operator_notifications" SET "_live_168_0"="campaign_id";

CREATE TRIGGER "deletion_fk_168" BEFORE INSERT OR UPDATE ON "operator_notifications" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('campaign_id','_live_168_0');

ALTER TABLE "operator_notifications" DROP CONSTRAINT "operator_notifications_campaign_id_fkey", ADD CONSTRAINT "operator_notifications_campaign_id_fkey" FOREIGN KEY ("_live_168_0") REFERENCES "campaigns" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "organization_classification_history" ADD COLUMN "_live_173_0" uuid;

UPDATE "organization_classification_history" SET "_live_173_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_173" BEFORE INSERT OR UPDATE ON "organization_classification_history" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_173_0');

ALTER TABLE "organization_classification_history" DROP CONSTRAINT "organization_classification_history_organization_id_fkey", ADD CONSTRAINT "organization_classification_history_organization_id_fkey" FOREIGN KEY ("_live_173_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "organization_classifications" DROP CONSTRAINT "organization_classifications_organization_id_fkey", ADD CONSTRAINT "organization_classifications_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "organization_entitlements" DROP CONSTRAINT "organization_entitlements_subscription_id_fkey", ADD CONSTRAINT "organization_entitlements_subscription_id_fkey" FOREIGN KEY (subscription_id) REFERENCES entitlement_subscribers(id) ON DELETE CASCADE;

ALTER TABLE "organization_operator_profiles" DROP CONSTRAINT "organization_operator_profiles_organization_id_fkey", ADD CONSTRAINT "organization_operator_profiles_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "organization_pending_request_edits" DROP CONSTRAINT "organization_pending_request_edits_organization_id_fkey", ADD CONSTRAINT "organization_pending_request_edits_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "organization_review_history" ADD COLUMN "_live_187_0" uuid;

UPDATE "organization_review_history" SET "_live_187_0"="organization_id" WHERE organization_id IS NOT NULL;

CREATE TRIGGER "deletion_fk_187" BEFORE INSERT OR UPDATE ON "organization_review_history" FOR EACH ROW EXECUTE FUNCTION hooklight_live_mirror('organization_id','_live_187_0');

ALTER TABLE "organization_review_history" DROP CONSTRAINT "organization_review_history_organization_id_fkey", ADD CONSTRAINT "organization_review_history_organization_id_fkey" FOREIGN KEY ("_live_187_0") REFERENCES "organizations" ("id") ON DELETE SET NULL DEFERRABLE INITIALLY IMMEDIATE;

ALTER TABLE "organization_reviews" DROP CONSTRAINT "organization_reviews_organization_id_fkey", ADD CONSTRAINT "organization_reviews_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "organization_simulation_requests" DROP CONSTRAINT "organization_simulation_reque_organization_id_submission_i_fkey", ADD CONSTRAINT "organization_simulation_reque_organization_id_submission_i_fkey" FOREIGN KEY (organization_id, submission_id) REFERENCES intake_submissions(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "organization_simulation_requests" DROP CONSTRAINT "organization_simulation_reques_organization_id_campaign_id_fkey", ADD CONSTRAINT "organization_simulation_reques_organization_id_campaign_id_fkey" FOREIGN KEY (organization_id, campaign_id) REFERENCES campaigns(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "organization_simulation_requests" DROP CONSTRAINT "organization_simulation_requests_campaign_id_fkey", ADD CONSTRAINT "organization_simulation_requests_campaign_id_fkey" FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "organization_simulation_requests" DROP CONSTRAINT "organization_simulation_requests_organization_id_fkey", ADD CONSTRAINT "organization_simulation_requests_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "organization_simulation_requests" DROP CONSTRAINT "organization_simulation_requests_submission_id_fkey", ADD CONSTRAINT "organization_simulation_requests_submission_id_fkey" FOREIGN KEY (submission_id) REFERENCES intake_submissions(id) ON DELETE CASCADE;

ALTER TABLE "organization_site_keys" DROP CONSTRAINT "organization_site_keys_organization_id_site_id_fkey", ADD CONSTRAINT "organization_site_keys_organization_id_site_id_fkey" FOREIGN KEY (organization_id, site_id) REFERENCES organization_sites(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "participants" DROP CONSTRAINT "participants_campaign_scope_id_fkey", ADD CONSTRAINT "participants_campaign_scope_id_fkey" FOREIGN KEY (campaign_scope_id) REFERENCES campaigns(id) ON DELETE CASCADE;

ALTER TABLE "participants" DROP CONSTRAINT "participants_intake_submission_id_fkey", ADD CONSTRAINT "participants_intake_submission_id_fkey" FOREIGN KEY (intake_submission_id) REFERENCES intake_submissions(id) ON DELETE CASCADE;

ALTER TABLE "participants" DROP CONSTRAINT "participants_organization_id_fkey", ADD CONSTRAINT "participants_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "participants" DROP CONSTRAINT "participants_site_scope", ADD CONSTRAINT "participants_site_scope" FOREIGN KEY (organization_id, site_id) REFERENCES organization_sites(organization_id, id) ON DELETE CASCADE;

ALTER TABLE "partner_audit_logs" ALTER COLUMN "partner_organization_id" DROP NOT NULL;

ALTER TABLE "partner_audit_logs" DROP CONSTRAINT "partner_audit_logs_partner_organization_id_fkey", ADD CONSTRAINT "partner_audit_logs_partner_organization_id_fkey" FOREIGN KEY (partner_organization_id) REFERENCES organizations(id) ON DELETE SET NULL;

ALTER TABLE "partner_clients" DROP CONSTRAINT "partner_clients_operational_organization_id_fkey", ADD CONSTRAINT "partner_clients_operational_organization_id_fkey" FOREIGN KEY (operational_organization_id) REFERENCES organizations(id) ON DELETE CASCADE;

ALTER TABLE "personal_guard_analyses" DROP CONSTRAINT "personal_guard_analyses_subscriber_id_fkey", ADD CONSTRAINT "personal_guard_analyses_subscriber_id_fkey" FOREIGN KEY (subscriber_id) REFERENCES entitlement_subscribers(id) ON DELETE CASCADE;

ALTER TABLE "security_audit_logs" ALTER COLUMN "organization_id" DROP NOT NULL;

ALTER TABLE "security_audit_logs" DROP CONSTRAINT "security_audit_logs_organization_id_fkey", ADD CONSTRAINT "security_audit_logs_organization_id_fkey" FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE SET NULL;

CREATE FUNCTION hooklight_snapshot_metadata_guard() RETURNS trigger LANGUAGE plpgsql AS $$ DECLARE k text; old_row jsonb:=to_jsonb(OLD); new_row jsonb:=to_jsonb(NEW); BEGIN
 IF public.hooklight_evidence_detach(old_row,new_row) OR public.hooklight_evidence_backfill(old_row,new_row) THEN RETURN NEW; END IF;
 IF old_row->>'organization_id' IS NULL AND new_row->>'organization_id' IS NOT NULL AND old_row->>'organization_id_snapshot' IS NULL AND new_row->>'organization_id_snapshot'=new_row->>'organization_id' THEN RETURN NEW; END IF;
 FOR k IN SELECT jsonb_object_keys(old_row||new_row) LOOP IF (k ~ '^_live_' OR k IN ('organization_live_id','organization_name_snapshot','organization_id_snapshot')) AND old_row->k IS DISTINCT FROM new_row->k THEN RAISE EXCEPTION 'Historical metadata is immutable' USING ERRCODE='42501'; END IF; END LOOP; RETURN NEW; END $$;

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_execution_activations" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "institutional_recipient_authorizations" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_detail_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "ai_campaign_drafts" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "platform_operation_audit" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "operator_notifications" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_revision_reference_bindings" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_email_recipient_members" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_email_recipient_sets" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_recipient_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_revision_recipient_sets" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "institutional_request_decisions" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "institutional_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_review_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_revision_reviews" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_email_artifacts" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_email_revisions" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_revision_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_manifest_schedules" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_schedule_intentions" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_schedule_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_execution_items" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_execution_selections" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_selection_requests" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "security_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "partner_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "organization_review_history" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "organization_classification_history" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "individual_detail_access_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "campaign_schedule_transitions" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE TRIGGER zz_deletion_metadata_guard BEFORE UPDATE ON "entitlement_audit" FOR EACH ROW EXECUTE FUNCTION hooklight_snapshot_metadata_guard();

CREATE FUNCTION hooklight_deleted_evidence_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF TG_OP='UPDATE' AND public.hooklight_evidence_detach(to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF; RAISE EXCEPTION 'Audit evidence is append-only' USING ERRCODE='42501'; END $$;

DROP TRIGGER immutable_operations ON platform_operation_audit; CREATE TRIGGER immutable_operations BEFORE UPDATE OR DELETE ON platform_operation_audit FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER immutable_operations_truncate BEFORE TRUNCATE ON platform_operation_audit FOR EACH STATEMENT EXECUTE FUNCTION hooklight_audit_immutable(); DROP TRIGGER immutable_entitlement_audit ON entitlement_audit; CREATE TRIGGER immutable_entitlement_audit BEFORE UPDATE OR DELETE ON entitlement_audit FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER immutable_entitlement_audit_truncate BEFORE TRUNCATE ON entitlement_audit FOR EACH STATEMENT EXECUTE FUNCTION hooklight_entitlement_audit_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "security_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "security_audit_logs" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "partner_audit_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "partner_audit_logs" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "organization_review_history" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "organization_review_history" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "organization_classification_history" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "organization_classification_history" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "individual_detail_access_logs" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "individual_detail_access_logs" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "campaign_schedule_transitions" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_schedule_transitions" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_immutable BEFORE UPDATE OR DELETE ON "campaign_authority_notification_receipts" FOR EACH ROW EXECUTE FUNCTION hooklight_deleted_evidence_immutable(); CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_authority_notification_receipts" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_execution_activations" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "administrative_email_receipts" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "institutional_recipient_authorizations" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_detail_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_catalog_events" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "ai_campaign_drafts" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_reference_submissions" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_submission_reviews" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_submission_sources" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "local_test_email_authorization_events" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "operator_notifications" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "operator_notification_reads" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_revision_reference_bindings" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_phishing_references" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_email_recipient_members" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_email_recipient_sets" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_recipient_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_revision_recipient_sets" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "brand_reference_reviews" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "institutional_request_decisions" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "institutional_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_review_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_revision_reviews" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_email_artifacts" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_email_revisions" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_revision_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_manifest_schedules" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_schedule_intentions" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_schedule_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_execution_items" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_execution_selections" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE TRIGGER deletion_evidence_no_truncate BEFORE TRUNCATE ON "campaign_selection_requests" FOR EACH STATEMENT EXECUTE FUNCTION hooklight_deleted_evidence_immutable();

CREATE POLICY deletion_admin_history ON partner_audit_logs FOR SELECT TO hooklight_rls_runtime USING((SELECT hooklight_global_read_allowed()));
DELETE FROM organization_deletion_migration_witness;

CREATE FUNCTION hooklight_delete_organization(actor uuid,target uuid,expected_name text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE org public.organizations%ROWTYPE;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_global_read_allowed() THEN
  RAISE EXCEPTION 'Permanent deletion authority denied' USING ERRCODE='42501'; END IF;
 SELECT * INTO org FROM public.organizations WHERE id=target FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 IF org.name IS DISTINCT FROM expected_name THEN RAISE EXCEPTION 'Organization changed' USING ERRCODE='40001'; END IF;
 IF target='5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid OR NOT EXISTS(
  SELECT 1 FROM organization_memberships m JOIN app_users u ON u.id=m.user_id
   WHERE m.organization_id<>target AND m.role='platform_admin' AND m.is_active AND u.is_active) THEN
  RAISE EXCEPTION 'Platform administration organization cannot be deleted' USING ERRCODE='22023'; END IF;
 PERFORM m.id FROM organization_memberships m WHERE m.user_id=actor AND m.organization_id<>target
  AND m.role='platform_admin' AND m.is_active FOR SHARE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Cannot remove own last administrator scope' USING ERRCODE='22023'; END IF;
 PERFORM id FROM campaigns WHERE organization_id=target FOR UPDATE;
 SET CONSTRAINTS ALL DEFERRED;
 INSERT INTO organization_deletion_transactions VALUES(txid_current(),target,org.name);
 DELETE FROM public.organizations WHERE id=target;
 INSERT INTO public.security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,action,resource_type,resource_id,details,occurred_at)
 SELECT gen_random_uuid(),NULL,actor,u.email,'platform_admin','organization_permanently_deleted','organization',target::text,
  jsonb_build_object('organization_name',org.name,'permanent',true,'audit_preserved',true),clock_timestamp()
 FROM public.app_users u WHERE u.id=actor;
 DELETE FROM organization_deletion_transactions WHERE tx=txid_current();
 SET CONSTRAINTS ALL IMMEDIATE;
 RETURN jsonb_build_object('deleted',true,'organization_id',target,'organization_name_snapshot',org.name,'history_preserved',true);
END $$;
REVOKE ALL ON FUNCTION hooklight_delete_organization(uuid,uuid,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_delete_organization(uuid,uuid,text) TO hooklight_rls_runtime;

COMMIT;