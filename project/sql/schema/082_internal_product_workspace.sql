BEGIN;

-- Reuse the platform organization excluded by the client-visibility rules in 075.
INSERT INTO organizations(id,name,industry,country)
VALUES ('5241b34f-8cf7-5b66-8066-86ea741e0280','Hooklight','Ciberseguridad','Argentina')
ON CONFLICT (id) DO NOTHING;

CREATE FUNCTION public.hooklight_internal_product_organization(actor uuid) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT id FROM public.organizations
 WHERE id='5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid
 AND public.hooklight_platform_role(actor) IN ('platform_admin','campaign_manager','approver','analyst')
$$;
REVOKE ALL ON FUNCTION public.hooklight_internal_product_organization(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_internal_product_organization(uuid) TO hooklight_rls_runtime;

ALTER TABLE campaigns ADD CONSTRAINT campaigns_exclude_internal_workspace
 CHECK (organization_id IS DISTINCT FROM '5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid) NOT VALID;
ALTER TABLE participants ADD CONSTRAINT participants_exclude_internal_workspace
 CHECK (organization_id IS DISTINCT FROM '5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid) NOT VALID;

CREATE TABLE internal_verify_consultations (
 id uuid PRIMARY KEY,
 organization_id uuid NOT NULL REFERENCES organizations(id),
 user_id uuid NOT NULL REFERENCES app_users(id),
 content_hash text NOT NULL,
 risk_level text NOT NULL,
 risk_score integer NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
 signal_codes jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK (organization_id='5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid)
);
CREATE INDEX internal_verify_consultations_by_user ON internal_verify_consultations(user_id,created_at DESC);
ALTER TABLE internal_verify_consultations ENABLE ROW LEVEL SECURITY;
ALTER TABLE internal_verify_consultations FORCE ROW LEVEL SECURITY;
CREATE POLICY internal_verify_identity ON internal_verify_consultations TO hooklight_rls_runtime
 USING (organization_id=hooklight_current_organization_id()
    AND user_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
    AND organization_id=hooklight_internal_product_organization(user_id));
REVOKE ALL ON internal_verify_consultations FROM PUBLIC;
GRANT SELECT,INSERT ON internal_verify_consultations TO hooklight_rls_runtime;

CREATE TABLE team_support_activity (
 id uuid PRIMARY KEY,
 organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 actor_id uuid NOT NULL REFERENCES app_users(id),
 actor_role text NOT NULL CHECK (actor_role IN ('platform_admin','campaign_manager','approver','analyst')),
 product text NOT NULL CHECK (product IN ('Guard','Verify','Academy')),
 metadata jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE team_support_activity ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_support_activity FORCE ROW LEVEL SECURITY;
CREATE POLICY support_activity_insert ON team_support_activity FOR INSERT TO hooklight_rls_runtime
 WITH CHECK (organization_id=hooklight_current_organization_id()
   AND actor_id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
   AND hooklight_client_visible(organization_id)
   AND hooklight_operator_can_access(actor_id,organization_id,ARRAY[actor_role]));
REVOKE ALL ON team_support_activity FROM PUBLIC;
GRANT INSERT ON team_support_activity TO hooklight_rls_runtime;

CREATE POLICY internal_guard_authority ON email_ai_analyses AS RESTRICTIVE TO hooklight_rls_runtime
 USING (organization_id IS DISTINCT FROM '5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid OR
   (organization_id=hooklight_internal_product_organization(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid)
    AND analyzed_by=NULLIF(current_setting('hooklight.actor_user_id',true),'')));
CREATE POLICY internal_academy_authority ON academy_organization_progress AS RESTRICTIVE TO hooklight_rls_runtime
 USING (organization_id IS DISTINCT FROM '5241b34f-8cf7-5b66-8066-86ea741e0280'::uuid OR
   organization_id=hooklight_internal_product_organization(NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid));

COMMIT;
