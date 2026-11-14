BEGIN;

-- Lets a Partner issue a "new simulation" (authorization renewal) link for one
-- of its OWN clients. Mirrors hooklight_issue_renewal_link, but instead of the
-- platform-admin gate it requires an active partner_admin/partner_manager of the
-- current portfolio and resolves the client strictly through
-- hooklight_partner_client_scope, which already confines the lookup to clients
-- of the authenticated portfolio. A Partner can never mint a link for an
-- organization outside its own cartera.
CREATE FUNCTION public.hooklight_issue_partner_renewal_link(client_id uuid, digest text)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  portfolio uuid := public.hooklight_current_organization_id();
  actor uuid := NULLIF(current_setting('hooklight.actor_user_id', true), '')::uuid;
  operational uuid;
  link public.authorization_renewal_links%ROWTYPE;
BEGIN
  IF digest !~ '^[a-f0-9]{64}$' THEN
    RAISE EXCEPTION 'Invalid link token' USING ERRCODE = '22023';
  END IF;

  IF NOT (
    COALESCE(current_setting('hooklight.token_kind', true), '') = 'user'
    AND EXISTS (
      SELECT 1 FROM public.organization_memberships m
      JOIN public.app_users u ON u.id = m.user_id
      WHERE m.organization_id = portfolio
        AND m.user_id = actor
        AND m.is_active AND u.is_active
        AND m.role IN ('partner_admin', 'partner_manager')
    )
    AND EXISTS (SELECT 1 FROM public.hooklight_partner_portfolios() p WHERE p.id = portfolio)
  ) THEN
    RAISE EXCEPTION 'Partner management permission required' USING ERRCODE = '42501';
  END IF;

  SELECT s.organization_id INTO operational
  FROM public.hooklight_partner_client_scope(client_id) s;
  IF operational IS NULL THEN
    RAISE EXCEPTION 'Client unavailable' USING ERRCODE = 'P0002';
  END IF;

  INSERT INTO public.authorization_renewal_links(organization_id, token_hash, source, created_by)
  VALUES (operational, digest, public.hooklight_renewal_source(operational), actor)
  RETURNING * INTO link;

  RETURN jsonb_build_object('organization_id', operational, 'expires_at', link.expires_at);
END $$;

REVOKE ALL ON FUNCTION public.hooklight_issue_partner_renewal_link(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_issue_partner_renewal_link(uuid, text) TO hooklight_rls_runtime;

COMMIT;
