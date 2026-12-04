-- 090 · Campañas de Partner: el admin del partner aprueba correos y lanza en las empresas de su cartera.
--
-- Decisión de Martina (16/11). Mapeo de roles, solo para empresas de la cartera del partner:
--   aprobador (aprobar correos, activar = lanzar)         -> partner_admin
--   gestor de campañas (armar la tanda, calendario y
--   controles de la campaña)                             -> partner_admin o partner_manager
--   platform_admin, analyst y cualquier otro rol         -> nunca
-- No se modifica hooklight_operator_can_access: también decide las lecturas del operativo, y
-- abrirla le daría al partner Guard, Verify y Academy de sus clientes. Solo se abren los cinco
-- candados de campaña, copiados sin cambios de la 074/075 salvo la llamada al control.

BEGIN;

CREATE FUNCTION public.hooklight_partner_campaign_authority(actor uuid, target uuid, roles text[])
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT actor IS NOT NULL AND target IS NOT NULL
     AND public.hooklight_client_visible(target)
     AND EXISTS (
       SELECT 1 FROM public.app_users u
         JOIN public.organization_memberships m ON m.user_id = u.id AND m.is_active
         JOIN public.partner_clients c ON c.partner_organization_id = m.organization_id
        WHERE u.id = actor AND u.is_active
          AND c.operational_organization_id = target
          AND c.onboarding_status <> 'suspended'
          AND public.hooklight_client_visible(c.partner_organization_id)
          AND ((m.role = 'partner_admin' AND roles && ARRAY['approver', 'campaign_manager'])
            OR (m.role = 'partner_manager' AND 'campaign_manager' = ANY (roles))))
$$;

CREATE FUNCTION public.hooklight_campaign_actor_allowed(actor uuid, target uuid, roles text[])
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT public.hooklight_operator_can_access(actor, target, roles)
      OR public.hooklight_partner_campaign_authority(actor, target, roles)
$$;

REVOKE ALL ON FUNCTION public.hooklight_partner_campaign_authority(uuid, uuid, text[]),
  public.hooklight_campaign_actor_allowed(uuid, uuid, text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_partner_campaign_authority(uuid, uuid, text[]),
  public.hooklight_campaign_actor_allowed(uuid, uuid, text[]) TO hooklight_rls_runtime;

-- Aviso a Hooklight cuando un partner lanza una campaña (distinto de campaign_started, que llega al empezar a enviar).
ALTER TABLE public.operator_notifications DROP CONSTRAINT operator_notifications_kind_check;
ALTER TABLE public.operator_notifications ADD CONSTRAINT operator_notifications_kind_check
  CHECK (kind IN ('request_received', 'campaign_started', 'campaign_completed', 'partner_request_approved', 'partner_campaign_launched'));

-- Candados de campaña (copias fieles de la 075 y, la activación, de la 074).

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
  IF current_user='hooklight_rls_runtime' AND NOT public.hooklight_campaign_actor_allowed(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid,c.organization_id,ARRAY['platform_admin','campaign_manager']) THEN RAISE EXCEPTION 'Gestor humano requerido' USING ERRCODE='42501'; END IF;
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
    IF NOT public.hooklight_campaign_actor_allowed(NEW.created_by,NEW.organization_id,ARRAY['platform_admin','campaign_manager']) THEN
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
  IF NOT public.hooklight_campaign_actor_allowed(NEW.created_by,NEW.organization_id,ARRAY['platform_admin','campaign_manager']) THEN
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
  IF NOT public.hooklight_campaign_actor_allowed(NEW.reviewed_by,NEW.organization_id,ARRAY['platform_admin','approver']) THEN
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
    OR NOT public.hooklight_campaign_actor_allowed(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid,NEW.organization_id,ARRAY['platform_admin','approver'])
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

COMMIT;
