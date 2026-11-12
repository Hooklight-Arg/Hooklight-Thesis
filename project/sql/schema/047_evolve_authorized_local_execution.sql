-- Evolve LOCAL B09/B10 only. Historical rows, guards and QA are preserved.

CREATE TABLE IF NOT EXISTS local_test_execution_runs (
 id UUID PRIMARY KEY,organization_id UUID NOT NULL REFERENCES organizations(id),campaign_id TEXT NOT NULL REFERENCES campaigns(id),
 actor_user_id UUID NOT NULL REFERENCES app_users(id),request_hash TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'running' CHECK(state IN ('running','completed','requires_action')),
 results JSONB NOT NULL DEFAULT '[]'::jsonb,created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(id,organization_id)
);
CREATE TABLE IF NOT EXISTS local_test_send_intents (
 execution_id UUID PRIMARY KEY REFERENCES campaign_execution_units(id),organization_id UUID NOT NULL,
 run_id UUID NOT NULL,prepared_at TIMESTAMPTZ,created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 FOREIGN KEY(run_id,organization_id) REFERENCES local_test_execution_runs(id,organization_id)
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['local_test_execution_runs','local_test_send_intents'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS tenant_scope ON %I',t);
  EXECUTE format('CREATE POLICY tenant_scope ON %I USING(organization_id=hooklight_current_organization_id()) WITH CHECK(organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
 END LOOP;
END $$;
GRANT UPDATE(state,results) ON local_test_execution_runs TO hooklight_rls_runtime;
GRANT UPDATE(prepared_at) ON local_test_send_intents TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_local_send_intent_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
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
END $$;
DROP TRIGGER IF EXISTS local_real_run_scope ON local_test_execution_runs;
CREATE TRIGGER local_real_run_scope BEFORE INSERT ON local_test_execution_runs FOR EACH ROW EXECUTE FUNCTION hooklight_local_send_intent_scope();
DROP TRIGGER IF EXISTS local_real_intent_scope ON local_test_send_intents;
CREATE TRIGGER local_real_intent_scope BEFORE INSERT OR UPDATE ON local_test_send_intents FOR EACH ROW EXECUTE FUNCTION hooklight_local_send_intent_scope();

-- Fail closed at DB admission too; no legacy Mailgun reservation can bypass B10.
CREATE OR REPLACE FUNCTION hooklight_authorized_local_delivery_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE address TEXT;
BEGIN
 IF NEW.transport='mailgun' AND (TG_OP='INSERT' OR (NEW.status='claimed' AND OLD.status IS DISTINCT FROM 'claimed')) THEN
  SELECT u.payload->'recipient'->>'address' INTO address FROM public.campaign_execution_units u
    WHERE u.id=NEW.execution_unit_id AND u.delivery_id=NEW.id AND u.organization_id=NEW.organization_id AND u.campaign_id=NEW.campaign_id;
  IF address IS NULL OR NOT public.hooklight_local_address_authorized(address) THEN
   RAISE EXCEPTION 'Real LOCAL delivery requires B10 and prior exact address permission' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS authorized_local_delivery_gate ON campaign_deliveries;
CREATE TRIGGER authorized_local_delivery_gate BEFORE INSERT OR UPDATE OF status,transport ON campaign_deliveries
 FOR EACH ROW EXECUTE FUNCTION hooklight_authorized_local_delivery_gate();

CREATE OR REPLACE FUNCTION hooklight_authorized_local_unit_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.payload->'configuration'->>'transport'='mailgun' AND NEW.state='dispatching' THEN
  IF NOT EXISTS(SELECT 1 FROM public.local_test_send_intents WHERE execution_id=NEW.id)
   OR NOT public.hooklight_local_address_authorized(NEW.payload->'recipient'->>'address') THEN
   RAISE EXCEPTION 'Real dispatch requires human intent and active address permission' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS authorized_local_unit_gate ON campaign_execution_units;
CREATE TRIGGER authorized_local_unit_gate BEFORE INSERT OR UPDATE OF state ON campaign_execution_units
 FOR EACH ROW EXECUTE FUNCTION hooklight_authorized_local_unit_gate();


CREATE OR REPLACE FUNCTION hooklight_manifest_schedule_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE s public.campaign_manifest_schedules; previous public.campaign_manifest_schedules;
 chosen public.campaign_execution_selections; item public.campaign_execution_items;
 c public.campaigns; a public.organization_authorizations; auth_doc JSONB; r JSONB;
 local_at TIMESTAMP; actual JSONB;
BEGIN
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
  IF c.status<>'draft' OR c.is_active OR c.execution_mode NOT IN ('local_safe','local_live_test') OR c.results_closed_at IS NOT NULL
   OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=c.id) THEN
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
     OR p.intake_submission_id IS DISTINCT FROM c.authorization_id OR m.document IS DISTINCT FROM jsonb_build_object(
      'participant_id',p.id::text,'address',p.email,'recipient_type',p.recipient_type,'shared_mailbox_label',p.shared_mailbox_label))) THEN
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
END $$;

CREATE OR REPLACE FUNCTION hooklight_validate_manifest_execution(cid TEXT,sid UUID,sv INTEGER,active_required BOOLEAN)
RETURNS VOID LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE c public.campaigns; s public.campaign_manifest_schedules; chosen public.campaign_execution_selections;
 a public.organization_authorizations; auth_doc JSONB; item public.campaign_execution_items; now_at TIMESTAMPTZ;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended('b08:'||public.hooklight_current_organization_id()::text||':'||cid,0));
 SELECT * INTO c FROM public.campaigns WHERE id=cid AND organization_id=public.hooklight_current_organization_id() FOR UPDATE;
 IF c.id IS NULL THEN RAISE EXCEPTION 'Campaña fuera del contexto.' USING ERRCODE='42501'; END IF;
 PERFORM id FROM public.campaign_emails WHERE campaign_id=cid ORDER BY id FOR UPDATE;
 SELECT * INTO s FROM public.campaign_manifest_schedules WHERE campaign_id=cid ORDER BY version DESC LIMIT 1;
 SELECT * INTO chosen FROM public.campaign_execution_selections WHERE campaign_id=cid ORDER BY version DESC LIMIT 1;
 now_at=public.hooklight_execution_now();
 IF c.execution_mode='local_live_test' AND EXISTS(
  SELECT 1 FROM public.campaign_execution_items ei,
   LATERAL jsonb_array_elements(ei.document->'recipients'->'recipients') recipient
  WHERE ei.selection_id=chosen.id AND ei.selection_version=chosen.version
   AND NOT public.hooklight_local_address_authorized(recipient->>'address')) THEN
  RAISE EXCEPTION 'Real recipient not authorized for LOCAL tests' USING ERRCODE='23514';
 END IF;
 IF s.id IS DISTINCT FROM sid OR s.version IS DISTINCT FROM sv OR chosen.state IS DISTINCT FROM 'selected'
  OR (s.selection_id,s.selection_version,s.selection_hash) IS DISTINCT FROM (chosen.id,chosen.version,chosen.content_hash)
  OR c.execution_mode NOT IN ('local_safe','local_live_test') OR c.results_closed_at IS NOT NULL
  OR now_at<c.start_date OR now_at>c.end_date
  OR (active_required AND (c.status<>'running' OR NOT c.is_active OR c.activation_status<>'authorized' OR c.tracking_status<>'open'))
  OR (NOT active_required AND (c.status<>'draft' OR c.is_active OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=cid)))
 THEN RAISE EXCEPTION 'Agenda, selección, ventana o estado incompatibles.' USING ERRCODE='23514'; END IF;
 SELECT * INTO a FROM public.organization_authorizations WHERE id=c.authorization_id FOR SHARE;
 PERFORM id FROM public.intake_submissions WHERE id=a.id FOR SHARE;
 PERFORM id FROM public.company_systems WHERE organization_id=c.organization_id FOR SHARE;
 SELECT jsonb_build_object('id',a.id::text,'authorization_confirmed',a.authorization_confirmed,'authorized_scope',a.authorized_scope,
  'accepts_no_real_credentials',a.accepts_no_real_credentials,'accepts_educational_use',a.accepts_educational_use,
  'accepts_aggregate_reporting',a.accepts_aggregate_reporting,'accepts_data_minimization',a.accepts_data_minimization,
  'operator_review_status',i.operator_review_status) INTO auth_doc FROM public.intake_submissions i WHERE i.id=a.id;
 IF auth_doc IS DISTINCT FROM (chosen.authority-'allowed_start_date'-'allowed_end_date')
  OR a.allowed_start_date IS DISTINCT FROM (chosen.authority->>'allowed_start_date')::timestamptz
  OR a.allowed_end_date IS DISTINCT FROM (chosen.authority->>'allowed_end_date')::timestamptz
  OR NOT a.authorization_confirmed OR now_at NOT BETWEEN a.allowed_start_date AND a.allowed_end_date
  OR EXISTS(SELECT 1 FROM public.company_systems WHERE organization_id=c.organization_id AND approval_status<>'approved')
 THEN RAISE EXCEPTION 'Autorización institucional obsoleta.' USING ERRCODE='23514'; END IF;
 FOR item IN SELECT * FROM public.campaign_execution_items WHERE selection_id=chosen.id AND selection_version=chosen.version LOOP
  IF item.approval_id IS DISTINCT FROM (SELECT id FROM public.campaign_revision_reviews WHERE email_id=item.email_id AND decision='approved' ORDER BY number DESC LIMIT 1)
   OR item.approval_id IS DISTINCT FROM (SELECT id FROM public.campaign_revision_reviews WHERE email_id=item.email_id AND revision_id=item.revision_id ORDER BY number DESC LIMIT 1)
   OR item.set_version IS DISTINCT FROM (SELECT max(version) FROM public.campaign_email_recipient_sets WHERE email_id=item.email_id)
   OR item.revision_hash IS DISTINCT FROM (SELECT content_hash FROM public.campaign_email_revisions WHERE id=item.revision_id)
   OR item.set_hash IS DISTINCT FROM (SELECT content_hash FROM public.campaign_email_recipient_sets WHERE id=item.set_id AND version=item.set_version)
  THEN RAISE EXCEPTION 'Aprobación, revisión o destinatarios obsoletos.' USING ERRCODE='23514'; END IF;
  PERFORM p.id FROM public.participants p JOIN public.campaign_email_recipient_members m ON m.participant_id=p.id
   WHERE m.set_id=item.set_id AND m.set_version=item.set_version FOR SHARE OF p;
  IF EXISTS(SELECT 1 FROM public.campaign_email_recipient_members m JOIN public.participants p ON p.id=m.participant_id
   WHERE m.set_id=item.set_id AND m.set_version=item.set_version AND (NOT p.consent OR p.organization_id<>c.organization_id
    OR p.intake_submission_id IS DISTINCT FROM c.authorization_id OR m.document IS DISTINCT FROM jsonb_build_object(
     'participant_id',p.id::text,'address',p.email,'recipient_type',p.recipient_type,'shared_mailbox_label',p.shared_mailbox_label)))
  THEN RAISE EXCEPTION 'Consentimiento o destinatario modificado.' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION hooklight_contextual_campaign_execution_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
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
END $$;


CREATE OR REPLACE FUNCTION hooklight_recipient_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE s JSONB; provenance TEXT; draft UUID; actual JSONB;
BEGIN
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
    IF actual IS NULL OR actual IS DISTINCT FROM NEW.document THEN
      RAISE EXCEPTION 'Participante o snapshot inválido.' USING ERRCODE='23514';
    END IF;
    IF provenance='legacy_draft_snapshot' THEN
      IF jsonb_array_length(s->'recipients')<>1 OR NOT EXISTS(SELECT 1 FROM public.ai_campaign_drafts d
          WHERE d.id=draft AND d.participant_id=NEW.participant_id AND d.organization_id=NEW.organization_id AND d.campaign_id=NEW.campaign_id) THEN
        RAISE EXCEPTION 'El draft conserva exclusivamente su participante.' USING ERRCODE='23514';
      END IF;
    ELSE
      IF NOT EXISTS(SELECT 1 FROM public.campaigns c JOIN public.participants p
          ON p.organization_id=c.organization_id AND p.intake_submission_id=c.authorization_id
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
END $$;

CREATE OR REPLACE FUNCTION hooklight_review_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE v INTEGER;
BEGIN
  IF current_user='hooklight_rls_runtime' AND NEW.organization_id IS DISTINCT FROM public.hooklight_current_organization_id() THEN
    RAISE EXCEPTION 'Organización no autorizada.' USING ERRCODE='42501';
  END IF;
  IF current_user='hooklight_rls_runtime' AND NEW.reviewed_by::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE) THEN
    RAISE EXCEPTION 'Actor de revisión no autorizado.' USING ERRCODE='42501';
  END IF;
  SELECT version INTO v FROM public.campaign_emails WHERE id=NEW.email_id
    AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id FOR UPDATE;
  IF v IS NULL THEN RAISE EXCEPTION 'Correo inexistente.' USING ERRCODE='23503'; END IF;
  IF NOT EXISTS(SELECT 1 FROM public.campaigns c WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id
      AND c.status='draft' AND NOT c.is_active AND c.execution_mode IN ('local_safe','local_live_test') AND c.results_closed_at IS NULL)
      OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=NEW.campaign_id) THEN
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
END $$;

CREATE OR REPLACE FUNCTION hooklight_execution_selection_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE v INTEGER; previous public.campaign_execution_selections; s public.campaign_execution_selections;
  r JSONB; a JSONB; recipients JSONB; effective UUID;
BEGIN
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
    IF NOT EXISTS(SELECT 1 FROM public.campaigns WHERE id=NEW.campaign_id AND status='draft' AND NOT is_active
        AND execution_mode IN ('local_safe','local_live_test') AND results_closed_at IS NULL)
        OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=NEW.campaign_id) THEN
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
          AND (NOT p.consent OR p.intake_submission_id IS DISTINCT FROM c.authorization_id OR p.organization_id<>NEW.organization_id
            OR m.document IS DISTINCT FROM jsonb_build_object('participant_id',p.id::text,'address',p.email,
              'recipient_type',p.recipient_type,'shared_mailbox_label',p.shared_mailbox_label))) THEN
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
END $$;
