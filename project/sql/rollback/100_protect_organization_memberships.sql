BEGIN;
DROP POLICY IF EXISTS memberships_admin_read ON public.organization_memberships;
DROP POLICY IF EXISTS memberships_tenant ON public.organization_memberships;
ALTER TABLE public.organization_memberships NO FORCE ROW LEVEL SECURITY;
ALTER TABLE public.organization_memberships DISABLE ROW LEVEL SECURITY;
COMMIT;
