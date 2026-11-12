-- B09: immutable planning, no delivery creation, no historical backfill.
CREATE UNIQUE INDEX IF NOT EXISTS execution_item_schedule_identity ON campaign_execution_items
 (organization_id,campaign_id,selection_id,selection_version,email_id,revision_id);
CREATE UNIQUE INDEX IF NOT EXISTS artifact_schedule_identity ON campaign_email_artifacts
 (organization_id,campaign_id,email_id,revision_id,id,participant_id);
CREATE UNIQUE INDEX IF NOT EXISTS draft_schedule_identity ON ai_campaign_drafts
 (organization_id,campaign_id,id,artifact_id,participant_id);
CREATE TABLE IF NOT EXISTS campaign_manifest_schedules (
 id UUID NOT NULL, version INTEGER NOT NULL CHECK(version>=2),
 organization_id UUID NOT NULL, campaign_id TEXT NOT NULL,
 selection_id UUID NOT NULL, selection_version INTEGER NOT NULL,
 selection_hash TEXT NOT NULL CHECK(selection_hash ~ '^[a-f0-9]{64}$'),
 content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'), document JSONB NOT NULL,
 created_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(id,version), UNIQUE(campaign_id,version),
 UNIQUE(organization_id,campaign_id,id,version,selection_id,selection_version),
 FOREIGN KEY(organization_id,campaign_id,selection_id,selection_version)
 REFERENCES campaign_execution_selections(organization_id,campaign_id,id,version) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_schedule_intentions (
 schedule_id UUID NOT NULL,schedule_version INTEGER NOT NULL,
 organization_id UUID NOT NULL,campaign_id TEXT NOT NULL,
 selection_id UUID NOT NULL,selection_version INTEGER NOT NULL,email_id UUID NOT NULL,
 intention_id UUID NOT NULL,position INTEGER NOT NULL CHECK(position>0),
 revision_id UUID NOT NULL,artifact_id UUID NOT NULL,participant_id UUID NOT NULL,draft_id UUID NOT NULL,
 sequence_number INTEGER NOT NULL CHECK(sequence_number>0),scheduled_for TIMESTAMPTZ NOT NULL,document JSONB NOT NULL,
 PRIMARY KEY(schedule_id,schedule_version,intention_id),
 UNIQUE(schedule_id,schedule_version,email_id,participant_id), UNIQUE(schedule_id,schedule_version,position),
 UNIQUE(schedule_id,schedule_version,participant_id,sequence_number),
 FOREIGN KEY(organization_id,campaign_id,schedule_id,schedule_version,selection_id,selection_version)
 REFERENCES campaign_manifest_schedules(organization_id,campaign_id,id,version,selection_id,selection_version) ON DELETE RESTRICT,
 FOREIGN KEY(organization_id,campaign_id,selection_id,selection_version,email_id,revision_id)
 REFERENCES campaign_execution_items(organization_id,campaign_id,selection_id,selection_version,email_id,revision_id) ON DELETE RESTRICT,
 FOREIGN KEY(organization_id,campaign_id,email_id,revision_id,artifact_id,participant_id)
 REFERENCES campaign_email_artifacts(organization_id,campaign_id,email_id,revision_id,id,participant_id) ON DELETE RESTRICT,
 FOREIGN KEY(organization_id,campaign_id,draft_id,artifact_id,participant_id)
 REFERENCES ai_campaign_drafts(organization_id,campaign_id,id,artifact_id,participant_id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_schedule_requests (
 organization_id UUID NOT NULL,campaign_id TEXT NOT NULL,idempotency_key UUID NOT NULL,
 actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
 schedule_id UUID NOT NULL,schedule_version INTEGER NOT NULL,result JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY(organization_id,campaign_id,idempotency_key),
 FOREIGN KEY(schedule_id,schedule_version) REFERENCES campaign_manifest_schedules(id,version) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_manifest_schedules','campaign_schedule_intentions','campaign_schedule_requests'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS schedule_read ON %I',t);
  EXECUTE format('DROP POLICY IF EXISTS schedule_insert ON %I',t);
  EXECUTE format('CREATE POLICY schedule_read ON %I FOR SELECT USING(organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('CREATE POLICY schedule_insert ON %I FOR INSERT WITH CHECK(organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('DROP TRIGGER IF EXISTS schedule_immutable ON %I',t);
  EXECUTE format('CREATE TRIGGER schedule_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
 END LOOP;
END $$;

-- Persisted explicit provenance is the capability marker. No intent is inferred.
CREATE OR REPLACE FUNCTION hooklight_requires_manifest_schedule(cid TEXT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.campaign_creation_requests WHERE campaign_id=cid)
 OR EXISTS(SELECT 1 FROM public.campaign_emails WHERE campaign_id=cid AND origin='explicit')
 OR EXISTS(SELECT 1 FROM public.campaign_email_revisions WHERE campaign_id=cid AND origin<>'legacy_snapshot')
 OR EXISTS(SELECT 1 FROM public.campaign_execution_selections WHERE campaign_id=cid)
$$;
REVOKE ALL ON FUNCTION hooklight_requires_manifest_schedule(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_requires_manifest_schedule(TEXT) TO hooklight_rls_runtime;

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
  IF c.status<>'draft' OR c.is_active OR c.execution_mode<>'local_safe' OR c.results_closed_at IS NOT NULL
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
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_manifest_schedules','campaign_schedule_intentions','campaign_schedule_requests'] LOOP
  EXECUTE format('DROP TRIGGER IF EXISTS manifest_schedule_scope ON %I',t);
  EXECUTE format('CREATE TRIGGER manifest_schedule_scope BEFORE INSERT ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_manifest_schedule_scope()',t);
 END LOOP;
END $$;
CREATE OR REPLACE FUNCTION hooklight_manifest_schedule_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE actual JSONB; expected INTEGER;
BEGIN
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
END $$;
DROP TRIGGER IF EXISTS manifest_schedule_complete ON campaign_manifest_schedules;
CREATE CONSTRAINT TRIGGER manifest_schedule_complete AFTER INSERT ON campaign_manifest_schedules
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_manifest_schedule_complete();

-- Close legacy writes and activation for the new model until B10, leaving history untouched.
CREATE OR REPLACE FUNCTION hooklight_block_new_schedule_execution() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF TG_TABLE_NAME='campaign_deliveries' THEN
  PERFORM pg_advisory_xact_lock(hashtextextended('b09:slots:'||NEW.organization_id::text,0));
  PERFORM pg_advisory_xact_lock(hashtextextended('b04:bridge:'||NEW.campaign_id,0));
  IF public.hooklight_requires_manifest_schedule(NEW.campaign_id) THEN
   RAISE EXCEPTION 'B09 sólo planifica; Deliveries del modelo nuevo requieren B10.' USING ERRCODE='23514';
  END IF;
 ELSIF public.hooklight_requires_manifest_schedule(NEW.id) AND (NEW.is_active OR NEW.status IN ('scheduled','running')
   OR NEW.activation_status='authorized') THEN
  RAISE EXCEPTION 'La ejecución del modelo nuevo permanece bloqueada hasta B10.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS new_model_no_delivery ON campaign_deliveries;
CREATE TRIGGER new_model_no_delivery BEFORE INSERT ON campaign_deliveries FOR EACH ROW EXECUTE FUNCTION hooklight_block_new_schedule_execution();
DROP TRIGGER IF EXISTS new_model_no_activation ON campaigns;
CREATE TRIGGER new_model_no_activation BEFORE UPDATE OF is_active,status,activation_status ON campaigns FOR EACH ROW EXECUTE FUNCTION hooklight_block_new_schedule_execution();
