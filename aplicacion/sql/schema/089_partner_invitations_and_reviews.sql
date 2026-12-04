-- B2: invitaciones con enlace privado y revision de solicitudes por el partner.
-- Circuito LOCAL (el mismo de institutional_requests). El partner opera solo
-- dentro de su cartera: invitaciones propias y renovaciones de sus clientes.
BEGIN;

-- 1. Invitaciones: el borrador de la 087 pasa a tener enlace de un solo uso.
ALTER TABLE public.company_invitation_drafts
  ADD COLUMN token_hash text UNIQUE CHECK (token_hash ~ '^[a-f0-9]{64}$'),
  ADD COLUMN expires_at timestamptz,
  ADD COLUMN sent_at timestamptz,
  ADD COLUMN emailed boolean NOT NULL DEFAULT false,
  ADD COLUMN revoked_at timestamptz,
  ADD COLUMN request_id uuid UNIQUE REFERENCES public.institutional_requests(id) ON DELETE RESTRICT,
  ADD COLUMN organization_id uuid REFERENCES public.organizations(id) ON DELETE RESTRICT,
  ADD CONSTRAINT company_invitation_token_expiry CHECK ((token_hash IS NULL) = (expires_at IS NULL));

-- Hooklight ve tambien las invitaciones de los partners (solo lectura; el filtro
-- «Origen» de la interfaz las oculta por defecto).
CREATE POLICY company_invitation_drafts_admin_read ON public.company_invitation_drafts FOR SELECT
  USING (current_setting('hooklight.token_kind', true) = 'user'
         AND public.hooklight_read_authority(NULL, 'platform_admin'));

-- Quien emitio la invitacion sigue habilitado: admin de Hooklight (sin cartera)
-- o admin/gestor activo de la cartera.
CREATE FUNCTION public.hooklight_invitation_issuer_active(issuer uuid, portfolio uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id = u.id
    WHERE u.id = issuer AND u.is_active AND m.is_active
      AND ((portfolio IS NULL AND m.role = 'platform_admin')
           OR (portfolio IS NOT NULL AND m.organization_id = portfolio
               AND m.role IN ('partner_admin', 'partner_manager')))
  )
$$;

CREATE FUNCTION public.hooklight_invitation_mark_sent(invitation uuid, was_emailed boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE d public.company_invitation_drafts%ROWTYPE;
BEGIN
  SELECT * INTO d FROM public.company_invitation_drafts WHERE id = invitation FOR UPDATE;
  IF NOT FOUND OR NOT public.hooklight_can_manage_invitation_drafts(d.portfolio_id) THEN
    RAISE EXCEPTION 'Invitation denied' USING ERRCODE = '42501';
  END IF;
  UPDATE public.company_invitation_drafts SET sent_at = clock_timestamp(), emailed = was_emailed WHERE id = d.id;
END $$;

CREATE FUNCTION public.hooklight_invitation_reissue(invitation uuid, digest text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE d public.company_invitation_drafts%ROWTYPE;
BEGIN
  SELECT * INTO d FROM public.company_invitation_drafts WHERE id = invitation FOR UPDATE;
  IF NOT FOUND OR NOT public.hooklight_can_manage_invitation_drafts(d.portfolio_id)
     OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
    RAISE EXCEPTION 'Invitation denied' USING ERRCODE = '42501';
  END IF;
  IF d.request_id IS NOT NULL OR d.revoked_at IS NOT NULL THEN
    RAISE EXCEPTION 'Invitation closed' USING ERRCODE = '40001';
  END IF;
  UPDATE public.company_invitation_drafts
     SET token_hash = digest, expires_at = clock_timestamp() + interval '7 days', sent_at = NULL, emailed = false
   WHERE id = d.id RETURNING * INTO d;
  RETURN jsonb_build_object('id', d.id, 'expires_at', d.expires_at);
END $$;

CREATE FUNCTION public.hooklight_invitation_revoke(invitation uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE d public.company_invitation_drafts%ROWTYPE;
BEGIN
  SELECT * INTO d FROM public.company_invitation_drafts WHERE id = invitation FOR UPDATE;
  IF NOT FOUND OR NOT public.hooklight_can_manage_invitation_drafts(d.portfolio_id) THEN
    RAISE EXCEPTION 'Invitation denied' USING ERRCODE = '42501';
  END IF;
  IF d.request_id IS NOT NULL THEN RAISE EXCEPTION 'Invitation already used' USING ERRCODE = '40001'; END IF;
  UPDATE public.company_invitation_drafts SET revoked_at = COALESCE(revoked_at, clock_timestamp()) WHERE id = d.id;
END $$;

-- Lectura publica del enlace (solo dentro del circuito LOCAL del formulario).
CREATE FUNCTION public.hooklight_load_company_invitation(digest text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE d public.company_invitation_drafts%ROWTYPE; partner_name text;
BEGIN
  IF current_setting('hooklight.command', true) IS DISTINCT FROM 'receive_fictional_request' THEN
    RAISE EXCEPTION 'Invalid command' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO d FROM public.company_invitation_drafts
   WHERE token_hash = digest AND revoked_at IS NULL AND expires_at > clock_timestamp();
  IF NOT FOUND OR NOT public.hooklight_invitation_issuer_active(d.created_by, d.portfolio_id) THEN
    RAISE EXCEPTION 'Invitation unavailable or expired' USING ERRCODE = 'P0002';
  END IF;
  IF d.portfolio_id IS NOT NULL THEN
    SELECT COALESCE(NULLIF(p.details->>'legal_name', ''), o.name) INTO partner_name
      FROM public.organizations o LEFT JOIN public.partner_portfolio_profiles p ON p.organization_id = o.id
     WHERE o.id = d.portfolio_id;
  END IF;
  RETURN jsonb_build_object('id', d.id, 'portfolio_id', d.portfolio_id, 'partner_name', partner_name,
    'company_name', d.company_name, 'contact_email', d.contact_email, 'request_id', d.request_id);
END $$;

-- Ata la solicitud recibida a su invitacion (un solo uso, reintento idempotente).
CREATE FUNCTION public.hooklight_bind_company_invitation(digest text, rid uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE d public.company_invitation_drafts%ROWTYPE; r public.institutional_requests%ROWTYPE;
BEGIN
  PERFORM public.hooklight_load_company_invitation(digest);
  SELECT * INTO d FROM public.company_invitation_drafts WHERE token_hash = digest FOR UPDATE;
  SELECT * INTO r FROM public.institutional_requests WHERE id = rid;
  IF NOT FOUND OR (r.payload->'_invitation'->>'id')::uuid IS DISTINCT FROM d.id THEN
    RAISE EXCEPTION 'Invitation mismatch' USING ERRCODE = '42501';
  END IF;
  IF d.request_id IS NOT NULL AND d.request_id <> rid THEN
    RAISE EXCEPTION 'Invitation already used' USING ERRCODE = '40001';
  END IF;
  UPDATE public.company_invitation_drafts SET request_id = rid WHERE id = d.id;
END $$;

-- 2. Renovaciones: fecha de envio y emisor partner.
-- Sin reescribir filas viejas (las de empresas archivadas son de solo lectura):
-- los enlaces anteriores quedan con created_at nulo y se lee expires_at - 7 dias.
ALTER TABLE public.authorization_renewal_links
  ADD COLUMN created_at timestamptz,
  ADD COLUMN sent_at timestamptz,
  ADD COLUMN emailed boolean;
ALTER TABLE public.authorization_renewal_links
  ALTER COLUMN created_at SET DEFAULT now(), ALTER COLUMN emailed SET DEFAULT false;

-- Un enlace sigue valido si su emisor sigue habilitado: admin de Hooklight, o
-- admin/gestor activo de una cartera que tiene a esa empresa como cliente.
CREATE FUNCTION public.hooklight_renewal_issuer_active(issuer uuid, oid uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT public.hooklight_read_authority_for_renewal(issuer) OR EXISTS (
    SELECT 1 FROM public.app_users u
      JOIN public.organization_memberships m ON m.user_id = u.id
      JOIN public.partner_clients c ON c.partner_organization_id = m.organization_id
     WHERE u.id = issuer AND u.is_active AND m.is_active
       AND m.role IN ('partner_admin', 'partner_manager')
       AND c.operational_organization_id = oid
  )
$$;

-- Corrige B3: los enlaces emitidos por un partner (088) no se podian abrir.
CREATE OR REPLACE FUNCTION public.hooklight_load_renewal_link(digest text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE;
BEGIN
  IF current_setting('hooklight.command', true) IS DISTINCT FROM 'receive_fictional_request' THEN
    RAISE EXCEPTION 'Invalid command' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO l FROM public.authorization_renewal_links WHERE token_hash = digest AND expires_at > clock_timestamp();
  IF NOT FOUND OR NOT public.hooklight_renewal_issuer_active(l.created_by, l.organization_id) THEN
    RAISE EXCEPTION 'Renewal unavailable or expired' USING ERRCODE = 'P0002';
  END IF;
  RETURN l.source || jsonb_build_object('request_id', l.request_id);
END $$;

CREATE FUNCTION public.hooklight_mark_renewal_link_sent(digest text, was_emailed boolean)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE public.authorization_renewal_links SET sent_at = clock_timestamp(), emailed = was_emailed
   WHERE token_hash = digest AND created_by::text = current_setting('hooklight.actor_user_id', true);
  IF NOT FOUND THEN RAISE EXCEPTION 'Renewal link denied' USING ERRCODE = '42501'; END IF;
END $$;

-- 3. Alcance del partner sobre solicitudes.
CREATE FUNCTION public.hooklight_partner_writer_portfolio()
RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT p.id FROM public.hooklight_partner_portfolios() p
   WHERE p.id = public.hooklight_current_organization_id()
     AND current_setting('hooklight.token_kind', true) = 'user'
     AND EXISTS (
       SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id = m.user_id
        WHERE m.organization_id = p.id AND m.is_active AND u.is_active
          AND m.user_id = NULLIF(current_setting('hooklight.actor_user_id', true), '')::uuid
          AND m.role IN ('partner_admin', 'partner_manager'))
   LIMIT 1
$$;

-- De donde viene una solicitud: invitacion de una cartera o renovacion de un cliente.
CREATE FUNCTION public.hooklight_partner_request_source(rid uuid)
RETURNS TABLE(kind text, portfolio uuid, invitation uuid, organization uuid, client uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT 'company', d.portfolio_id, d.id, NULL::uuid, NULL::uuid
    FROM public.company_invitation_drafts d WHERE d.request_id = rid AND d.portfolio_id IS NOT NULL
  UNION ALL
  SELECT 'renewal', c.partner_organization_id, NULL::uuid, l.organization_id, c.id
    FROM public.authorization_renewal_links l
    JOIN public.partner_clients c ON c.operational_organization_id = l.organization_id
   WHERE l.request_id = rid
$$;

CREATE FUNCTION public.hooklight_partner_intake_requests()
RETURNS TABLE(id uuid, kind text, name text, label text, state text, version integer, created_at timestamptz,
              contact_name text, contact_email text, organization_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT i.id, s.kind, i.payload->>'organization_name',
         COALESCE(i.payload->'_renewal'->>'label', 'Empresa nueva'), i.state, i.version, i.created_at,
         i.payload->>'contact_name', i.payload->>'contact_email', i.organization_id
    FROM public.institutional_requests i
    JOIN LATERAL public.hooklight_partner_request_source(i.id) s ON true
   WHERE s.portfolio = public.hooklight_partner_writer_portfolio()
   ORDER BY i.created_at DESC, i.id DESC
$$;

CREATE FUNCTION public.hooklight_partner_intake_request(rid uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE r public.institutional_requests%ROWTYPE; s record;
BEGIN
  SELECT * INTO s FROM public.hooklight_partner_request_source(rid) x
   WHERE x.portfolio = public.hooklight_partner_writer_portfolio() LIMIT 1;
  IF NOT FOUND THEN RAISE EXCEPTION 'Request unavailable' USING ERRCODE = 'P0002'; END IF;
  SELECT * INTO r FROM public.institutional_requests WHERE id = rid;
  RETURN jsonb_build_object('id', r.id, 'kind', s.kind, 'state', r.state, 'version', r.version,
    'created_at', r.created_at, 'organization_id', r.organization_id, 'payload', r.payload - 'organization_logo',
    'decisions', COALESCE((SELECT jsonb_agg(jsonb_build_object('decision', x.decision, 'notes', x.notes, 'created_at', x.created_at)
                                            ORDER BY x.created_at, x.id)
                             FROM public.institutional_request_decisions x WHERE x.request_id = rid), '[]'::jsonb));
END $$;

-- 4. Alta de una renovacion aprobada (copia fiel de la parte de alta de
-- hooklight_review_renewal, sin el requisito de administrador de Hooklight,
-- que ya valida hooklight_partner_review_request).
CREATE FUNCTION public.hooklight_admit_renewal(actor uuid, rid uuid, decision_key uuid, digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE; p jsonb; item jsonb; pid uuid; sid uuid; ids uuid[] := '{}'; sids uuid[] := '{}'; kind text;
BEGIN
  SELECT * INTO l FROM public.authorization_renewal_links WHERE request_id = rid FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Renewal missing' USING ERRCODE = 'P0002'; END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('renewal:' || l.organization_id::text, 0));
  IF public.hooklight_renewal_source(l.organization_id) IS DISTINCT FROM l.source THEN
    RAISE EXCEPTION 'Stale organization; review a fresh renewal' USING ERRCODE = '40001';
  END IF;
  SELECT payload INTO p FROM public.institutional_requests WHERE id = rid;
  IF public.hooklight_campaign_window_end((p->>'allowed_end_date')::date) < clock_timestamp() THEN
    RAISE EXCEPTION 'Renewal window expired' USING ERRCODE = '40001';
  END IF;
  UPDATE public.institutional_requests SET state = 'linked', version = version + 1, organization_id = l.organization_id,
    resolution_actor = actor, resolution_key = decision_key, resolution_hash = digest WHERE id = rid;
  UPDATE public.organizations SET name = p->>'organization_name', industry = p->>'organization_sector', country = p->>'organization_country',
    province = p->>'organization_province', department = p->>'organization_department', corporate_domain = p->>'organization_domain',
    organization_domains = p->'organization_domains', email_setup_type = p->>'email_setup_type', logo_data_url = p->>'organization_logo'
   WHERE id = l.organization_id;
  INSERT INTO public.intake_submissions(id, organization_id, contact_name, contact_role, contact_email, payload, processing_status,
    processed_at, operator_review_status, operator_reviewed_by, operator_reviewed_at)
  VALUES (rid, l.organization_id, p->>'contact_name', p->>'contact_role', p->>'contact_email', p, 'completed', NOW(), 'approved', actor, NOW());
  FOR kind IN SELECT unnest(ARRAY['participants', 'shared_mailboxes']) LOOP
    FOR item IN SELECT value FROM jsonb_array_elements(p->kind) LOOP
      pid := (item->>'participant_id')::uuid;
      IF pid IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.participants WHERE id = pid AND organization_id = l.organization_id) THEN
        RAISE EXCEPTION 'Recipient outside organization' USING ERRCODE = '42501';
      END IF;
      IF pid IS NULL THEN
        pid := gen_random_uuid();
        INSERT INTO public.participants(id, organization_id, intake_submission_id, name, email, consent)
        VALUES (pid, l.organization_id, rid, COALESCE(item->>'label', concat_ws(' ', item->>'first_name', item->>'last_name')), item->>'email', true);
      END IF;
      UPDATE public.participants SET name = COALESCE(item->>'label', concat_ws(' ', item->>'first_name', item->>'last_name')), email = lower(item->>'email'),
        first_name = COALESCE(item->>'first_name', item->>'label'), last_name = item->>'last_name', area = item->>'area',
        role = COALESCE(item->>'role', 'Casilla compartida'), age_range = item->>'age', province = p->>'organization_province',
        department = item->>'location', recipient_type = CASE WHEN kind = 'participants' THEN 'individual' ELSE 'shared_mailbox' END,
        shared_mailbox_label = item->>'label', shared_mailbox_usage_scope = item->>'usage_scope',
        shared_mailbox_estimated_users = (item->>'estimated_users')::int, consent = true, is_active = true
       WHERE id = pid;
      ids := array_append(ids, pid);
      INSERT INTO public.institutional_recipient_authorizations(organization_id, authorization_id, participant_id, source_document)
      VALUES (l.organization_id, rid, pid, item);
    END LOOP;
  END LOOP;
  UPDATE public.participants SET is_active = false, consent = false WHERE organization_id = l.organization_id AND NOT (id = ANY(ids));
  FOR item IN SELECT value FROM jsonb_array_elements(p->'systems') LOOP
    sid := (item->>'system_id')::uuid;
    IF sid IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.company_systems WHERE id = sid AND organization_id = l.organization_id) THEN
      RAISE EXCEPTION 'System outside organization' USING ERRCODE = '42501';
    END IF;
    IF sid IS NULL THEN
      SELECT id INTO sid FROM public.company_systems WHERE organization_id = l.organization_id AND normalized_submitted_name = item->>'normalized_name';
      IF sid IS NULL THEN
        sid := gen_random_uuid();
        INSERT INTO public.company_systems(id, organization_id, submitted_name, normalized_submitted_name, brand_id)
        VALUES (sid, l.organization_id, item->>'name', item->>'normalized_name',
          (SELECT CASE WHEN count(*) = 1 THEN min(id::text)::uuid END FROM
            (SELECT id FROM public.brand_catalog WHERE normalized_name = item->>'normalized_name'
             UNION SELECT brand_id FROM public.brand_aliases WHERE normalized_alias = item->>'normalized_name') matches));
      END IF;
    END IF;
    UPDATE public.company_systems SET submitted_name = item->>'name', sector = item->>'sector', declared_usage = item->>'declared_usage',
      effective_context = item->>'declared_usage', system_visibility = item->>'visibility', approval_status = 'approved',
      approved_by = (SELECT email FROM public.app_users WHERE id = actor), approved_at = NOW(), is_active = true, updated_at = NOW()
     WHERE id = sid;
    sids := array_append(sids, sid);
  END LOOP;
  UPDATE public.company_systems SET is_active = false, approval_status = 'rejected' WHERE organization_id = l.organization_id AND NOT (id = ANY(sids));
  UPDATE public.organization_authorizations SET authorization_confirmed = true WHERE id = rid;
END $$;

-- 5. Revision por el partner: mismas reglas que la del operativo (version,
-- idempotencia, estados), pero autorizada por su cartera y no por admin.
CREATE FUNCTION public.hooklight_partner_review_request(actor uuid, rid uuid, expected integer,
  decision_key uuid, digest text, action text, note text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE writer_portfolio uuid := public.hooklight_partner_writer_portfolio();
        s record; r public.institutional_requests%ROWTYPE; prior public.institutional_request_decisions%ROWTYPE;
        response jsonb; p jsonb; actor_email text; actor_role text;
BEGIN
  IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id', true) OR writer_portfolio IS NULL THEN
    RAISE EXCEPTION 'Partner reviewer required' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO s FROM public.hooklight_partner_request_source(rid) x WHERE x.portfolio = writer_portfolio LIMIT 1;
  IF NOT FOUND THEN RAISE EXCEPTION 'Request outside portfolio' USING ERRCODE = '42501'; END IF;
  SELECT * INTO r FROM public.institutional_requests WHERE id = rid FOR UPDATE;
  SELECT * INTO prior FROM public.institutional_request_decisions WHERE request_id = r.id AND idempotency_key = decision_key;
  IF FOUND THEN
    IF prior.request_hash <> digest OR prior.actor_user_id <> actor THEN RAISE EXCEPTION 'Conflicting decision retry' USING ERRCODE = '40001'; END IF;
    RETURN prior.result;
  END IF;
  IF r.state IN ('linked', 'approved') OR r.version <> expected OR action NOT IN ('approved', 'rejected', 'correction_requested')
     OR decision_key IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
    RAISE EXCEPTION 'Stale request decision' USING ERRCODE = '40001';
  END IF;
  UPDATE public.institutional_requests SET state = action, version = version + 1 WHERE id = r.id;
  response := jsonb_build_object('id', r.id, 'state', action, 'version', r.version + 1, 'kind', s.kind);
  INSERT INTO public.institutional_request_decisions(request_id, actor_user_id, idempotency_key, request_hash, decision, notes, result)
  VALUES (r.id, actor, decision_key, digest, action, COALESCE(note, ''), response);
  SELECT u.email, m.role INTO actor_email, actor_role FROM public.app_users u
    JOIN public.organization_memberships m ON m.user_id = u.id AND m.organization_id = writer_portfolio WHERE u.id = actor;
  IF action = 'approved' AND s.kind = 'renewal' THEN
    PERFORM public.hooklight_admit_renewal(actor, rid, decision_key, digest);
    p := r.payload;
    INSERT INTO public.partner_client_authorizations(id, partner_organization_id, client_id, product_code, authority_name,
      authority_role, authority_email, authorized_scope, status, valid_from, valid_until, recorded_by, institutional_request_id)
    VALUES (rid, writer_portfolio, s.client, 'simulator', p->>'contact_name', p->>'contact_role', p->>'contact_email',
      'simulacion_controlada_de_phishing', 'approved', (p->>'allowed_start_date')::date, (p->>'allowed_end_date')::date, actor, rid);
    INSERT INTO public.operator_notifications(request_id, kind, title)
    VALUES (rid, 'partner_request_approved', 'Partner aprobó la renovación de ' || COALESCE(p->>'organization_name', 'una empresa'))
    ON CONFLICT DO NOTHING;
    response := response || jsonb_build_object('state', 'linked', 'organization_id', s.organization);
  END IF;
  INSERT INTO public.partner_audit_logs(id, partner_organization_id, actor_user_id, actor_email, actor_role, action, resource_type, resource_id, details)
  VALUES (gen_random_uuid(), writer_portfolio, actor, actor_email, actor_role, 'partner.request.' || action, 'institutional_request', rid,
    jsonb_build_object('kind', s.kind, 'organization_name', r.payload->>'organization_name', 'notes', COALESCE(note, '')));
  RETURN response;
END $$;

-- 6. Alta de la empresa invitada, aprobada por el partner: crea la organizacion
-- (misma regla de nombre unico que el operativo) y la suma a la cartera. Los
-- pasos de datos (sistemas, participantes, constancia) los completa la API en
-- la misma transaccion.
CREATE FUNCTION public.hooklight_partner_admit_company(actor uuid, rid uuid, expected integer, resolution uuid, digest text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE writer_portfolio uuid := public.hooklight_partner_writer_portfolio();
        s record; r public.institutional_requests%ROWTYPE; p jsonb; chosen uuid; client uuid := gen_random_uuid();
        people integer; band text; actor_email text; actor_role text;
BEGIN
  IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id', true) OR writer_portfolio IS NULL THEN
    RAISE EXCEPTION 'Partner reviewer required' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO s FROM public.hooklight_partner_request_source(rid) x WHERE x.portfolio = writer_portfolio AND x.kind = 'company' LIMIT 1;
  IF NOT FOUND THEN RAISE EXCEPTION 'Request outside portfolio' USING ERRCODE = '42501'; END IF;
  SELECT * INTO r FROM public.institutional_requests WHERE id = rid FOR UPDATE;
  IF r.state = 'linked' THEN
    IF r.resolution_key <> resolution OR r.resolution_hash <> digest OR r.resolution_actor <> actor THEN
      RAISE EXCEPTION 'Conflicting resolution' USING ERRCODE = '40001';
    END IF;
    RETURN jsonb_build_object('organization_id', r.organization_id, 'authorization_id', r.id, 'replayed', true);
  END IF;
  IF r.state <> 'approved' OR r.version <> expected OR resolution IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
    RAISE EXCEPTION 'Approved current request required' USING ERRCODE = '40001';
  END IF;
  p := r.payload;
  IF public.hooklight_campaign_window_end((p->>'allowed_end_date')::date) < clock_timestamp() THEN
    RAISE EXCEPTION 'Institutional window expired' USING ERRCODE = '40001';
  END IF;
  PERFORM pg_advisory_xact_lock(742394);
  IF EXISTS (SELECT 1 FROM public.organizations WHERE lower(btrim(name)) = lower(btrim(p->>'organization_name'))) THEN
    RAISE EXCEPTION 'Organization name already exists' USING ERRCODE = '23505';
  END IF;
  chosen := gen_random_uuid();
  INSERT INTO public.organizations(id, name, industry, country, province, corporate_domain)
  VALUES (chosen, p->>'organization_name', p->>'organization_sector', p->>'organization_country',
          p->>'organization_province', p->>'organization_domain');
  UPDATE public.institutional_requests SET state = 'linked', version = version + 1, organization_id = chosen,
    resolution_key = resolution, resolution_hash = digest, resolution_actor = actor WHERE id = r.id;
  people := jsonb_array_length(COALESCE(p->'participants', '[]'::jsonb));
  band := CASE WHEN people < 10 THEN 'micro' WHEN people < 50 THEN 'small' WHEN people < 250 THEN 'medium' ELSE 'large' END;
  INSERT INTO public.partner_clients(id, partner_organization_id, legal_name, industry, size_band, contact_name, contact_email,
    contact_phone, onboarding_status, created_by, operational_organization_id)
  VALUES (client, writer_portfolio, p->>'organization_name', p->>'organization_sector', band, p->>'contact_name',
    lower(p->>'contact_email'), p->>'contact_phone', 'active', actor, chosen);
  INSERT INTO public.partner_client_authorizations(id, partner_organization_id, client_id, product_code, authority_name,
    authority_role, authority_email, authorized_scope, status, valid_from, valid_until, recorded_by, institutional_request_id)
  VALUES (rid, writer_portfolio, client, 'simulator', p->>'contact_name', p->>'contact_role', lower(p->>'contact_email'),
    'simulacion_controlada_de_phishing', 'approved', (p->>'allowed_start_date')::date, (p->>'allowed_end_date')::date, actor, rid);
  UPDATE public.company_invitation_drafts SET organization_id = chosen WHERE id = s.invitation;
  INSERT INTO public.operator_notifications(request_id, kind, title)
  VALUES (rid, 'partner_request_approved', 'Partner sumó a ' || (p->>'organization_name') || ' a su cartera')
  ON CONFLICT DO NOTHING;
  SELECT u.email, m.role INTO actor_email, actor_role FROM public.app_users u
    JOIN public.organization_memberships m ON m.user_id = u.id AND m.organization_id = writer_portfolio WHERE u.id = actor;
  INSERT INTO public.partner_audit_logs(id, partner_organization_id, actor_user_id, actor_email, actor_role, action, resource_type, resource_id, details)
  VALUES (gen_random_uuid(), writer_portfolio, actor, actor_email, actor_role, 'partner.client.admitted', 'partner_client', client,
    jsonb_build_object('request_id', rid, 'organization_id', chosen, 'organization_name', p->>'organization_name'));
  -- El partner aprueba la empresa como el operativo: su aprobación confirma también los datos de la
  -- organización (061), con su nombre en el historial. Hooklight la ve en la revisión y puede corregirla.
  UPDATE public.organization_reviews SET state = 'approved', version = version + 1, reviewed_by = actor,
    reviewed_at = clock_timestamp(), reviewed_by_name = actor_email,
    reason = 'Datos confirmados por el partner al aprobar el formulario de su invitación.'
   WHERE organization_id = chosen AND state = 'pending';
  IF FOUND THEN
    INSERT INTO public.organization_review_history(organization_id, version, previous_state, decision, actor_user_id, actor_name, reviewed_at, reason)
    SELECT organization_id, version, 'pending', 'approved', actor, reviewed_by_name, reviewed_at, reason
      FROM public.organization_reviews WHERE organization_id = chosen;
  END IF;
  RETURN jsonb_build_object('organization_id', chosen, 'client_id', client, 'authorization_id', r.id, 'replayed', false);
END $$;

-- 7. Lecturas para la interfaz.
-- Estado de la solicitud de cada invitacion visible para quien consulta.
CREATE FUNCTION public.hooklight_invitation_request_states()
RETURNS TABLE(invitation uuid, state text) LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT d.id, i.state FROM public.company_invitation_drafts d
    JOIN public.institutional_requests i ON i.id = d.request_id
   WHERE public.hooklight_can_manage_invitation_drafts(d.portfolio_id)
      OR (current_setting('hooklight.token_kind', true) = 'user'
          AND public.hooklight_read_authority(NULL, 'platform_admin'))
$$;

-- Ultimo enlace de renovacion de una empresa (para «Formulario enviado el …»).
CREATE FUNCTION public.hooklight_renewal_link_status(oid uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT jsonb_build_object('created_at', COALESCE(l.created_at, l.expires_at - interval '7 days'),
           'sent_at', l.sent_at, 'emailed', COALESCE(l.emailed, false), 'expires_at', l.expires_at,
           'expired', l.expires_at <= clock_timestamp(), 'request_id', l.request_id, 'request_state', i.state)
    FROM public.authorization_renewal_links l
    LEFT JOIN public.institutional_requests i ON i.id = l.request_id
   WHERE l.organization_id = oid
     AND current_setting('hooklight.token_kind', true) = 'user'
     AND (public.hooklight_read_authority(NULL, 'platform_admin')
          OR EXISTS (SELECT 1 FROM public.partner_clients c
                      WHERE c.operational_organization_id = oid
                        AND c.partner_organization_id = public.hooklight_current_organization_id()
                        AND c.partner_organization_id IN (SELECT id FROM public.hooklight_partner_portfolios())))
   ORDER BY COALESCE(l.created_at, l.expires_at - interval '7 days') DESC
   LIMIT 1
$$;

-- 8. Aviso a Hooklight en la campanita.
ALTER TABLE public.operator_notifications DROP CONSTRAINT IF EXISTS operator_notifications_kind_check;
ALTER TABLE public.operator_notifications ADD CONSTRAINT operator_notifications_kind_check
  CHECK (kind IN ('request_received', 'campaign_started', 'campaign_completed', 'partner_request_approved'));

REVOKE ALL ON FUNCTION
  public.hooklight_invitation_issuer_active(uuid, uuid), public.hooklight_invitation_mark_sent(uuid, boolean),
  public.hooklight_invitation_reissue(uuid, text), public.hooklight_invitation_revoke(uuid),
  public.hooklight_load_company_invitation(text), public.hooklight_bind_company_invitation(text, uuid),
  public.hooklight_renewal_issuer_active(uuid, uuid), public.hooklight_mark_renewal_link_sent(text, boolean),
  public.hooklight_partner_writer_portfolio(), public.hooklight_partner_request_source(uuid),
  public.hooklight_partner_intake_requests(), public.hooklight_partner_intake_request(uuid),
  public.hooklight_admit_renewal(uuid, uuid, uuid, text),
  public.hooklight_partner_review_request(uuid, uuid, integer, uuid, text, text, text),
  public.hooklight_partner_admit_company(uuid, uuid, integer, uuid, text),
  public.hooklight_invitation_request_states(), public.hooklight_renewal_link_status(uuid)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
  public.hooklight_invitation_mark_sent(uuid, boolean), public.hooklight_invitation_reissue(uuid, text),
  public.hooklight_invitation_revoke(uuid), public.hooklight_load_company_invitation(text),
  public.hooklight_bind_company_invitation(text, uuid), public.hooklight_mark_renewal_link_sent(text, boolean),
  public.hooklight_partner_intake_requests(), public.hooklight_partner_intake_request(uuid),
  public.hooklight_partner_review_request(uuid, uuid, integer, uuid, text, text, text),
  public.hooklight_partner_admit_company(uuid, uuid, integer, uuid, text),
  public.hooklight_invitation_request_states(), public.hooklight_renewal_link_status(uuid)
TO hooklight_rls_runtime;

COMMIT;
