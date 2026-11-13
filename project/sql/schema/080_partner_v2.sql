BEGIN;

-- Partner identities take precedence over legacy operational memberships.
CREATE OR REPLACE FUNCTION public.hooklight_platform_role(actor uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT CASE
   WHEN u.platform_role='platform_admin' OR EXISTS(
     SELECT 1 FROM public.organization_memberships m
     WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin'
   ) THEN 'platform_admin'
   WHEN EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.user_id=u.id
     AND m.role IN ('partner_admin','partner_manager','partner_analyst')) THEN NULL
   ELSE u.platform_role
 END
 FROM public.app_users u WHERE u.id=actor AND u.is_active AND u.platform_operator_active
 AND NOT EXISTS(SELECT 1 FROM public.platform_operator_removals r WHERE r.user_id=u.id)
$$;

CREATE FUNCTION public.hooklight_partner_portfolios()
RETURNS TABLE(id uuid, name text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT o.id,o.name FROM public.organizations o
 WHERE public.hooklight_client_visible(o.id,false)
 AND current_setting('hooklight.token_kind',true)='user'
 AND (
   (public.hooklight_read_authority(NULL,'platform_admin') AND (
     EXISTS(SELECT 1 FROM public.entitlement_subscribers s WHERE s.organization_id=o.id AND s.kind='partner')
     OR EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=o.id
       AND m.is_active AND m.role IN ('partner_admin','partner_manager','partner_analyst'))
     OR EXISTS(SELECT 1 FROM public.partner_clients c WHERE c.partner_organization_id=o.id)
   ))
   OR (o.id=public.hooklight_current_organization_id() AND EXISTS(
     SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
     WHERE m.user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
     AND m.organization_id=o.id AND m.is_active AND u.is_active
     AND m.role IN ('partner_admin','partner_manager','partner_analyst')
   ))
 ) ORDER BY o.name,o.id
$$;

CREATE FUNCTION public.hooklight_partner_client_scope(target uuid)
RETURNS TABLE(organization_id uuid, plan text, subscription_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT c.operational_organization_id,p.name,s.id
 FROM public.partner_clients c
 JOIN public.hooklight_partner_portfolios() pfolio ON pfolio.id=c.partner_organization_id
 LEFT JOIN public.entitlement_subscribers s ON s.organization_id=c.operational_organization_id
 LEFT JOIN public.entitlement_plans p ON p.code=s.plan_code
 WHERE c.id=target AND c.partner_organization_id=public.hooklight_current_organization_id()
 AND public.hooklight_client_visible(c.operational_organization_id,false)
$$;



-- Requests contain scheduling preferences only. The existing review queue and
-- review history are shared, without admitting a roster or granting execution.
CREATE TABLE public.partner_campaign_requests (
 id uuid PRIMARY KEY REFERENCES public.institutional_requests(id) ON DELETE RESTRICT,
 partner_organization_id uuid NOT NULL,
 client_id uuid NOT NULL,
 FOREIGN KEY (partner_organization_id,client_id)
   REFERENCES public.partner_clients(partner_organization_id,id) ON DELETE CASCADE
);
ALTER TABLE public.partner_campaign_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_campaign_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY partner_campaign_requests_read ON public.partner_campaign_requests FOR SELECT
 USING (partner_organization_id=public.hooklight_current_organization_id());
GRANT SELECT ON public.partner_campaign_requests TO hooklight_rls_runtime;

CREATE FUNCTION public.hooklight_partner_requests()
RETURNS TABLE(id uuid, client_id uuid, state text, title text, created_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT r.id,l.client_id,r.state,r.payload->>'campaign_title',r.created_at
 FROM public.partner_campaign_requests l JOIN public.institutional_requests r ON r.id=l.id
 JOIN public.hooklight_partner_portfolios() p ON p.id=l.partner_organization_id
 WHERE l.partner_organization_id=public.hooklight_current_organization_id()
 AND (public.hooklight_read_authority(NULL,'platform_admin') OR EXISTS(
   SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=l.partner_organization_id
   AND m.user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
   AND m.is_active AND m.role IN ('partner_admin','partner_manager')
 ))
 ORDER BY r.created_at DESC,r.id
$$;

CREATE FUNCTION public.hooklight_submit_partner_request(target uuid, request_id uuid,
  title text, start_day date, end_day date, objective text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE portfolio uuid:=public.hooklight_current_organization_id();
DECLARE client public.partner_clients%ROWTYPE;
DECLARE operational_id uuid;
DECLARE body jsonb;
DECLARE digest text;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.hooklight_partner_portfolios() p WHERE p.id=portfolio)
 OR NOT EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=portfolio
   AND m.user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
   AND m.is_active AND m.role IN ('partner_admin','partner_manager'))
 OR public.hooklight_read_authority(NULL,'platform_admin') THEN
   RAISE EXCEPTION 'Partner management permission required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO client FROM public.partner_clients c
 WHERE c.partner_organization_id=portfolio AND c.id=target;
 SELECT s.organization_id INTO operational_id FROM public.hooklight_partner_client_scope(target) s;
 IF NOT FOUND THEN RAISE EXCEPTION 'Client unavailable' USING ERRCODE='P0002'; END IF;
 IF start_day IS NULL OR end_day IS NULL OR start_day>end_day
 OR length(trim(title)) NOT BETWEEN 3 AND 120 OR length(objective)>1000 THEN
   RAISE EXCEPTION 'Invalid request' USING ERRCODE='23514';
 END IF;
 body:=jsonb_build_object('_partner_campaign',true,'organization_name',coalesce(client.trade_name,client.legal_name),
   'campaign_title',trim(title),'allowed_start_date',start_day,'allowed_end_date',end_day,'campaign_goal',objective);
 digest:=encode(sha256(convert_to(body::text,'UTF8')),'hex');
 PERFORM pg_advisory_xact_lock(hashtextextended('request:'||request_id::text,0));
 IF EXISTS(SELECT 1 FROM public.institutional_requests r WHERE r.id=request_id) THEN
   IF NOT EXISTS(SELECT 1 FROM public.institutional_requests r JOIN public.partner_campaign_requests l ON l.id=r.id
     WHERE r.id=request_id AND r.payload_hash=digest AND l.client_id=target AND l.partner_organization_id=portfolio
     AND r.organization_id=operational_id) THEN
     RAISE EXCEPTION 'Conflicting request' USING ERRCODE='40001';
   END IF;
   RETURN request_id;
 END IF;
 IF start_day < CURRENT_DATE OR NOT EXISTS(
   SELECT 1 FROM public.partner_client_authorizations a
   WHERE a.partner_organization_id=portfolio AND a.client_id=target AND a.product_code='simulator'
   AND a.status='approved' AND a.valid_from<=start_day AND a.valid_until>=end_day
 ) THEN RAISE EXCEPTION 'Authorization required' USING ERRCODE='23514'; END IF;
 INSERT INTO public.institutional_requests(id, payload_hash, payload, organization_id)
 VALUES(request_id,digest,body,operational_id);
 INSERT INTO public.partner_campaign_requests VALUES(request_id,portfolio,target);
 INSERT INTO public.partner_audit_logs(id,partner_organization_id,actor_user_id,actor_email,actor_role,
   action,resource_type,resource_id,details)
 SELECT gen_random_uuid(),portfolio,u.id,u.email,m.role,'partner.campaign.requested','partner_client',target,'{}'::jsonb
 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
 WHERE u.id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid AND m.organization_id=portfolio;
 RETURN request_id;
END
$$;

-- Keep inbox notifications and the existing approval history, but prevent these
-- requests from entering the institutional admission/roster workflow.
CREATE FUNCTION public.hooklight_partner_request_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF OLD.payload ? '_partner_campaign' AND NEW.state='linked' AND OLD.state<>'linked' THEN
   RAISE EXCEPTION 'Partner requests already have a client' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END
$$;
CREATE TRIGGER partner_request_guard BEFORE UPDATE ON public.institutional_requests
 FOR EACH ROW EXECUTE FUNCTION public.hooklight_partner_request_guard();

REVOKE ALL ON FUNCTION public.hooklight_partner_portfolios(),public.hooklight_partner_client_scope(uuid),
 public.hooklight_partner_requests(),
 public.hooklight_submit_partner_request(uuid,uuid,text,date,date,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_partner_portfolios(),public.hooklight_partner_client_scope(uuid),
 public.hooklight_partner_requests(),
 public.hooklight_submit_partner_request(uuid,uuid,text,date,date,text) TO hooklight_rls_runtime;
COMMIT;
