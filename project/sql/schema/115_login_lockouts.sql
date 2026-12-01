-- Bloqueo temporal y escalonado por cuenta ante intentos fallidos de ingreso (además del freno por IP).
-- La clave es un SHA-256 de «ámbito:correo»: no guarda el correo ni revela si la cuenta existe.
BEGIN;
SELECT pg_advisory_xact_lock(681115);
CREATE TABLE IF NOT EXISTS public.login_lockouts (
 key bytea PRIMARY KEY CHECK(octet_length(key)=32),
 failures integer NOT NULL DEFAULT 0 CHECK(failures>=0),
 level integer NOT NULL DEFAULT 0 CHECK(level>=0),
 locked_until timestamptz,
 last_failure_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_lockouts_last_failure ON public.login_lockouts(last_failure_at);
REVOKE ALL ON public.login_lockouts FROM PUBLIC, hooklight_rls_runtime;
COMMIT;
