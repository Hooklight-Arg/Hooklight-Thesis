BEGIN;
CREATE OR REPLACE FUNCTION public.hooklight_platform_role(actor uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT CASE
   WHEN u.platform_role='platform_admin' OR EXISTS(
     SELECT 1 FROM public.organization_memberships m
     WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin'
   ) THEN 'platform_admin'
   WHEN EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.user_id=u.id
     AND m.is_active AND m.role IN ('partner_admin','partner_manager','partner_analyst')) THEN NULL
   -- 075 copied legacy campaign-manager memberships into operator scopes.
   -- A suspended Partner cannot regain those grants through Simulator.
   WHEN u.platform_role='campaign_manager' AND u.operator_scope_restricted
     AND EXISTS(SELECT 1 FROM public.operator_scopes s WHERE s.user_id=u.id)
     AND NOT EXISTS (
       SELECT 1 FROM public.operator_scopes s WHERE s.user_id=u.id AND NOT EXISTS (
         SELECT 1 FROM public.organization_memberships m
         JOIN public.partner_clients c ON c.partner_organization_id=m.organization_id
         JOIN public.organization_memberships legacy ON legacy.user_id=m.user_id
           AND legacy.organization_id=s.organization_id AND legacy.role='campaign_manager'
         WHERE m.user_id=u.id AND m.role IN ('partner_admin','partner_manager','partner_analyst')
         AND c.operational_organization_id=s.organization_id
       )
     ) THEN NULL
   ELSE u.platform_role
 END
 FROM public.app_users u WHERE u.id=actor AND u.is_active AND u.platform_operator_active
 AND NOT EXISTS(SELECT 1 FROM public.platform_operator_removals r WHERE r.user_id=u.id)
$$;
COMMIT;
