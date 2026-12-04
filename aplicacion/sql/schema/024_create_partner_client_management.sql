-- Hooklight Partner - gestion aislada de clientes, equipo y autorizaciones.
-- Cada registro pertenece a la organizacion partner seleccionada en la sesion.

DO $$
BEGIN
  ALTER TABLE organization_memberships DROP CONSTRAINT IF EXISTS organization_memberships_role_check;
  ALTER TABLE organization_memberships ADD CONSTRAINT organization_memberships_role_check
    CHECK (role IN (
      'platform_admin', 'campaign_manager', 'approver', 'analyst', 'member',
      'partner_admin', 'partner_manager', 'partner_analyst'
    ));
END
$$;

CREATE TABLE IF NOT EXISTS partner_clients (
  id UUID PRIMARY KEY,
  partner_organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  legal_name TEXT NOT NULL,
  trade_name TEXT,
  industry TEXT NOT NULL,
  size_band TEXT NOT NULL CHECK (size_band IN ('micro', 'small', 'medium', 'large')),
  contact_name TEXT NOT NULL,
  contact_email TEXT NOT NULL,
  contact_phone TEXT,
  onboarding_status TEXT NOT NULL DEFAULT 'draft'
    CHECK (onboarding_status IN ('draft', 'contacted', 'collecting', 'authorization_pending', 'ready', 'active', 'suspended')),
  notes TEXT,
  created_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (partner_organization_id, legal_name),
  UNIQUE (id, partner_organization_id)
);

CREATE TABLE IF NOT EXISTS partner_client_products (
  id UUID PRIMARY KEY,
  partner_organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  client_id UUID NOT NULL,
  product_code TEXT NOT NULL CHECK (product_code IN ('simulator', 'verify', 'academy', 'guard')),
  status TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'trial', 'active', 'paused', 'closed')),
  commercial_reference TEXT,
  starts_at TIMESTAMPTZ,
  ends_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (partner_organization_id, client_id, product_code),
  FOREIGN KEY (client_id, partner_organization_id)
    REFERENCES partner_clients(id, partner_organization_id) ON DELETE CASCADE,
  CHECK (ends_at IS NULL OR starts_at IS NULL OR ends_at >= starts_at)
);

CREATE TABLE IF NOT EXISTS partner_client_authorizations (
  id UUID PRIMARY KEY,
  partner_organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  client_id UUID NOT NULL,
  product_code TEXT NOT NULL CHECK (product_code IN ('simulator', 'verify', 'academy', 'guard')),
  authority_name TEXT NOT NULL,
  authority_role TEXT NOT NULL,
  authority_email TEXT NOT NULL,
  authorized_scope TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'revoked', 'expired')),
  valid_from DATE,
  valid_until DATE,
  evidence_reference TEXT,
  recorded_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  FOREIGN KEY (client_id, partner_organization_id)
    REFERENCES partner_clients(id, partner_organization_id) ON DELETE CASCADE,
  CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from),
  CHECK (status <> 'approved' OR (valid_from IS NOT NULL AND valid_until IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS partner_team_members (
  id UUID PRIMARY KEY,
  partner_organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  app_user_id UUID REFERENCES app_users(id) ON DELETE SET NULL,
  email TEXT NOT NULL,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('partner_admin', 'partner_manager', 'partner_analyst')),
  status TEXT NOT NULL DEFAULT 'invited' CHECK (status IN ('invited', 'active', 'suspended')),
  invited_by UUID REFERENCES app_users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (partner_organization_id, email)
);

CREATE TABLE IF NOT EXISTS partner_audit_logs (
  id UUID PRIMARY KEY,
  partner_organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  actor_user_id UUID REFERENCES app_users(id) ON DELETE SET NULL,
  actor_email TEXT NOT NULL,
  actor_role TEXT NOT NULL,
  action TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_id UUID,
  details JSONB NOT NULL DEFAULT '{}'::jsonb,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_partner_clients_status
  ON partner_clients (partner_organization_id, onboarding_status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_partner_products_status
  ON partner_client_products (partner_organization_id, status, product_code);
CREATE INDEX IF NOT EXISTS idx_partner_authorizations_status
  ON partner_client_authorizations (partner_organization_id, status, valid_until);
CREATE INDEX IF NOT EXISTS idx_partner_team_role
  ON partner_team_members (partner_organization_id, status, role);
CREATE INDEX IF NOT EXISTS idx_partner_audit_time
  ON partner_audit_logs (partner_organization_id, occurred_at DESC);

ALTER TABLE partner_clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE partner_clients FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS partner_clients_isolation ON partner_clients;
CREATE POLICY partner_clients_isolation ON partner_clients
  USING (partner_organization_id = hooklight_current_organization_id())
  WITH CHECK (partner_organization_id = hooklight_current_organization_id());

ALTER TABLE partner_client_products ENABLE ROW LEVEL SECURITY;
ALTER TABLE partner_client_products FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS partner_client_products_isolation ON partner_client_products;
CREATE POLICY partner_client_products_isolation ON partner_client_products
  USING (partner_organization_id = hooklight_current_organization_id())
  WITH CHECK (partner_organization_id = hooklight_current_organization_id());

ALTER TABLE partner_client_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE partner_client_authorizations FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS partner_client_authorizations_isolation ON partner_client_authorizations;
CREATE POLICY partner_client_authorizations_isolation ON partner_client_authorizations
  USING (partner_organization_id = hooklight_current_organization_id())
  WITH CHECK (partner_organization_id = hooklight_current_organization_id());

ALTER TABLE partner_team_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE partner_team_members FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS partner_team_members_isolation ON partner_team_members;
CREATE POLICY partner_team_members_isolation ON partner_team_members
  USING (partner_organization_id = hooklight_current_organization_id())
  WITH CHECK (partner_organization_id = hooklight_current_organization_id());

ALTER TABLE partner_audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE partner_audit_logs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS partner_audit_logs_isolation ON partner_audit_logs;
CREATE POLICY partner_audit_logs_isolation ON partner_audit_logs
  USING (partner_organization_id = hooklight_current_organization_id())
  WITH CHECK (partner_organization_id = hooklight_current_organization_id());

GRANT SELECT, INSERT, UPDATE ON partner_clients TO hooklight_rls_runtime;
GRANT SELECT, INSERT, UPDATE ON partner_client_products TO hooklight_rls_runtime;
GRANT SELECT, INSERT, UPDATE ON partner_client_authorizations TO hooklight_rls_runtime;
GRANT SELECT, INSERT, UPDATE ON partner_team_members TO hooklight_rls_runtime;
GRANT SELECT, INSERT ON partner_audit_logs TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_partner_provision_member(
  requesting_user_id UUID,
  invited_user_id UUID,
  invited_membership_id UUID,
  invited_email TEXT,
  invited_display_name TEXT,
  invited_issuer TEXT,
  invited_role TEXT,
  invited_active BOOLEAN
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  context_organization_id UUID := hooklight_current_organization_id();
  resolved_user_id UUID;
BEGIN
  IF context_organization_id IS NULL THEN
    RAISE EXCEPTION 'Partner organization context is required' USING ERRCODE = '42501';
  END IF;
  IF invited_role NOT IN ('partner_admin', 'partner_manager', 'partner_analyst') THEN
    RAISE EXCEPTION 'Partner role is invalid' USING ERRCODE = '22023';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM organization_memberships membership
    WHERE membership.user_id = requesting_user_id
      AND membership.organization_id = context_organization_id
      AND membership.role IN ('platform_admin', 'partner_admin')
      AND membership.is_active = TRUE
  ) THEN
    RAISE EXCEPTION 'Partner administrator permission is required' USING ERRCODE = '42501';
  END IF;

  SELECT id INTO resolved_user_id
  FROM app_users
  WHERE oidc_issuer = invited_issuer AND LOWER(email) = LOWER(invited_email)
  ORDER BY created_at
  LIMIT 1;

  IF resolved_user_id IS NULL THEN
    resolved_user_id := invited_user_id;
    INSERT INTO app_users (id, oidc_issuer, oidc_subject, email, display_name, is_active)
    VALUES (resolved_user_id, invited_issuer, NULL, LOWER(invited_email), invited_display_name, TRUE);
  ELSE
    UPDATE app_users SET display_name = invited_display_name, is_active = TRUE
    WHERE id = resolved_user_id;
  END IF;

  INSERT INTO organization_memberships (id, user_id, organization_id, role, is_active)
  VALUES (invited_membership_id, resolved_user_id, context_organization_id, invited_role, invited_active)
  ON CONFLICT (user_id, organization_id) DO UPDATE SET
    role = EXCLUDED.role, is_active = EXCLUDED.is_active, updated_at = NOW();

  RETURN resolved_user_id;
END
$$;

REVOKE ALL ON FUNCTION hooklight_partner_provision_member(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_partner_provision_member(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN) TO hooklight_rls_runtime;
