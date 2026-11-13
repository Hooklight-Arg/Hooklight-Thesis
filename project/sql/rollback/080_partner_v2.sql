BEGIN;
-- A pre-080 application cannot interpret submitted Partner requests. Preserve
-- their review evidence and refuse schema downgrade once any has been received.
DO $$
BEGIN
 IF EXISTS(SELECT 1 FROM public.institutional_requests WHERE payload ? '_partner_campaign') THEN
   RAISE EXCEPTION 'Rollback 080 requires resolving the retention of existing Partner requests first';
 END IF;
END $$;
DROP TRIGGER partner_request_guard ON public.institutional_requests;
DROP FUNCTION public.hooklight_partner_request_guard();
DROP FUNCTION public.hooklight_submit_partner_request(uuid,uuid,text,date,date,text);
DROP FUNCTION public.hooklight_partner_requests();
DROP TABLE public.partner_campaign_requests;

DROP FUNCTION public.hooklight_partner_client_scope(uuid);
DROP FUNCTION public.hooklight_partner_portfolios();
CREATE OR REPLACE FUNCTION public.hooklight_platform_role(actor uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT CASE WHEN u.platform_role='platform_admin' OR EXISTS(SELECT 1 FROM public.organization_memberships m
 WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') THEN 'platform_admin' ELSE u.platform_role END
 FROM public.app_users u WHERE u.id=actor AND u.is_active AND u.platform_operator_active
 AND NOT EXISTS(SELECT 1 FROM public.platform_operator_removals r WHERE r.user_id=u.id)
$$;
COMMIT;
