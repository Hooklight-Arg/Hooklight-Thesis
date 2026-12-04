-- F2: tenant memberships follow the same boundary as other sensitive tables.
-- Identity resolution and administration use the existing privileged connection;
-- tenant queries use hooklight_rls_runtime with transaction-local context.
BEGIN;
ALTER TABLE public.organization_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_memberships FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS memberships_tenant ON public.organization_memberships;
DROP POLICY IF EXISTS memberships_admin_read ON public.organization_memberships;
CREATE POLICY memberships_tenant ON public.organization_memberships
  USING (organization_id = (SELECT public.hooklight_current_organization_id()))
  WITH CHECK (organization_id = (SELECT public.hooklight_current_organization_id()));
CREATE POLICY memberships_admin_read ON public.organization_memberships
  FOR SELECT TO hooklight_rls_runtime
  USING ((SELECT public.hooklight_global_read_allowed()));
COMMIT;
