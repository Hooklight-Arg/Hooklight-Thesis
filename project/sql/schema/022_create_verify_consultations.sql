-- Hooklight Verify - cuotas de uso y evidencia minima sin conservar contenido.

CREATE TABLE IF NOT EXISTS verify_accounts (
  visitor_hash TEXT PRIMARY KEY CHECK (visitor_hash ~ '^[a-f0-9]{64}$'),
  plan TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'plus')),
  plus_expires_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (plan = 'free' OR plus_expires_at IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS verify_consultations (
  id UUID PRIMARY KEY,
  visitor_hash TEXT NOT NULL REFERENCES verify_accounts(visitor_hash) ON DELETE CASCADE,
  consultation_type TEXT NOT NULL CHECK (consultation_type IN ('message', 'email', 'link', 'receipt')),
  risk_level TEXT NOT NULL CHECK (risk_level IN ('Bajo', 'Medio', 'Alto', 'Critico')),
  risk_score SMALLINT NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
  signal_codes JSONB NOT NULL DEFAULT '[]'::jsonb,
  content_hash TEXT NOT NULL CHECK (content_hash ~ '^[a-f0-9]{64}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_verify_consultations_visitor_created
ON verify_consultations (visitor_hash, created_at DESC);

COMMENT ON COLUMN verify_consultations.content_hash IS
  'Huella irreversible para auditoria tecnica; Verify no conserva el contenido enviado.';
