-- Hooklight - privacidad por defecto y acceso individual controlado
-- Permite reportes anonimizados/agregados y, si la organizacion lo autoriza,
-- acceso restringido al detalle individual con motivo y auditoria.

ALTER TABLE organization_authorizations
ADD COLUMN IF NOT EXISTS anonymized_reporting BOOLEAN NOT NULL DEFAULT TRUE,
ADD COLUMN IF NOT EXISTS individual_detail_allowed BOOLEAN NOT NULL DEFAULT FALSE,
ADD COLUMN IF NOT EXISTS individual_detail_requires_reason BOOLEAN NOT NULL DEFAULT TRUE,
ADD COLUMN IF NOT EXISTS data_retention_days INTEGER NOT NULL DEFAULT 90;

CREATE TABLE IF NOT EXISTS individual_detail_access_logs (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  authorization_id UUID REFERENCES organization_authorizations(id) ON DELETE SET NULL,
  requested_by TEXT NOT NULL,
  requester_role TEXT,
  access_reason TEXT NOT NULL,
  accessed_scope TEXT NOT NULL,
  accessed_at TIMESTAMPTZ DEFAULT NOW(),
  approved_by TEXT,
  notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_individual_detail_access_logs_org
ON individual_detail_access_logs(organization_id);

CREATE INDEX IF NOT EXISTS idx_individual_detail_access_logs_accessed_at
ON individual_detail_access_logs(accessed_at);
