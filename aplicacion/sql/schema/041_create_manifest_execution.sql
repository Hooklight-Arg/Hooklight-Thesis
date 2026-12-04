-- B10. No backfill, transport, legacy rewrite or guard mutation.
CREATE UNIQUE INDEX IF NOT EXISTS manifest_execution_schedule_scope ON campaign_manifest_schedules(organization_id,campaign_id,id,version);
CREATE TABLE IF NOT EXISTS campaign_execution_activations (
 organization_id UUID NOT NULL, campaign_id TEXT PRIMARY KEY,
 schedule_id UUID NOT NULL, schedule_version INTEGER NOT NULL,
 schedule_hash TEXT NOT NULL, configuration JSONB NOT NULL, configuration_hash TEXT NOT NULL,
 actor_user_id UUID NOT NULL REFERENCES app_users(id), idempotency_key UUID NOT NULL,
 request_hash TEXT NOT NULL, result JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 FOREIGN KEY(organization_id,campaign_id,schedule_id,schedule_version)
 REFERENCES campaign_manifest_schedules(organization_id,campaign_id,id,version),
 UNIQUE(organization_id,campaign_id,schedule_id,schedule_version)
);
CREATE TABLE IF NOT EXISTS campaign_execution_units (
 id UUID PRIMARY KEY, organization_id UUID NOT NULL,campaign_id TEXT NOT NULL,
 schedule_id UUID NOT NULL,schedule_version INTEGER NOT NULL,intention_id UUID NOT NULL,
 delivery_id UUID NOT NULL UNIQUE, payload JSONB NOT NULL,payload_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('claimed','dispatching','sent','failed','uncertain','cancelled')),
 transition_log JSONB NOT NULL DEFAULT '[]'::jsonb,
 completion JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 UNIQUE(schedule_id,schedule_version,intention_id),
 UNIQUE(organization_id,campaign_id,id,delivery_id),
 FOREIGN KEY(organization_id,campaign_id,schedule_id,schedule_version)
 REFERENCES campaign_execution_activations(organization_id,campaign_id,schedule_id,schedule_version),
 FOREIGN KEY(schedule_id,schedule_version,intention_id)
 REFERENCES campaign_schedule_intentions(schedule_id,schedule_version,intention_id),
 FOREIGN KEY(delivery_id) REFERENCES campaign_deliveries(id) DEFERRABLE INITIALLY DEFERRED
);
ALTER TABLE campaign_deliveries ADD COLUMN IF NOT EXISTS execution_unit_id UUID;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='delivery_execution_unit_scope') THEN
  ALTER TABLE campaign_deliveries ADD CONSTRAINT delivery_execution_unit_scope
   FOREIGN KEY(organization_id,campaign_id,execution_unit_id,id)
   REFERENCES campaign_execution_units(organization_id,campaign_id,id,delivery_id);
 END IF;
END $$;
CREATE UNIQUE INDEX IF NOT EXISTS delivery_execution_unit_unique ON campaign_deliveries(execution_unit_id);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_execution_activations','campaign_execution_units'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS execution_scope ON %I',t);
  EXECUTE format('CREATE POLICY execution_scope ON %I USING(organization_id=hooklight_current_organization_id()) WITH CHECK(organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
 END LOOP;
END $$;
GRANT UPDATE ON campaign_execution_units TO hooklight_rls_runtime;
DROP TRIGGER IF EXISTS activation_immutable ON campaign_execution_activations;
CREATE TRIGGER activation_immutable BEFORE UPDATE OR DELETE ON campaign_execution_activations
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS TIMESTAMPTZ
LANGUAGE sql VOLATILE SECURITY INVOKER AS $$ SELECT clock_timestamp() $$;
REVOKE ALL ON FUNCTION hooklight_execution_now() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_execution_now() TO hooklight_rls_runtime;

-- Shared locks serialize B08/B09 writers; authority rows stay locked until admission commits.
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
 IF s.id IS DISTINCT FROM sid OR s.version IS DISTINCT FROM sv OR chosen.state IS DISTINCT FROM 'selected'
  OR (s.selection_id,s.selection_version,s.selection_hash) IS DISTINCT FROM (chosen.id,chosen.version,chosen.content_hash)
  OR c.execution_mode<>'local_safe' OR c.results_closed_at IS NOT NULL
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
REVOKE ALL ON FUNCTION hooklight_validate_manifest_execution(TEXT,UUID,INTEGER,BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_validate_manifest_execution(TEXT,UUID,INTEGER,BOOLEAN) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_execution_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE i public.campaign_schedule_intentions;
BEGIN
 IF TG_OP='INSERT' THEN
  PERFORM public.hooklight_validate_manifest_execution(NEW.campaign_id,NEW.schedule_id,NEW.schedule_version,TG_TABLE_NAME='campaign_execution_units');
  IF TG_TABLE_NAME='campaign_execution_activations' THEN
   IF NEW.actor_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
    OR NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
     WHERE m.user_id=NEW.actor_user_id AND m.is_active AND u.is_active
      AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','approver')) OR m.role='platform_admin'))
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
    OR NEW.payload->'configuration' IS DISTINCT FROM (SELECT configuration FROM public.campaign_execution_activations WHERE campaign_id=NEW.campaign_id)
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
END $$;
DROP TRIGGER IF EXISTS execution_scope ON campaign_execution_activations;
CREATE TRIGGER execution_scope BEFORE INSERT ON campaign_execution_activations FOR EACH ROW EXECUTE FUNCTION hooklight_execution_scope();
DROP TRIGGER IF EXISTS execution_scope ON campaign_execution_units;
CREATE TRIGGER execution_scope BEFORE INSERT OR UPDATE ON campaign_execution_units FOR EACH ROW EXECUTE FUNCTION hooklight_execution_scope();

-- Replace B09 admission barriers incrementally. Legacy cannot consume domain units.
CREATE OR REPLACE FUNCTION hooklight_block_new_schedule_execution() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE u public.campaign_execution_units; i public.campaign_schedule_intentions;
BEGIN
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
END $$;
