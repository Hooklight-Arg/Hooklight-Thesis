-- Partner team management must never overwrite operational/platform memberships.
-- Existing migrations and real memberships remain unchanged.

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
  existing_role TEXT;
  provisioned_user_id UUID;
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
  ) AND NOT EXISTS (SELECT 1 FROM organization_memberships WHERE user_id=requesting_user_id AND is_active AND role='platform_admin') THEN
    RAISE EXCEPTION 'Partner administrator permission is required' USING ERRCODE = '42501';
  END IF;

  SELECT id INTO resolved_user_id
  FROM app_users
  WHERE oidc_issuer = invited_issuer AND LOWER(email) = LOWER(invited_email)
  ORDER BY created_at
  LIMIT 1
  FOR UPDATE;

  IF resolved_user_id IS NULL THEN
    resolved_user_id := invited_user_id;
    INSERT INTO app_users (id, oidc_issuer, oidc_subject, email, display_name, is_active)
    VALUES (resolved_user_id, invited_issuer, NULL, LOWER(invited_email), invited_display_name, TRUE);

  END IF;

  SELECT role INTO existing_role
  FROM organization_memberships
  WHERE user_id = resolved_user_id AND organization_id = context_organization_id
  FOR UPDATE;
  IF FOUND AND existing_role NOT IN ('partner_admin', 'partner_manager', 'partner_analyst') THEN
    RAISE EXCEPTION 'Partner team cannot modify this membership' USING ERRCODE = '42501';
  END IF;

  INSERT INTO organization_memberships (id, user_id, organization_id, role, is_active)
  VALUES (invited_membership_id, resolved_user_id, context_organization_id, invited_role, invited_active)
  ON CONFLICT (user_id, organization_id) DO UPDATE SET
    role = EXCLUDED.role, is_active = EXCLUDED.is_active, updated_at = NOW()
  WHERE organization_memberships.role IN ('partner_admin', 'partner_manager', 'partner_analyst')
  RETURNING user_id INTO provisioned_user_id;
  IF provisioned_user_id IS NULL THEN
    RAISE EXCEPTION 'Partner team cannot modify this membership' USING ERRCODE = '42501';
  END IF;

  RETURN resolved_user_id;
END
$$;

REVOKE ALL ON FUNCTION hooklight_partner_provision_member(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_partner_provision_member(UUID, UUID, UUID, TEXT, TEXT, TEXT, TEXT, BOOLEAN) TO hooklight_rls_runtime;
