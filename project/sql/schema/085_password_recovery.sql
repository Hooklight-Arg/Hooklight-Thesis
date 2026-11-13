BEGIN;
CREATE TABLE public.password_recovery_tokens (
 digest bytea PRIMARY KEY CHECK(octet_length(digest)=32),
 user_id uuid NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
 panel text NOT NULL CHECK(panel IN ('operator','partner')),
 credential_stamp timestamptz,
 expires_at timestamptz NOT NULL DEFAULT clock_timestamp()+interval '1 hour',
 used_at timestamptz
);
CREATE INDEX password_recovery_expiry ON public.password_recovery_tokens(expires_at);
CREATE INDEX password_recovery_user ON public.password_recovery_tokens(user_id);
CREATE TABLE public.password_recovery_limits (
 key bytea PRIMARY KEY CHECK(octet_length(key)=32),
 window_start timestamptz NOT NULL,
 attempts integer NOT NULL CHECK(attempts>0)
);
CREATE INDEX password_recovery_limits_expiry ON public.password_recovery_limits(window_start);
REVOKE ALL ON public.password_recovery_tokens,public.password_recovery_limits FROM PUBLIC,hooklight_rls_runtime;
COMMIT;
