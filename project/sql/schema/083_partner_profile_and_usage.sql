BEGIN;
CREATE FUNCTION public.hooklight_valid_cuit(value text)
RETURNS boolean LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog AS $$
 SELECT CASE WHEN value ~ '^30[0-9]{9}$' THEN
   right(value,1)::integer = (11 - (
     SELECT sum(substr(value,i,1)::integer * (ARRAY[5,4,3,2,7,6,5,4,3,2])[i])
     FROM generate_series(1,10) AS i
   )::integer % 11) % 11
 ELSE false END
$$;
ALTER TABLE public.organizations ADD COLUMN cuit text
 CHECK (public.hooklight_valid_cuit(cuit)), ADD CONSTRAINT organizations_cuit_unique UNIQUE(cuit);
GRANT UPDATE(cuit) ON public.organizations TO hooklight_rls_runtime;

-- Only synthetic organizations with the defense catalog's known IDs.
UPDATE public.organizations o SET cuit=demo.cuit
FROM (VALUES
 ('997d9a9b-3399-5954-acb4-f11d3b224941'::uuid,'30987543015'),
 ('fceb116f-7f28-54b5-9319-b054e66b2181'::uuid,'30987543023'),
 ('93aaa2ee-3474-53bc-8fc6-d5fff2073de5'::uuid,'30987543031'),
 ('bc42eb0c-2ce9-5cf3-af4f-00dc48d8211e'::uuid,'30987543511'),
 ('539d4a3f-5d72-57c0-adde-c02fefaa3adb'::uuid,'30987543058'),
 ('dc5bb8b0-f6fd-5313-a346-d3c388f4cd84'::uuid,'30987543066'),
 ('1139e6ed-0462-53c8-8f44-8a1b9ec4421c'::uuid,'30987543074'),
 ('bd6db824-49dc-5ff5-abd4-ca2de5b609ca'::uuid,'30987543082'),
 ('15e6ccd9-49d3-5e21-8b17-ac73f06fed6c'::uuid,'30987543090'),
 ('7622bc6b-89dd-5dd8-9d28-b392579ac9a3'::uuid,'30987543104'),
 ('418b3635-3be6-51b3-9205-3b401c7a414c'::uuid,'30987543112')
) AS demo(id,cuit)
WHERE o.id=demo.id
  AND o.cuit IS NULL;

CREATE TABLE public.partner_portfolio_profiles (
 organization_id uuid PRIMARY KEY REFERENCES public.organizations(id) ON DELETE CASCADE,
 details jsonb NOT NULL CHECK (jsonb_typeof(details)='object'),
 updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.partner_portfolio_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_portfolio_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY partner_profile_scope ON public.partner_portfolio_profiles FOR SELECT TO hooklight_rls_runtime
 USING (organization_id=public.hooklight_current_organization_id()
   AND organization_id IN (SELECT id FROM public.hooklight_partner_portfolios()));
CREATE POLICY partner_profile_insert ON public.partner_portfolio_profiles FOR INSERT TO hooklight_rls_runtime
 WITH CHECK (organization_id=public.hooklight_current_organization_id() AND EXISTS(
 SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=partner_portfolio_profiles.organization_id
   AND m.user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid AND m.role='partner_admin' AND m.is_active));
CREATE POLICY partner_profile_update ON public.partner_portfolio_profiles FOR UPDATE TO hooklight_rls_runtime
 USING (organization_id=public.hooklight_current_organization_id() AND EXISTS(
 SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=partner_portfolio_profiles.organization_id
   AND m.user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid AND m.role='partner_admin' AND m.is_active));
GRANT SELECT,INSERT,UPDATE ON public.partner_portfolio_profiles TO hooklight_rls_runtime;
COMMIT;
