-- Hooklight - identidad, membresias y aislamiento por organizacion.
-- La aplicacion debe ejecutar, dentro de cada transaccion:
--   SET LOCAL hooklight.organization_id = '<uuid de la organizacion>';
-- Sin ese contexto, las tablas protegidas no devuelven ni aceptan filas.

CREATE TABLE IF NOT EXISTS app_users (
  id UUID PRIMARY KEY,
  oidc_issuer TEXT NOT NULL,
  oidc_subject TEXT,
  email TEXT NOT NULL,
  display_name TEXT,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_login_at TIMESTAMPTZ,
  UNIQUE (oidc_issuer, oidc_subject)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_issuer_email
ON app_users (oidc_issuer, LOWER(email));

CREATE TABLE IF NOT EXISTS organization_memberships (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('platform_admin', 'campaign_manager', 'approver', 'analyst', 'member')),
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (user_id, organization_id)
);

CREATE INDEX IF NOT EXISTS idx_organization_memberships_org_role
ON organization_memberships (organization_id, role)
WHERE is_active = TRUE;

CREATE TABLE IF NOT EXISTS organization_entitlements (
  organization_id UUID PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  email_analysis_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  enabled_at TIMESTAMPTZ,
  enabled_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  commercial_reference TEXT,
  notes TEXT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS security_audit_logs (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  actor_user_id UUID REFERENCES app_users(id) ON DELETE SET NULL,
  actor_email TEXT NOT NULL,
  actor_role TEXT NOT NULL,
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id TEXT,
  details JSONB NOT NULL DEFAULT '{}'::jsonb,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_security_audit_logs_org_time
ON security_audit_logs (organization_id, occurred_at DESC);

REVOKE ALL ON app_users FROM PUBLIC;
REVOKE ALL ON organization_memberships FROM PUBLIC;

CREATE OR REPLACE FUNCTION hooklight_current_organization_id()
RETURNS UUID
LANGUAGE SQL
STABLE
AS $$
  SELECT NULLIF(current_setting('hooklight.organization_id', TRUE), '')::uuid
$$;

-- Las restricciones NOT VALID aceptan los registros historicos que todavia
-- requieren migracion, pero impiden crear nuevos registros sin organizacion.
-- El bloque es repetible: una segunda ejecucion no intenta recrearlas.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'participants_organization_required' AND conrelid = 'participants'::regclass) THEN
    ALTER TABLE participants ADD CONSTRAINT participants_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_organization_required' AND conrelid = 'campaigns'::regclass) THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ai_campaign_drafts_organization_required' AND conrelid = 'ai_campaign_drafts'::regclass) THEN
    ALTER TABLE ai_campaign_drafts ADD CONSTRAINT ai_campaign_drafts_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'email_ai_analyses_organization_required' AND conrelid = 'email_ai_analyses'::regclass) THEN
    ALTER TABLE email_ai_analyses ADD CONSTRAINT email_ai_analyses_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'adaptive_training_recommendations_organization_required' AND conrelid = 'adaptive_training_recommendations'::regclass) THEN
    ALTER TABLE adaptive_training_recommendations ADD CONSTRAINT adaptive_training_recommendations_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'intake_submissions_organization_required' AND conrelid = 'intake_submissions'::regclass) THEN
    ALTER TABLE intake_submissions ADD CONSTRAINT intake_submissions_organization_required CHECK (organization_id IS NOT NULL) NOT VALID;
  END IF;
END
$$;

ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organizations_isolation ON organizations;
CREATE POLICY organizations_isolation ON organizations
  USING (id = hooklight_current_organization_id())
  WITH CHECK (id = hooklight_current_organization_id());

ALTER TABLE organization_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_authorizations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_authorizations_isolation ON organization_authorizations;
CREATE POLICY organization_authorizations_isolation ON organization_authorizations
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE participants ENABLE ROW LEVEL SECURITY;
ALTER TABLE participants FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS participants_isolation ON participants;
CREATE POLICY participants_isolation ON participants
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE campaigns ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaigns FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS campaigns_isolation ON campaigns;
CREATE POLICY campaigns_isolation ON campaigns
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE ai_campaign_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_campaign_drafts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ai_campaign_drafts_isolation ON ai_campaign_drafts;
CREATE POLICY ai_campaign_drafts_isolation ON ai_campaign_drafts
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE email_ai_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE email_ai_analyses FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS email_ai_analyses_isolation ON email_ai_analyses;
CREATE POLICY email_ai_analyses_isolation ON email_ai_analyses
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE adaptive_training_recommendations ENABLE ROW LEVEL SECURITY;
ALTER TABLE adaptive_training_recommendations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS adaptive_training_recommendations_isolation ON adaptive_training_recommendations;
CREATE POLICY adaptive_training_recommendations_isolation ON adaptive_training_recommendations
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE individual_detail_access_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE individual_detail_access_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS individual_detail_access_logs_isolation ON individual_detail_access_logs;
CREATE POLICY individual_detail_access_logs_isolation ON individual_detail_access_logs
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE company_systems ENABLE ROW LEVEL SECURITY;
ALTER TABLE company_systems FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS company_systems_isolation ON company_systems;
CREATE POLICY company_systems_isolation ON company_systems
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE intake_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE intake_submissions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS intake_submissions_isolation ON intake_submissions;
CREATE POLICY intake_submissions_isolation ON intake_submissions
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE security_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE security_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS security_audit_logs_isolation ON security_audit_logs;
CREATE POLICY security_audit_logs_isolation ON security_audit_logs
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE organization_entitlements ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_entitlements FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_entitlements_isolation ON organization_entitlements;
CREATE POLICY organization_entitlements_isolation ON organization_entitlements
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS events_isolation ON events;
CREATE POLICY events_isolation ON events
  USING (
    EXISTS (
      SELECT 1 FROM campaigns
      WHERE campaigns.id = events.campaign_id
        AND campaigns.organization_id = hooklight_current_organization_id()
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM campaigns
      WHERE campaigns.id = events.campaign_id
        AND campaigns.organization_id = hooklight_current_organization_id()
    )
  );

ALTER TABLE approval_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE approval_actions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS approval_actions_isolation ON approval_actions;
CREATE POLICY approval_actions_isolation ON approval_actions
  USING (
    EXISTS (
      SELECT 1 FROM company_systems
      WHERE company_systems.id = approval_actions.company_system_id
        AND company_systems.organization_id = hooklight_current_organization_id()
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM company_systems
      WHERE company_systems.id = approval_actions.company_system_id
        AND company_systems.organization_id = hooklight_current_organization_id()
    )
  );

ALTER TABLE approval_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE approval_tokens FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS approval_tokens_isolation ON approval_tokens;
CREATE POLICY approval_tokens_isolation ON approval_tokens
  USING (
    EXISTS (
      SELECT 1 FROM company_systems
      WHERE company_systems.id = approval_tokens.company_system_id
        AND company_systems.organization_id = hooklight_current_organization_id()
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM company_systems
      WHERE company_systems.id = approval_tokens.company_system_id
        AND company_systems.organization_id = hooklight_current_organization_id()
    )
  );
