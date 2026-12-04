-- 075 candidate: run only on the restored QA database until approved.
BEGIN;
SELECT pg_advisory_xact_lock(hashtextextended('platform-operator-administration',0));
ALTER TABLE app_users ADD COLUMN platform_role text CHECK(platform_role IN ('platform_admin','campaign_manager','approver','analyst'));
ALTER TABLE app_users ADD COLUMN platform_operator_active boolean NOT NULL DEFAULT true;
ALTER TABLE app_users ADD COLUMN operator_scope_restricted boolean NOT NULL DEFAULT false;
CREATE TABLE operator_scopes(user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,PRIMARY KEY(user_id,organization_id));
REVOKE ALL ON operator_scopes FROM PUBLIC,hooklight_rls_runtime,hooklight_system_data_reader;
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM organization_memberships m WHERE m.is_active AND m.role IN ('campaign_manager','approver','analyst')
 AND NOT EXISTS(SELECT 1 FROM organization_memberships a WHERE a.user_id=m.user_id AND a.is_active AND a.role='platform_admin')
 GROUP BY m.user_id HAVING count(DISTINCT m.role)>1) THEN
 RAISE EXCEPTION 'Conflicting legacy operator roles: explicit review required; migration aborted'; END IF;
END $$;
WITH legacy AS (SELECT user_id,
 coalesce(max(role) FILTER(WHERE is_active AND role='platform_admin'),max(role) FILTER(WHERE is_active),max(role)) AS role,
 bool_or(is_active) AS active FROM organization_memberships WHERE role IN ('platform_admin','campaign_manager','approver','analyst') GROUP BY user_id)
UPDATE app_users u SET platform_role=l.role,platform_operator_active=l.active,
 operator_scope_restricted=l.role<>'platform_admin' FROM legacy l WHERE u.id=l.user_id;
INSERT INTO operator_scopes SELECT DISTINCT m.user_id,m.organization_id FROM organization_memberships m JOIN app_users u ON u.id=m.user_id
 WHERE m.is_active AND m.role IN ('campaign_manager','approver','analyst') AND u.operator_scope_restricted
 AND m.organization_id<>'5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid;
-- The legacy memberships, including ALL platform_admin rows, are untouched.
CREATE FUNCTION hooklight_platform_role(actor uuid) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
 SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT CASE WHEN u.platform_role='platform_admin' OR EXISTS(SELECT 1 FROM public.organization_memberships m
 WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') THEN 'platform_admin' ELSE u.platform_role END
 FROM public.app_users u WHERE u.id=actor AND u.is_active AND u.platform_operator_active
 AND NOT EXISTS(SELECT 1 FROM public.platform_operator_removals r WHERE r.user_id=u.id)
$$;
CREATE FUNCTION hooklight_client_visible(target uuid,include_inactive boolean DEFAULT false) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
 SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT target<>'5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid AND EXISTS(SELECT 1 FROM public.organizations o
 LEFT JOIN public.organization_classifications m ON m.organization_id=o.id WHERE o.id=target
 AND m.purged_at IS NULL AND (include_inactive OR (NOT COALESCE(m.archived,false) AND m.deleted_at IS NULL)))
$$;
CREATE FUNCTION hooklight_operator_can_access(actor uuid,target uuid,roles text[]) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
 SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT target<>'5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid AND EXISTS(SELECT 1 FROM public.app_users u
 WHERE u.id=actor AND public.hooklight_platform_role(u.id)=ANY(roles)
 AND (public.hooklight_platform_role(u.id)='platform_admin' OR NOT u.operator_scope_restricted
 OR EXISTS(SELECT 1 FROM public.operator_scopes s WHERE s.user_id=u.id AND s.organization_id=target)))
$$;
REVOKE ALL ON FUNCTION hooklight_platform_role(uuid),hooklight_client_visible(uuid,boolean),hooklight_operator_can_access(uuid,uuid,text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_platform_role(uuid),hooklight_client_visible(uuid,boolean),hooklight_operator_can_access(uuid,uuid,text[]) TO hooklight_rls_runtime;
CREATE OR REPLACE FUNCTION hooklight_read_authority(target_organization uuid,requested_role text) RETURNS boolean
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT CASE WHEN target_organization IS NULL THEN requested_role='platform_admin' AND public.hooklight_platform_role(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid)='platform_admin'
 ELSE public.hooklight_operator_can_access(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid,target_organization,ARRAY[requested_role]) END
$$;
CREATE FUNCTION hooklight_operator_organizations(requesting_user_id uuid,include_inactive boolean) RETURNS TABLE(organization_id uuid,organization_name text)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT o.id,o.name FROM public.organizations o WHERE public.hooklight_client_visible(o.id,include_inactive) AND
 (public.hooklight_operator_can_access(requesting_user_id,o.id,ARRAY['platform_admin','campaign_manager','approver','analyst'])
 OR (public.hooklight_platform_role(requesting_user_id) IS NULL AND EXISTS(SELECT 1 FROM public.app_users u
 JOIN public.organization_memberships m ON m.user_id=u.id WHERE u.id=requesting_user_id AND u.is_active AND m.is_active
 AND m.organization_id=o.id AND m.role IN ('member','partner_admin','partner_manager','partner_analyst')))) ORDER BY o.name,o.id
$$;
REVOKE ALL ON FUNCTION hooklight_operator_organizations(uuid,boolean) FROM PUBLIC,hooklight_rls_runtime;
CREATE OR REPLACE FUNCTION hooklight_operator_organizations(requesting_user_id uuid) RETURNS TABLE(organization_id uuid,organization_name text)
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT * FROM public.hooklight_operator_organizations(requesting_user_id,false)
$$;

CREATE OR REPLACE FUNCTION public.hooklight_organization_directory(requesting_user_id uuid)
 RETURNS TABLE(organization_id uuid, organization_name text, classification text, source text, archived boolean, version integer, alerts jsonb)
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
 SELECT o.organization_id,o.organization_name,COALESCE(m.classification,'unclassified'),
   COALESCE(m.source,'legacy_unclassified'),COALESCE(m.archived,FALSE),COALESCE(m.version,1),
   COALESCE((SELECT jsonb_agg(jsonb_build_object('campaign_id',r.campaign_id,
      'state',r.state,'campaign_status',c.status) ORDER BY r.campaign_id)
     FROM public.live_test_runs r JOIN public.campaigns c ON c.id=r.campaign_id AND c.organization_id=r.organization_id
     WHERE r.organization_id=o.organization_id AND (
       r.state IN ('armed','reserved','accepted_unconfirmed','failed_or_uncertain') OR c.is_active OR c.status='running')),'[]'::jsonb)
 FROM public.hooklight_operator_organizations(requesting_user_id,true) o
 LEFT JOIN public.organization_classifications m ON m.organization_id=o.organization_id
 WHERE EXISTS(SELECT 1 FROM public.app_users WHERE id=requesting_user_id AND is_active)
$function$
;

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
  IF current_user='hooklight_rls_runtime' AND NOT public.hooklight_operator_can_access(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid,c.organization_id,ARRAY['platform_admin','campaign_manager']) THEN RAISE EXCEPTION 'Gestor humano requerido' USING ERRCODE='42501'; END IF;
 END IF;
 IF TG_TABLE_NAME='campaign_recipient_controls' THEN
  IF NOT public.hooklight_recipient_in_authorization(c.organization_id,NEW.participant_id,c.authorization_id)
   OR NOT EXISTS(SELECT 1 FROM public.participants p WHERE p.id=NEW.participant_id
      AND (p.campaign_scope_id IS NULL OR p.campaign_scope_id=cid)) THEN
   RAISE EXCEPTION 'Destinatario fuera de autorización' USING ERRCODE='23514'; END IF;
  UPDATE public.campaign_operator_controls SET approved_schedule_hash=NULL WHERE campaign_id=cid;
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF; RETURN NEW;
END $function$
;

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
    IF NOT public.hooklight_operator_can_access(NEW.created_by,NEW.organization_id,ARRAY['platform_admin','campaign_manager']) THEN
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
END $function$
;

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
  IF NOT public.hooklight_operator_can_access(NEW.created_by,NEW.organization_id,ARRAY['platform_admin','campaign_manager']) THEN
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
END $function$
;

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
  IF NOT public.hooklight_operator_can_access(NEW.reviewed_by,NEW.organization_id,ARRAY['platform_admin','approver']) THEN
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
END $function$
;

CREATE OR REPLACE FUNCTION public.hooklight_read_authority_for_renewal(actor uuid)
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
 SELECT public.hooklight_platform_role(actor)='platform_admin'
$function$
;

CREATE OR REPLACE FUNCTION public.hooklight_update_organization_classification(requesting_user_id uuid, target_organization uuid, expected_version integer, target_classification text, target_archived boolean, review_reason text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public', 'pg_temp'
AS $function$
DECLARE previous public.organization_classifications%ROWTYPE;
DECLARE current_value public.organization_classifications%ROWTYPE;
BEGIN
  IF target_organization IS DISTINCT FROM public.hooklight_current_organization_id()
     OR requesting_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE)
     OR NOT (public.hooklight_platform_role(requesting_user_id)='platform_admin') THEN
    RAISE EXCEPTION 'Classification authority denied' USING ERRCODE='42501';
  END IF;
  IF review_reason IS NULL OR length(trim(review_reason)) < 10 OR length(review_reason)>1000
     OR target_classification IS NULL OR target_classification NOT IN ('operational','demo','qa','live_test','unclassified')
     OR target_archived IS NULL OR expected_version IS NULL THEN
    RAISE EXCEPTION 'Invalid classification request' USING ERRCODE='22023';
  END IF;
  SELECT * INTO previous FROM public.organization_classifications WHERE organization_id=target_organization FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
  IF previous.version<>expected_version THEN RAISE EXCEPTION 'Classification changed; reload' USING ERRCODE='40001'; END IF;
  UPDATE public.organization_classifications SET classification=target_classification,archived=target_archived,
    source='admin_review',reason=trim(review_reason),updated_by=requesting_user_id,updated_at=NOW(),version=version+1
    WHERE organization_id=target_organization RETURNING * INTO current_value;
  INSERT INTO public.organization_classification_history(organization_id,actor_user_id,previous_value,new_value,reason)
    VALUES(target_organization,requesting_user_id,to_jsonb(previous),to_jsonb(current_value),current_value.reason);
  RETURN to_jsonb(current_value);
END $function$
;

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
  SELECT DISTINCT nid,u.id,lower(u.email) FROM public.app_users u WHERE public.hooklight_platform_role(u.id)='platform_admin';
 END IF;
 RETURN NEW;
END $function$
;

CREATE OR REPLACE FUNCTION public.hooklight_partner_initialize_local_password(actor uuid, target_user uuid, new_hash text)
 RETURNS boolean
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE ready BOOLEAN;
BEGIN
  IF (NOT EXISTS(SELECT 1 FROM organization_memberships WHERE user_id=actor AND organization_id=hooklight_current_organization_id()
    AND is_active AND role IN ('partner_admin'))
    AND NOT coalesce(public.hooklight_platform_role(actor)='platform_admin',false)
    ) OR NOT EXISTS(SELECT 1 FROM partner_team_members WHERE partner_organization_id=hooklight_current_organization_id() AND app_user_id=target_user)
  THEN RAISE EXCEPTION 'Partner administrator permission required' USING ERRCODE='42501'; END IF;
  SELECT local_password_hash IS NOT NULL INTO ready FROM app_users WHERE id=target_user AND oidc_issuer='hooklight-local' FOR UPDATE;
  IF ready IS NULL THEN RETURN FALSE; END IF;
  IF new_hash IS NOT NULL THEN
    IF ready THEN RAISE EXCEPTION 'Existing credentials cannot be replaced by Partner' USING ERRCODE='22023'; END IF;
    IF new_hash NOT LIKE 'scrypt$%' THEN RAISE EXCEPTION 'Invalid password hash' USING ERRCODE='22023'; END IF;
    UPDATE app_users SET local_password_hash=new_hash,local_password_changed_at=NOW() WHERE id=target_user;
    ready := TRUE;
  END IF;
  RETURN ready;
END $function$
;

CREATE OR REPLACE FUNCTION public.hooklight_partner_provision_member(requesting_user_id uuid, invited_user_id uuid, invited_membership_id uuid, invited_email text, invited_display_name text, invited_issuer text, invited_role text, invited_active boolean)
 RETURNS uuid
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
  context_organization_id UUID := hooklight_current_organization_id();
  resolved_user_id UUID;
  existing_role TEXT;
  provisioned_user_id UUID;
BEGIN
  IF context_organization_id IS NULL THEN
    RAISE EXCEPTION 'Partner organization context is required' USING ERRCODE = '42501';
  END IF;
  IF invited_role NOT IN ('partner_admin', 'partner_manager', 'partner_analyst') THEN
    RAISE EXCEPTION 'Partner role is invalid' USING ERRCODE = '22023';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM organization_memberships membership
    WHERE membership.user_id = requesting_user_id
      AND membership.organization_id = context_organization_id
      AND membership.role IN ('partner_admin')
      AND membership.is_active = TRUE
  ) AND NOT EXISTS (SELECT 1 FROM organization_memberships WHERE user_id=requesting_user_id AND is_active AND role='platform_admin') THEN
    RAISE EXCEPTION 'Partner administrator permission is required' USING ERRCODE = '42501';
  END IF;

  SELECT id INTO resolved_user_id
  FROM app_users
  WHERE oidc_issuer = invited_issuer AND LOWER(email) = LOWER(invited_email)
  ORDER BY created_at
  LIMIT 1
  FOR UPDATE;

  IF resolved_user_id IS NULL THEN
    resolved_user_id := invited_user_id;
    INSERT INTO app_users (id, oidc_issuer, oidc_subject, email, display_name, is_active)
    VALUES (resolved_user_id, invited_issuer, NULL, LOWER(invited_email), invited_display_name, TRUE);

  END IF;

  SELECT role INTO existing_role
  FROM organization_memberships
  WHERE user_id = resolved_user_id AND organization_id = context_organization_id
  FOR UPDATE;
  IF FOUND AND existing_role NOT IN ('partner_admin', 'partner_manager', 'partner_analyst') THEN
    RAISE EXCEPTION 'Partner team cannot modify this membership' USING ERRCODE = '42501';
  END IF;

  INSERT INTO organization_memberships (id, user_id, organization_id, role, is_active)
  VALUES (invited_membership_id, resolved_user_id, context_organization_id, invited_role, invited_active)
  ON CONFLICT (user_id, organization_id) DO UPDATE SET
    role = EXCLUDED.role, is_active = EXCLUDED.is_active, updated_at = NOW()
  WHERE organization_memberships.role IN ('partner_admin', 'partner_manager', 'partner_analyst')
  RETURNING user_id INTO provisioned_user_id;
  IF provisioned_user_id IS NULL THEN
    RAISE EXCEPTION 'Partner team cannot modify this membership' USING ERRCODE = '42501';
  END IF;

  RETURN resolved_user_id;
END
$function$
;

CREATE OR REPLACE FUNCTION public.hooklight_delete_organization(actor uuid, target uuid, expected_name text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public'
AS $function$
DECLARE org public.organizations%ROWTYPE;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_global_read_allowed() THEN
  RAISE EXCEPTION 'Permanent deletion authority denied' USING ERRCODE='42501'; END IF;
 SELECT * INTO org FROM public.organizations WHERE id=target FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 IF org.name IS DISTINCT FROM expected_name THEN RAISE EXCEPTION 'Organization changed' USING ERRCODE='40001'; END IF;
 IF target='5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid OR NOT EXISTS(SELECT 1 FROM app_users u WHERE public.hooklight_platform_role(u.id)='platform_admin') THEN
  RAISE EXCEPTION 'Platform administration organization cannot be deleted' USING ERRCODE='22023'; END IF;
 PERFORM u.id FROM public.app_users u WHERE u.id=actor AND public.hooklight_platform_role(u.id)='platform_admin' FOR SHARE;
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
END $function$
;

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
 allowed text[] := ARRAY['platform_role','platform_operator_active','operator_scope_restricted','organization_id','user_id','email','display_name','role','is_active','status','decision','plan','plan_code',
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
  WHEN TG_TABLE_NAME IN ('app_users','organization_memberships','partner_team_members','platform_operator_removals','operator_scopes') THEN 'users'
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
END $function$
;
CREATE TRIGGER platform_capture_operation AFTER INSERT OR UPDATE OR DELETE ON operator_scopes FOR EACH ROW EXECUTE FUNCTION hooklight_capture_operation();
-- Database guard is shared by direct commands and HTTP, serialized with administrative writes.
CREATE FUNCTION hooklight_keep_platform_admin() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended('platform-operator-administration',0));
 IF OLD.is_active AND OLD.platform_operator_active AND (OLD.platform_role='platform_admin' OR EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.user_id=OLD.id AND m.is_active AND m.role='platform_admin'))
 AND (TG_OP='DELETE' OR NOT NEW.is_active OR NOT NEW.platform_operator_active OR NEW.platform_role IS DISTINCT FROM OLD.platform_role) THEN
 IF NOT EXISTS(SELECT 1 FROM public.app_users u WHERE u.id<>OLD.id AND public.hooklight_platform_role(u.id)='platform_admin') THEN
 RAISE EXCEPTION 'Debe quedar al menos un Administrador activo' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
END $$;
REVOKE ALL ON FUNCTION hooklight_keep_platform_admin() FROM PUBLIC;
CREATE TRIGGER keep_platform_admin BEFORE UPDATE OF platform_role,platform_operator_active,is_active OR DELETE ON app_users FOR EACH ROW EXECUTE FUNCTION hooklight_keep_platform_admin();
-- Preserve effective INSERT/UPDATE privileges on all old identity columns, excluding the new authority columns.
REVOKE INSERT,UPDATE ON app_users FROM hooklight_rls_runtime;
GRANT INSERT("id","oidc_issuer","oidc_subject","email","display_name","is_active","created_at","last_login_at","local_password_hash","local_password_changed_at"),UPDATE("id","oidc_issuer","oidc_subject","email","display_name","is_active","created_at","last_login_at","local_password_hash","local_password_changed_at") ON app_users TO hooklight_rls_runtime;
GRANT EXECUTE ON FUNCTION hooklight_client_visible(uuid,boolean),hooklight_platform_role(uuid) TO hooklight_system_data_reader;
CREATE OR REPLACE VIEW hooklight_data.organizations WITH(security_barrier=true) AS  SELECT (o.id)::text AS id,
    o.name AS nombre,
    o.industry AS sector,
    o.province AS provincia,
        CASE
            WHEN (cl.deleted_at IS NOT NULL) THEN 'trash'::text
            WHEN cl.archived THEN 'archived'::text
            ELSE 'current'::text
        END AS estado,
    COALESCE(r.state, 'pending'::text) AS revision,
    o.created_at AS fecha,
    ( SELECT count(*) AS count
           FROM campaigns c
          WHERE (c.organization_id = o.id)) AS campanas,
    ( SELECT count(*) AS count
           FROM participants p
          WHERE (p.organization_id = o.id)) AS destinatarios
   FROM ((organizations o
     LEFT JOIN organization_classifications cl ON ((cl.organization_id = o.id)))
     LEFT JOIN organization_reviews r ON ((r.organization_id = o.id)))
  WHERE public.hooklight_client_visible(o.id,true);
CREATE OR REPLACE VIEW hooklight_data.users WITH(security_barrier=true) AS  SELECT (u.id)::text AS id,
    ('Usuario '::text || "left"((u.id)::text, 8)) AS nombre,
        CASE
            WHEN u.is_active THEN 'active'::text
            ELSE 'inactive'::text
        END AS estado,
    u.created_at AS fecha,
    COALESCE(public.hooklight_platform_role(u.id),( SELECT string_agg(DISTINCT m.role, ', '::text ORDER BY m.role) AS string_agg
           FROM organization_memberships m
          WHERE ((m.user_id = u.id) AND m.is_active)), 'Sin membresía activa'::text) AS roles
   FROM app_users u;
COMMIT;
