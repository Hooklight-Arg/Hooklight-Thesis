BEGIN;

ALTER TABLE public.app_users DROP CONSTRAINT app_users_local_password_issuer_valid;
ALTER TABLE public.app_users ADD CONSTRAINT app_users_local_password_issuer_valid
CHECK (local_password_hash IS NULL OR oidc_issuer IN ('hooklight-local', 'hooklight-self-service-email'));

CREATE INDEX IF NOT EXISTS app_users_normalized_email ON public.app_users (lower(email));

-- Preserve legacy identities across issuers, but never add another identity
-- for an address that is or is becoming a self-service account.
CREATE FUNCTION public.hooklight_protect_self_service_email() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND lower(OLD.email) = lower(NEW.email) AND OLD.oidc_issuer = NEW.oidc_issuer THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('self-service-email:' || lower(NEW.email), 0));
    IF EXISTS (
        SELECT 1 FROM public.app_users u WHERE lower(u.email) = lower(NEW.email) AND u.id <> NEW.id
        AND (u.oidc_issuer LIKE 'hooklight-self-service-%' OR NEW.oidc_issuer LIKE 'hooklight-self-service-%')
    ) THEN
        RAISE unique_violation USING MESSAGE = 'Self-service email already exists';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER app_users_protect_self_service_email
BEFORE INSERT OR UPDATE OF email, oidc_issuer ON public.app_users
FOR EACH ROW EXECUTE FUNCTION public.hooklight_protect_self_service_email();

CREATE TABLE public.account_email_verifications (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    email text NOT NULL,
    return_to text NOT NULL,
    provider text NOT NULL CHECK (provider IN ('email', 'google', 'microsoft', 'apple')),
    subject text,
    browser_challenge bytea CHECK (octet_length(browser_challenge) = 32),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '1 hour'),
    CHECK ((provider = 'email' AND subject IS NULL AND browser_challenge IS NULL) OR
           (provider <> 'email' AND subject IS NOT NULL AND browser_challenge IS NOT NULL))
);
CREATE INDEX account_email_verifications_expiry ON public.account_email_verifications(expires_at);

CREATE TABLE public.account_oauth_attempts (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    browser_challenge bytea NOT NULL CHECK (octet_length(browser_challenge) = 32),
    provider text NOT NULL CHECK (provider IN ('google', 'microsoft', 'apple')),
    signup boolean NOT NULL,
    return_to text NOT NULL,
    pkce_verifier text NOT NULL,
    nonce text NOT NULL,
    callback_received boolean NOT NULL DEFAULT false,
    subject text,
    email text,
    trusted_email boolean NOT NULL DEFAULT false,
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '10 minutes')
);
CREATE INDEX account_oauth_attempts_expiry ON public.account_oauth_attempts(expires_at);

CREATE TABLE public.account_guard_codes (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    browser_challenge bytea NOT NULL CHECK (octet_length(browser_challenge) = 32),
    redirect_uri text NOT NULL,
    user_id uuid NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    email text NOT NULL,
    credential_stamp timestamptz,
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '2 minutes')
);
CREATE INDEX account_guard_codes_expiry ON public.account_guard_codes(expires_at);

ALTER TABLE public.password_recovery_tokens DROP CONSTRAINT password_recovery_tokens_panel_check;
ALTER TABLE public.password_recovery_tokens ADD CHECK (panel IN ('operator', 'partner', 'account'));

REVOKE ALL ON public.account_email_verifications, public.account_oauth_attempts, public.account_guard_codes
FROM PUBLIC, hooklight_rls_runtime;
COMMIT;
