-- Candidate: campaign editing and policy. Apply to isolated QA first. No backfill,
-- approvals, deliveries, workflow activation or change of transport.
ALTER TABLE participants ADD COLUMN IF NOT EXISTS campaign_scope_id TEXT REFERENCES campaigns(id) ON DELETE RESTRICT;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS preferred_send_start TIME NOT NULL DEFAULT '09:00';
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS preferred_send_end TIME NOT NULL DEFAULT '18:00';
DROP INDEX IF EXISTS idx_participants_organization_email;
CREATE UNIQUE INDEX IF NOT EXISTS idx_participants_organization_email ON participants(organization_id,email)
 WHERE organization_id IS NOT NULL AND campaign_scope_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_participants_campaign_email ON participants(organization_id,campaign_scope_id,lower(email))
 WHERE campaign_scope_id IS NOT NULL AND is_active;

CREATE TABLE IF NOT EXISTS campaign_operator_controls (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
 preferred_start TIME NOT NULL DEFAULT '09:00',preferred_end TIME NOT NULL DEFAULT '18:00',
 approved_schedule_hash TEXT, programming_draft JSONB, UNIQUE(organization_id,campaign_id),
 CHECK(preferred_start>='07:00' AND preferred_start<preferred_end AND preferred_end<='23:00')
);
CREATE TABLE IF NOT EXISTS campaign_recipient_controls (
 organization_id UUID NOT NULL,campaign_id TEXT NOT NULL,participant_id UUID NOT NULL,
 frequency_key UUID NOT NULL, supersedes UUID REFERENCES participants(id) ON DELETE RESTRICT,
 enabled BOOLEAN NOT NULL DEFAULT true,confirmed BOOLEAN NOT NULL DEFAULT false,
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
 PRIMARY KEY(campaign_id,participant_id),
 FOREIGN KEY(organization_id,campaign_id) REFERENCES campaign_operator_controls(organization_id,campaign_id) ON DELETE RESTRICT,
 FOREIGN KEY(organization_id,participant_id) REFERENCES participants(organization_id,id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS campaign_one_enabled_identity ON campaign_recipient_controls(campaign_id,frequency_key) WHERE enabled;
CREATE TABLE IF NOT EXISTS campaign_detail_requests (
 organization_id UUID NOT NULL,campaign_id TEXT NOT NULL,idempotency_key UUID NOT NULL,
 actor_user_id UUID NOT NULL REFERENCES app_users(id),request_hash TEXT NOT NULL,result JSONB NOT NULL,
 PRIMARY KEY(campaign_id,idempotency_key),
 FOREIGN KEY(organization_id,campaign_id) REFERENCES campaign_operator_controls(organization_id,campaign_id) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_operator_controls','campaign_recipient_controls','campaign_detail_requests'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS campaign_detail_scope ON %I',t);
  EXECUTE format('CREATE POLICY campaign_detail_scope ON %I USING(organization_id=hooklight_current_organization_id()) WITH CHECK(organization_id=hooklight_current_organization_id())',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE ON %I TO hooklight_rls_runtime',t);
 END LOOP;
END $$;
REVOKE UPDATE ON campaign_detail_requests FROM hooklight_rls_runtime;
DROP TRIGGER IF EXISTS campaign_detail_receipt_immutable ON campaign_detail_requests;
CREATE TRIGGER campaign_detail_receipt_immutable BEFORE UPDATE OR DELETE ON campaign_detail_requests FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

CREATE OR REPLACE FUNCTION hooklight_detail_editable(cid TEXT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.campaigns c JOIN public.campaign_operator_controls k ON k.campaign_id=c.id
  WHERE c.id=cid AND c.status IN ('draft','approved','scheduled','running') AND c.results_closed_at IS NULL
  AND c.execution_mode='local_safe')
$$;
REVOKE ALL ON FUNCTION hooklight_detail_editable(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_detail_editable(TEXT) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_campaign_edit_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE cid TEXT; oid UUID; c public.campaigns;
BEGIN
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
END $$;
DROP TRIGGER IF EXISTS campaign_closed_guard ON campaigns;
CREATE TRIGGER campaign_closed_guard BEFORE UPDATE OR DELETE ON campaigns FOR EACH ROW EXECUTE FUNCTION hooklight_campaign_edit_guard();
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_operator_controls','campaign_recipient_controls','campaign_emails',
 'campaign_email_revisions','campaign_email_recipient_sets','campaign_revision_reviews','campaign_execution_selections','campaign_manifest_schedules'] LOOP
  EXECUTE format('DROP TRIGGER IF EXISTS campaign_closed_guard ON %I',t);
  EXECUTE format('CREATE TRIGGER campaign_closed_guard BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_campaign_edit_guard()',t);
 END LOOP;
END $$;

-- Keep every activation as immutable evidence, including reapproval of an edited
-- agenda. Existing execution-unit foreign keys use the retained scoped UNIQUE.
ALTER TABLE campaign_execution_activations DROP CONSTRAINT campaign_execution_activations_pkey;
ALTER TABLE campaign_execution_activations ADD PRIMARY KEY(campaign_id,schedule_version);
CREATE UNIQUE INDEX IF NOT EXISTS campaign_activation_idempotency ON campaign_execution_activations(campaign_id,idempotency_key);

-- Add campaign-local admission without changing the old authority function.
CREATE OR REPLACE FUNCTION hooklight_detail_recipient_enabled(cid TEXT,pid UUID,confirmed BOOLEAN DEFAULT false)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT NOT EXISTS(SELECT 1 FROM public.campaign_operator_controls WHERE campaign_id=cid)
 OR EXISTS(SELECT 1 FROM public.campaign_recipient_controls WHERE campaign_id=cid AND participant_id=pid AND enabled AND (NOT confirmed OR campaign_recipient_controls.confirmed))
$$;
REVOKE ALL ON FUNCTION hooklight_detail_recipient_enabled(TEXT,UUID,BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_detail_recipient_enabled(TEXT,UUID,BOOLEAN) TO hooklight_rls_runtime;


-- Exact existing scope bodies, with the bounded detail-policy branches.
CREATE OR REPLACE FUNCTION public.hooklight_review_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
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
END $$;

CREATE OR REPLACE FUNCTION public.hooklight_execution_selection_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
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
END $$;

CREATE OR REPLACE FUNCTION public.hooklight_manifest_schedule_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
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
END $$;

CREATE OR REPLACE FUNCTION public.hooklight_manifest_schedule_complete() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
DECLARE actual JSONB; expected INTEGER;
BEGIN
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
END $$;

CREATE OR REPLACE FUNCTION public.hooklight_validate_manifest_execution(cid text, sid uuid, sv integer, active_required boolean) RETURNS void
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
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
 PERFORM public.hooklight_detail_activation_gate(cid,sid,sv,active_required);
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
  OR ((active_required OR NOT public.hooklight_detail_editable(cid)) AND now_at<c.start_date) OR now_at>c.end_date
  OR (active_required AND (c.status<>'running' OR NOT c.is_active OR c.activation_status<>'authorized' OR c.tracking_status<>'open'))
  OR (NOT active_required AND NOT public.hooklight_detail_editable(cid) AND (c.status<>'draft' OR c.is_active OR EXISTS(SELECT 1 FROM public.campaign_deliveries WHERE campaign_id=cid)))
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
  OR NOT a.authorization_confirmed OR now_at>a.allowed_end_date OR (active_required AND now_at<a.allowed_start_date)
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
    OR NOT public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id) OR NOT public.hooklight_recipient_snapshot_matches(c.organization_id,p.id,m.document)))
  THEN RAISE EXCEPTION 'Consentimiento o destinatario modificado.' USING ERRCODE='23514'; END IF;
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION public.hooklight_execution_scope() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
DECLARE i public.campaign_schedule_intentions;
BEGIN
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
END $$;

-- Reviewed calendar cache; runtime role can read but cannot silently change it.
CREATE TABLE IF NOT EXISTS campaign_holidays_ar(day DATE PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('national','bank','tourism')));
GRANT SELECT ON campaign_holidays_ar TO hooklight_rls_runtime;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-01-01','Año Nuevo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-02-16','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-02-17','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-03-23','Día no laborable turístico','tourism') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-03-24','Memoria por la Verdad y la Justicia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-04-02','Malvinas / Jueves Santo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-04-03','Viernes Santo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-05-01','Día del Trabajador','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-05-25','Revolución de Mayo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-06-15','Güemes','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-06-20','Belgrano','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-07-09','Independencia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-07-10','Día no laborable turístico','tourism') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-08-17','San Martín','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-10-12','Diversidad Cultural','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-11-06','Día del Bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-11-09','Visita del Papa León XIV','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-11-10','Visita del Papa León XIV · bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-11-23','Soberanía Nacional','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-12-07','Día no laborable turístico','tourism') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-12-08','Inmaculada Concepción','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2026-12-25','Navidad','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-01-01','Año Nuevo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-02-08','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-02-09','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-03-24','Memoria por la Verdad y la Justicia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-03-25','Jueves Santo · bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-03-26','Viernes Santo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-04-02','Malvinas','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-05-01','Día del Trabajador','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-05-25','Revolución de Mayo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-06-20','Belgrano','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-06-21','Güemes','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-07-09','Independencia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-08-16','San Martín','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-10-11','Diversidad Cultural','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-11-06','Día del Bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-11-20','Soberanía Nacional','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-12-08','Inmaculada Concepción','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2027-12-25','Navidad','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-01-01','Año Nuevo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-02-28','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-02-29','Carnaval','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-03-24','Memoria por la Verdad y la Justicia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-04-02','Malvinas','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-04-13','Jueves Santo · bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-04-14','Viernes Santo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-05-01','Día del Trabajador','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-05-25','Revolución de Mayo','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-06-17','Güemes','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-06-20','Belgrano','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-07-09','Independencia','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-08-21','San Martín','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-10-16','Diversidad Cultural','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-11-06','Día del Bancario','bank') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-11-20','Soberanía Nacional','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-12-08','Inmaculada Concepción','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;
INSERT INTO campaign_holidays_ar(day,name,kind) VALUES('2028-12-25','Navidad','national') ON CONFLICT(day) DO UPDATE SET name=EXCLUDED.name,kind=EXCLUDED.kind;

CREATE OR REPLACE FUNCTION hooklight_campaign_already_sent(cid TEXT,eid UUID,pid UUID) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.campaign_deliveries d JOIN public.ai_campaign_drafts a ON a.id=d.draft_id
 JOIN public.campaign_email_artifacts f ON f.id=a.artifact_id
 LEFT JOIN public.campaign_recipient_controls old ON old.campaign_id=d.campaign_id AND old.participant_id=d.participant_id
 LEFT JOIN public.campaign_recipient_controls current ON current.campaign_id=cid AND current.participant_id=pid
 WHERE d.campaign_id=cid AND f.email_id=eid AND d.status='sent'
 AND COALESCE(old.frequency_key,d.participant_id)=COALESCE(current.frequency_key,pid))
$$;

CREATE OR REPLACE FUNCTION hooklight_validate_detail_intention(cid TEXT,pid UUID,eid UUID,at TIMESTAMPTZ,doc JSONB) RETURNS VOID
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE c public.campaigns;k public.campaign_operator_controls;local_at TIMESTAMP;b TEXT;h TEXT;
BEGIN
 SELECT * INTO k FROM public.campaign_operator_controls WHERE campaign_id=cid;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT * INTO c FROM public.campaigns WHERE id=cid;
 local_at=at AT TIME ZONE 'America/Argentina/Buenos_Aires';
 IF NOT public.hooklight_detail_editable(cid) OR NOT public.hooklight_detail_recipient_enabled(cid,pid,false)
  OR public.hooklight_campaign_already_sent(cid,eid,pid) OR extract(isodow FROM local_at)>5
  OR local_at::time<k.preferred_start OR local_at::time>=k.preferred_end
  OR extract(year FROM local_at) NOT BETWEEN 2026 AND 2028 THEN
  RAISE EXCEPTION 'Fecha, destinatario o franja incompatibles con la política' USING ERRCODE='23514'; END IF;
 b=lower(doc->>'brand');
 IF b NOT IN ('arca','afip','anses','microsoft','microsoft 365','office 365','mercado pago','mercadopago','edemsa',
 'google','google workspace','hooklight','banco galicia','galicia','banco nacion','santander','bbva','banco santander','banco macro','macro','banco provincia','banco patagonia') THEN
 RAISE EXCEPTION 'Marca sin política de feriados' USING ERRCODE='23514'; END IF;
 SELECT kind INTO h FROM public.campaign_holidays_ar WHERE day=local_at::date;
 IF h IS NOT NULL AND b NOT IN ('microsoft','microsoft 365','office 365','mercado pago','mercadopago','edemsa','google','google workspace','hooklight')
 AND NOT (h='bank' AND b IN ('arca','afip','anses')) THEN
 RAISE EXCEPTION 'La marca no admite envíos en este feriado' USING ERRCODE='23514'; END IF;
END $$;

CREATE OR REPLACE FUNCTION hooklight_validate_detail_schedule(cid TEXT,sid UUID,sv INTEGER) RETURNS VOID
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE s public.campaign_manifest_schedules;c public.campaigns;expected INTEGER;actual JSONB;
BEGIN
 SELECT * INTO s FROM public.campaign_manifest_schedules WHERE id=sid AND version=sv;
 SELECT * INTO c FROM public.campaigns WHERE id=cid;
 SELECT count(*) INTO expected FROM public.campaign_execution_items item,
 LATERAL jsonb_array_elements(item.document->'recipients'->'recipients') r
 WHERE item.selection_id=s.selection_id AND item.selection_version=s.selection_version
 AND NOT public.hooklight_campaign_already_sent(cid,item.email_id,(r->>'participant_id')::uuid);
 SELECT jsonb_agg(document ORDER BY position) INTO actual FROM public.campaign_schedule_intentions WHERE schedule_id=sid AND schedule_version=sv;
 IF actual IS DISTINCT FROM s.document->'items' OR jsonb_array_length(actual) IS DISTINCT FROM expected
  OR (s.document->>'allowed_start_date')::date < COALESCE((c.activation_approved_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date,
    (clock_timestamp() AT TIME ZONE 'America/Argentina/Buenos_Aires')::date)+7
  OR (SELECT count(*) FROM generate_series((s.document->>'allowed_start_date')::date,(s.document->>'allowed_end_date')::date,interval '1 day') day
       WHERE extract(isodow FROM day)<=5)<5
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_recipient_controls r
    ON r.campaign_id=i.campaign_id AND r.participant_id=i.participant_id JOIN public.participants p ON p.id=i.participant_id
    WHERE i.schedule_id=sid AND i.schedule_version=sv AND p.recipient_type='individual'
    GROUP BY r.frequency_key,(i.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::date HAVING count(*)>1)
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_recipient_controls r
    ON r.campaign_id=i.campaign_id AND r.participant_id=i.participant_id JOIN public.participants p ON p.id=i.participant_id
    JOIN public.campaign_deliveries d ON d.campaign_id=cid AND d.status='sent'
    JOIN public.campaign_recipient_controls old ON old.campaign_id=cid AND old.participant_id=d.participant_id AND old.frequency_key=r.frequency_key
    WHERE i.schedule_id=sid AND i.schedule_version=sv AND p.recipient_type='individual'
     AND (COALESCE(d.sent_at,d.scheduled_for) AT TIME ZONE 'America/Argentina/Buenos_Aires')::date=(i.scheduled_for AT TIME ZONE 'America/Argentina/Buenos_Aires')::date)
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions WHERE schedule_id=sid AND schedule_version=sv GROUP BY date_trunc('minute',scheduled_for) HAVING count(*)>1)
  OR EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN public.campaign_schedule_intentions other
    ON i.organization_id=other.organization_id AND i.campaign_id<>other.campaign_id AND date_trunc('minute',i.scheduled_for)=date_trunc('minute',other.scheduled_for)
    WHERE i.schedule_id=sid AND i.schedule_version=sv AND other.schedule_version=(SELECT max(version) FROM public.campaign_manifest_schedules WHERE campaign_id=other.campaign_id))
 THEN RAISE EXCEPTION 'La agenda incumple fechas, frecuencia o integridad' USING ERRCODE='23514'; END IF;
END $$;

CREATE OR REPLACE FUNCTION hooklight_detail_activation_gate(cid TEXT,sid UUID,sv INTEGER,active_required BOOLEAN) RETURNS VOID
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE k public.campaign_operator_controls;c public.campaigns;s public.campaign_manifest_schedules;
BEGIN
 SELECT * INTO k FROM public.campaign_operator_controls WHERE campaign_id=cid;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT * INTO c FROM public.campaigns WHERE id=cid;
 SELECT * INTO s FROM public.campaign_manifest_schedules WHERE id=sid AND version=sv;
 IF NOT public.hooklight_detail_editable(cid) OR k.approved_schedule_hash IS DISTINCT FROM s.content_hash
  OR NOT EXISTS(SELECT 1 FROM public.campaign_recipient_controls WHERE campaign_id=cid AND enabled)
  OR EXISTS(SELECT 1 FROM public.campaign_recipient_controls r JOIN public.participants p ON p.id=r.participant_id
     WHERE r.campaign_id=cid AND r.enabled AND (NOT r.confirmed OR NOT p.consent))
  OR EXISTS(SELECT 1 FROM public.campaign_emails e LEFT JOIN LATERAL
    (SELECT id,captured_at FROM public.campaign_email_revisions WHERE email_id=e.id ORDER BY number DESC LIMIT 1) rev ON true
    LEFT JOIN LATERAL (SELECT decision,revision_id FROM public.campaign_revision_reviews WHERE email_id=e.id ORDER BY number DESC LIMIT 1) review ON true
    WHERE e.campaign_id=cid AND e.origin='explicit' AND (rev.id IS NULL OR review.decision IS DISTINCT FROM 'approved' OR review.revision_id IS DISTINCT FROM rev.id
      OR (c.content_review_required_at IS NOT NULL AND rev.captured_at<c.content_review_required_at)))
  OR (NOT active_required AND c.activation_approved_at IS NULL AND (s.document->>'allowed_start_date')::date<
        (clock_timestamp() AT TIME ZONE 'America/Argentina/Buenos_Aires')::date+7)
  OR (active_required AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_activations WHERE campaign_id=cid AND schedule_version=sv))
 THEN RAISE EXCEPTION 'Contenido, destinatarios, programación o fecha requieren aprobación vigente' USING ERRCODE='23514'; END IF;
END $$;
REVOKE ALL ON FUNCTION hooklight_campaign_already_sent(TEXT,UUID,UUID),hooklight_validate_detail_intention(TEXT,UUID,UUID,TIMESTAMPTZ,JSONB),
 hooklight_validate_detail_schedule(TEXT,UUID,INTEGER),hooklight_detail_activation_gate(TEXT,UUID,INTEGER,BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_campaign_already_sent(TEXT,UUID,UUID),hooklight_validate_detail_intention(TEXT,UUID,UUID,TIMESTAMPTZ,JSONB),
 hooklight_validate_detail_schedule(TEXT,UUID,INTEGER),hooklight_detail_activation_gate(TEXT,UUID,INTEGER,BOOLEAN) TO hooklight_rls_runtime;

-- Keep shared intake and renewal rosters separate from campaign-local identity versions.
CREATE OR REPLACE FUNCTION public.hooklight_sync_intake_recipients() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
DECLARE item JSONB; kind TEXT;
BEGIN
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
END $$;

-- Keep shared intake and renewal rosters separate from campaign-local identity versions.
CREATE OR REPLACE FUNCTION public.hooklight_renewal_source(oid uuid) RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
DECLARE a public.organization_authorizations%ROWTYPE; o JSONB; p JSONB;
BEGIN
 SELECT to_jsonb(t) INTO o FROM public.organizations t JOIN public.organization_classifications m ON m.organization_id=t.id
 WHERE t.id=oid AND NOT m.archived AND m.deleted_at IS NULL AND m.purged_at IS NULL;
 IF o IS NULL THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 SELECT * INTO a FROM public.organization_authorizations WHERE organization_id=oid AND authorization_confirmed ORDER BY created_at DESC,id DESC LIMIT 1;
 IF NOT FOUND THEN RAISE EXCEPTION 'Previous signed authorization required' USING ERRCODE='P0002'; END IF;
 SELECT payload INTO p FROM public.intake_submissions WHERE organization_id=oid AND id=a.id;
 RETURN jsonb_build_object('organization',o,'sites',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.is_default DESC,s.name,s.id) FROM public.organization_sites s WHERE s.organization_id=oid),'[]'::jsonb),'authorization',to_jsonb(a),'payload',COALESCE(p,'{}'::jsonb),
 'participants',COALESCE((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id) FROM public.participants r WHERE r.organization_id=oid AND r.consent AND r.is_active AND r.campaign_scope_id IS NULL),'[]'::jsonb),
 'systems',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.id) FROM public.company_systems s WHERE s.organization_id=oid AND s.is_active AND s.approval_status<>'rejected'),'[]'::jsonb));
END $$;

-- Pending new content does not prevent editorial saves in an already-running campaign.
-- Each activation and each dispatch still rechecks the full human gate.
CREATE OR REPLACE FUNCTION public.hooklight_all_campaign_emails_approved() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public', 'pg_temp'
    AS $$
BEGIN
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
END $$;
