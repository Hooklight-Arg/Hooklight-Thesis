-- B08: append-only execution intent. No backfill, agenda, claims or transport.
CREATE UNIQUE INDEX IF NOT EXISTS review_execution_identity ON campaign_revision_reviews
  (organization_id,campaign_id,email_id,id,revision_id,revision_hash,set_id,set_version,set_hash);
CREATE TABLE IF NOT EXISTS campaign_execution_selections (
  id UUID NOT NULL,
  version INTEGER NOT NULL CHECK(version>=2),
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('selected','not_selected')),
  content_hash TEXT NOT NULL CHECK(content_hash ~ '^[a-f0-9]{64}$'),
  document JSONB NOT NULL,
  excluded_email_ids JSONB NOT NULL CHECK(jsonb_typeof(excluded_email_ids)='array'),
  authority JSONB NOT NULL CHECK(jsonb_typeof(authority)='object'),
  created_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(id,version),
  UNIQUE(campaign_id,version),
  UNIQUE(organization_id,campaign_id,id,version),
  FOREIGN KEY(organization_id,campaign_id) REFERENCES campaigns(organization_id,id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_execution_items (
  selection_id UUID NOT NULL,
  selection_version INTEGER NOT NULL,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL,
  position INTEGER NOT NULL CHECK(position>0),
  revision_id UUID NOT NULL,
  revision_hash TEXT NOT NULL,
  approval_id UUID NOT NULL,
  set_id UUID NOT NULL,
  set_version INTEGER NOT NULL,
  set_hash TEXT NOT NULL,
  document JSONB NOT NULL,
  PRIMARY KEY(selection_id,selection_version,email_id),
  UNIQUE(selection_id,selection_version,position),
  FOREIGN KEY(organization_id,campaign_id,selection_id,selection_version)
    REFERENCES campaign_execution_selections(organization_id,campaign_id,id,version) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,revision_id,revision_hash)
    REFERENCES campaign_email_revisions(organization_id,campaign_id,email_id,id,content_hash) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,approval_id,revision_id,revision_hash,set_id,set_version,set_hash)
    REFERENCES campaign_revision_reviews(organization_id,campaign_id,email_id,id,revision_id,revision_hash,set_id,set_version,set_hash) ON DELETE RESTRICT,
  FOREIGN KEY(organization_id,campaign_id,email_id,set_id,set_version,set_hash)
    REFERENCES campaign_email_recipient_sets(organization_id,campaign_id,email_id,id,version,content_hash) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS campaign_selection_requests (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  command TEXT NOT NULL CHECK(command IN ('select_execution','deselect_execution')),
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK(request_hash ~ '^[a-f0-9]{64}$'),
  selection_id UUID NOT NULL,
  selection_version INTEGER NOT NULL,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(organization_id,campaign_id,command,idempotency_key),
  FOREIGN KEY(organization_id,campaign_id,selection_id,selection_version)
    REFERENCES campaign_execution_selections(organization_id,campaign_id,id,version) ON DELETE RESTRICT
);
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_execution_selections','campaign_execution_items','campaign_selection_requests'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
    EXECUTE format('DROP POLICY IF EXISTS selection_read ON %I',t);
    EXECUTE format('DROP POLICY IF EXISTS selection_insert ON %I',t);
    EXECUTE format('CREATE POLICY selection_read ON %I FOR SELECT USING (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('CREATE POLICY selection_insert ON %I FOR INSERT WITH CHECK (organization_id=hooklight_current_organization_id())',t);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
    EXECUTE format('GRANT SELECT,INSERT ON %I TO hooklight_rls_runtime',t);
    EXECUTE format('DROP TRIGGER IF EXISTS selection_immutable ON %I',t);
    EXECUTE format('CREATE TRIGGER selection_immutable BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable()',t);
  END LOOP;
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
        AND execution_mode='local_safe' AND results_closed_at IS NULL)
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
DO $$ DECLARE t TEXT; BEGIN
  FOREACH t IN ARRAY ARRAY['campaign_execution_selections','campaign_execution_items','campaign_selection_requests'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS execution_scope ON %I',t);
    EXECUTE format('CREATE TRIGGER execution_scope BEFORE INSERT ON %I FOR EACH ROW EXECUTE FUNCTION hooklight_execution_selection_scope()',t);
  END LOOP;
END $$;
CREATE OR REPLACE FUNCTION hooklight_execution_selection_complete() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE actual JSONB; excluded JSONB;
BEGIN
  SELECT jsonb_agg(document ORDER BY position) INTO actual FROM public.campaign_execution_items WHERE selection_id=NEW.id AND selection_version=NEW.version;
  SELECT COALESCE(jsonb_agg(id::text ORDER BY id),'[]'::jsonb) INTO excluded FROM public.campaign_emails e WHERE campaign_id=NEW.campaign_id
    AND (NEW.state='not_selected' OR NOT EXISTS(SELECT 1 FROM public.campaign_execution_items i
      WHERE i.selection_id=NEW.id AND i.selection_version=NEW.version AND i.email_id=e.id));
  IF actual IS DISTINCT FROM NEW.document->'items' OR excluded IS DISTINCT FROM NEW.excluded_email_ids THEN
    RAISE EXCEPTION 'Manifiesto incompleto o exclusiones incoherentes.' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS execution_complete ON campaign_execution_selections;
CREATE CONSTRAINT TRIGGER execution_complete AFTER INSERT ON campaign_execution_selections
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_execution_selection_complete();
