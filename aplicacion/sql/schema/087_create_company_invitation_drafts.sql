BEGIN;

CREATE TABLE public.company_invitation_drafts (
    id uuid PRIMARY KEY,
    portfolio_id uuid REFERENCES public.organizations(id) ON DELETE RESTRICT,
    created_by uuid NOT NULL REFERENCES public.app_users(id) ON DELETE RESTRICT,
    created_by_name text NOT NULL,
    company_name text CHECK (char_length(company_name) BETWEEN 1 AND 200),
    contact_email text NOT NULL CHECK (char_length(contact_email) BETWEEN 3 AND 254),
    message text CHECK (char_length(message) <= 2000),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX company_invitation_drafts_scope_created
    ON public.company_invitation_drafts (portfolio_id, created_at DESC, id DESC);

CREATE FUNCTION public.hooklight_can_manage_invitation_drafts(portfolio uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT current_setting('hooklight.token_kind', true) = 'user' AND
    CASE WHEN portfolio IS NULL THEN public.hooklight_read_authority(NULL, 'platform_admin')
    ELSE portfolio = public.hooklight_current_organization_id()
      AND EXISTS (
          SELECT 1 FROM public.organization_memberships m
          JOIN public.app_users u ON u.id = m.user_id
          WHERE m.organization_id = portfolio
            AND m.user_id = NULLIF(current_setting('hooklight.actor_user_id', true), '')::uuid
            AND m.is_active AND u.is_active AND m.role IN ('partner_admin', 'partner_manager')
      )
      AND EXISTS (SELECT 1 FROM public.hooklight_partner_portfolios() p WHERE p.id = portfolio)
    END
$$;
REVOKE ALL ON FUNCTION public.hooklight_can_manage_invitation_drafts(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_can_manage_invitation_drafts(uuid) TO hooklight_rls_runtime;

ALTER TABLE public.company_invitation_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.company_invitation_drafts FORCE ROW LEVEL SECURITY;
CREATE POLICY company_invitation_drafts_read ON public.company_invitation_drafts FOR SELECT
    USING (public.hooklight_can_manage_invitation_drafts(portfolio_id));
CREATE POLICY company_invitation_drafts_insert ON public.company_invitation_drafts FOR INSERT
    WITH CHECK (public.hooklight_can_manage_invitation_drafts(portfolio_id)
        AND created_by = NULLIF(current_setting('hooklight.actor_user_id', true), '')::uuid);
GRANT SELECT, INSERT ON public.company_invitation_drafts TO hooklight_rls_runtime;

COMMIT;
