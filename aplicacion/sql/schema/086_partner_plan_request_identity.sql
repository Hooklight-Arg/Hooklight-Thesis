BEGIN;

DROP FUNCTION public.hooklight_partner_requests();
CREATE FUNCTION public.hooklight_partner_requests()
RETURNS TABLE(id uuid, client_id uuid, state text, title text, created_at timestamptz, request_type text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT r.id,l.client_id,r.state,CASE WHEN r.payload ? '_partner_plan' THEN 'Cambio de plan de '||initcap(r.payload->>'product') ELSE r.payload->>'campaign_title' END,r.created_at,
   CASE WHEN r.payload ? '_partner_plan' THEN 'partner_plan' ELSE 'partner_campaign' END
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
REVOKE ALL ON FUNCTION public.hooklight_partner_requests() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_partner_requests() TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION public.hooklight_submit_partner_plan_change(target uuid, request_id uuid, product text, request text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE portfolio uuid:=public.hooklight_current_organization_id();
DECLARE operational_id uuid;
DECLARE actor uuid:=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid;
DECLARE body jsonb;
DECLARE inserted uuid;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=portfolio
   AND m.user_id=actor AND m.is_active AND m.role IN ('partner_admin','partner_manager'))
 OR product NOT IN ('simulator','guard','verify','academy') OR length(request) NOT BETWEEN 10 AND 1200 THEN
   RAISE EXCEPTION 'Partner plan request denied' USING ERRCODE='42501';
 END IF;
 SELECT s.organization_id INTO STRICT operational_id FROM public.hooklight_partner_client_scope(target) s;
 SELECT jsonb_build_object('_partner_plan',true,'organization_name',coalesce(p.trade_name,p.legal_name),
   'campaign_title','Cambio de plan de '||initcap(product),'product',product,'request',request) INTO STRICT body
 FROM public.partner_clients p WHERE p.id=target AND p.partner_organization_id=portfolio;
 INSERT INTO public.institutional_requests(id,payload_hash,payload,organization_id)
 VALUES(request_id,encode(sha256(convert_to(body::text,'UTF8')),'hex'),body,operational_id)
 ON CONFLICT(id) DO NOTHING RETURNING id INTO inserted;
 IF inserted IS NULL THEN
   IF EXISTS(SELECT 1 FROM public.institutional_requests r JOIN public.partner_campaign_requests l ON l.id=r.id
     WHERE r.id=request_id AND l.partner_organization_id=portfolio AND l.client_id=target
       AND r.payload->>'product'=product AND r.payload->>'request'=request AND r.payload ? '_partner_plan') THEN
     RETURN request_id;
   END IF;
   RAISE EXCEPTION 'Idempotency key reused' USING ERRCODE='23505';
 END IF;
 INSERT INTO public.partner_campaign_requests VALUES(request_id,portfolio,target);
 INSERT INTO public.partner_audit_logs(id,partner_organization_id,actor_user_id,actor_email,actor_role,
   action,resource_type,resource_id,details)
 SELECT gen_random_uuid(),portfolio,u.id,u.email,m.role,'partner.plan_change.requested','partner_client',target,
        jsonb_build_object('request_id',request_id,'product',product)
 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
 WHERE u.id=actor AND m.organization_id=portfolio;
 RETURN request_id;
END $$;
REVOKE ALL ON FUNCTION public.hooklight_submit_partner_plan_change(uuid,uuid,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_submit_partner_plan_change(uuid,uuid,text,text) TO hooklight_rls_runtime;

COMMIT;
