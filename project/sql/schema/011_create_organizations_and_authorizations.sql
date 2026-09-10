-- Hooklight - soporte multi-organizacion y autorizacion institucional
-- Este script permite vender/operar Hooklight para multiples empresas sin mezclar datos.

CREATE TABLE IF NOT EXISTS organizations (
  id UUID PRIMARY KEY,
  name TEXT NOT NULL,
  industry TEXT NOT NULL,
  country TEXT DEFAULT 'Argentina',
  province TEXT,
  corporate_domain TEXT,
  employee_count_estimate INTEGER,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS organization_authorizations (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  authority_first_name TEXT NOT NULL,
  authority_last_name TEXT NOT NULL,
  authority_role TEXT NOT NULL,
  authority_email TEXT NOT NULL,
  authorization_confirmed BOOLEAN NOT NULL DEFAULT TRUE,
  authorized_scope TEXT NOT NULL,
  allowed_start_date TIMESTAMPTZ,
  allowed_end_date TIMESTAMPTZ,
  authorized_brand_names TEXT,
  notes TEXT,
  accepts_no_real_credentials BOOLEAN NOT NULL DEFAULT TRUE,
  accepts_educational_use BOOLEAN NOT NULL DEFAULT TRUE,
  accepts_aggregate_reporting BOOLEAN NOT NULL DEFAULT TRUE,
  accepts_data_minimization BOOLEAN NOT NULL DEFAULT TRUE,
  anonymized_reporting BOOLEAN NOT NULL DEFAULT TRUE,
  individual_detail_allowed BOOLEAN NOT NULL DEFAULT FALSE,
  individual_detail_requires_reason BOOLEAN NOT NULL DEFAULT TRUE,
  data_retention_days INTEGER NOT NULL DEFAULT 90,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

ALTER TABLE participants
ADD COLUMN IF NOT EXISTS organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS first_name TEXT,
ADD COLUMN IF NOT EXISTS last_name TEXT,
ADD COLUMN IF NOT EXISTS area TEXT,
ADD COLUMN IF NOT EXISTS role TEXT,
ADD COLUMN IF NOT EXISTS age_range TEXT;

ALTER TABLE campaigns
ADD COLUMN IF NOT EXISTS organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS authorization_id UUID REFERENCES organization_authorizations(id) ON DELETE SET NULL,
ADD COLUMN IF NOT EXISTS campaign_goal TEXT,
ADD COLUMN IF NOT EXISTS difficulty TEXT CHECK (difficulty IS NULL OR difficulty IN ('baja', 'media', 'alta')),
ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'scheduled', 'running', 'completed', 'cancelled'));

CREATE INDEX IF NOT EXISTS idx_organizations_industry ON organizations(industry);
CREATE INDEX IF NOT EXISTS idx_participants_organization_id ON participants(organization_id);
CREATE INDEX IF NOT EXISTS idx_participants_area ON participants(area);
CREATE INDEX IF NOT EXISTS idx_campaigns_organization_id ON campaigns(organization_id);
CREATE INDEX IF NOT EXISTS idx_campaigns_status ON campaigns(status);
