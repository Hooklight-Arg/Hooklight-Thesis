-- Credenciales exclusivas del login interno LOCAL.
-- La contraseña nunca se almacena: sólo se persiste un hash scrypt con sal aleatoria.

ALTER TABLE app_users
  ADD COLUMN IF NOT EXISTS local_password_hash TEXT,
  ADD COLUMN IF NOT EXISTS local_password_changed_at TIMESTAMPTZ;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'app_users_local_password_issuer_valid'
      AND conrelid = 'app_users'::regclass
  ) THEN
    ALTER TABLE app_users
      ADD CONSTRAINT app_users_local_password_issuer_valid
      CHECK (local_password_hash IS NULL OR oidc_issuer = 'hooklight-local');
  END IF;
END $$;

COMMENT ON COLUMN app_users.local_password_hash IS
  'Hash scrypt para login interno habilitado únicamente en entorno LOCAL.';

REVOKE ALL ON app_users FROM PUBLIC;
