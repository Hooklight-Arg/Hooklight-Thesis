-- Hooklight - catalogo de marcas, sistemas por empresa e ingreso institucional
-- Los nombres tecnicos permanecen en ingles; la interfaz visible usa espanol.

CREATE TABLE IF NOT EXISTS brand_catalog (
  id UUID PRIMARY KEY,
  canonical_name TEXT NOT NULL,
  normalized_name TEXT NOT NULL UNIQUE,
  sector TEXT,
  origin TEXT,
  scope TEXT,
  organization_type TEXT,
  official_website TEXT,
  official_source TEXT,
  visual_source TEXT,
  official_email TEXT,
  local_context TEXT,
  enriched_context TEXT,
  approved_context TEXT,
  enrichment_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
  confidence_level TEXT NOT NULL DEFAULT 'pending'
    CHECK (confidence_level IN ('pending', 'low', 'medium', 'high')),
  enrichment_status TEXT NOT NULL DEFAULT 'pending'
    CHECK (enrichment_status IN ('pending', 'researching', 'enriched', 'fallback', 'approved', 'rejected')),
  enrichment_error TEXT,
  researched_at TIMESTAMPTZ,
  reviewed_by TEXT,
  reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS brand_aliases (
  id UUID PRIMARY KEY,
  brand_id UUID NOT NULL REFERENCES brand_catalog(id) ON DELETE CASCADE,
  alias TEXT NOT NULL,
  normalized_alias TEXT NOT NULL UNIQUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS company_systems (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  brand_id UUID REFERENCES brand_catalog(id) ON DELETE SET NULL,
  submitted_name TEXT NOT NULL,
  normalized_submitted_name TEXT NOT NULL,
  sector TEXT,
  system_visibility TEXT NOT NULL DEFAULT 'commercial_internal_use'
    CHECK (system_visibility IN ('public', 'commercial_internal_use', 'custom_internal')),
  declared_usage TEXT,
  local_context TEXT,
  effective_context TEXT,
  approval_status TEXT NOT NULL DEFAULT 'pending_research'
    CHECK (approval_status IN ('pending_research', 'pending_review', 'approved', 'correction_requested', 'rejected')),
  approved_by TEXT,
  approved_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (organization_id, normalized_submitted_name)
);

CREATE TABLE IF NOT EXISTS intake_submissions (
  id UUID PRIMARY KEY,
  organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
  contact_name TEXT NOT NULL,
  contact_role TEXT NOT NULL,
  contact_email TEXT NOT NULL,
  payload JSONB NOT NULL,
  processing_status TEXT NOT NULL DEFAULT 'received'
    CHECK (processing_status IN ('received', 'processing', 'completed', 'needs_review', 'failed')),
  processing_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  processed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS approval_actions (
  id UUID PRIMARY KEY,
  company_system_id UUID NOT NULL REFERENCES company_systems(id) ON DELETE CASCADE,
  action TEXT NOT NULL CHECK (action IN ('approved', 'correction_requested', 'rejected')),
  actor_email TEXT NOT NULL,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS approval_tokens (
  token UUID PRIMARY KEY,
  company_system_id UUID NOT NULL REFERENCES company_systems(id) ON DELETE CASCADE,
  reviewer_email TEXT NOT NULL,
  expires_at TIMESTAMPTZ NOT NULL,
  used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_brand_catalog_sector ON brand_catalog(sector);
CREATE INDEX IF NOT EXISTS idx_brand_catalog_enrichment_status ON brand_catalog(enrichment_status);
CREATE INDEX IF NOT EXISTS idx_brand_aliases_brand_id ON brand_aliases(brand_id);
CREATE INDEX IF NOT EXISTS idx_company_systems_org_status ON company_systems(organization_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_company_systems_brand_id ON company_systems(brand_id);
CREATE INDEX IF NOT EXISTS idx_intake_submissions_status ON intake_submissions(processing_status);
CREATE INDEX IF NOT EXISTS idx_approval_actions_system_created ON approval_actions(company_system_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_approval_tokens_system ON approval_tokens(company_system_id, expires_at DESC);
