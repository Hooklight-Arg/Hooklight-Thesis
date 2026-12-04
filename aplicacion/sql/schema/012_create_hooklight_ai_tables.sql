-- Hooklight IA - tablas para drafts generados, analisis de correo y score de riesgo humano

CREATE TABLE IF NOT EXISTS ai_campaign_drafts (
  id UUID PRIMARY KEY,
  organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
  campaign_id TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
  participant_id UUID REFERENCES participants(id) ON DELETE SET NULL,
  participant_area TEXT,
  participant_role TEXT,
  participant_age_range TEXT,
  scenario TEXT NOT NULL,
  subject TEXT NOT NULL,
  sender_name TEXT NOT NULL,
  sender_email TEXT NOT NULL,
  html_body TEXT NOT NULL,
  landing_html TEXT NOT NULL,
  risk_signals JSONB NOT NULL DEFAULT '[]'::jsonb,
  ethical_notes JSONB NOT NULL DEFAULT '[]'::jsonb,
  generation_mode TEXT NOT NULL DEFAULT 'offline_fallback',
  validation_warnings JSONB NOT NULL DEFAULT '[]'::jsonb,
  approval_status TEXT NOT NULL DEFAULT 'draft' CHECK (approval_status IN ('draft', 'approved', 'rejected', 'sent')),
  approved_by TEXT,
  approved_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS email_ai_analyses (
  id UUID PRIMARY KEY,
  organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
  analyzed_by TEXT,
  sender TEXT,
  subject TEXT,
  body_hash TEXT,
  risk_level TEXT NOT NULL CHECK (risk_level IN ('Bajo', 'Medio', 'Alto', 'Critico')),
  risk_score INTEGER NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
  suggested_action TEXT NOT NULL,
  reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS adaptive_training_recommendations (
  id UUID PRIMARY KEY,
  organization_id UUID REFERENCES organizations(id) ON DELETE SET NULL,
  participant_id UUID REFERENCES participants(id) ON DELETE SET NULL,
  campaign_id TEXT REFERENCES campaigns(id) ON DELETE SET NULL,
  recommendation_type TEXT NOT NULL,
  reason TEXT NOT NULL,
  priority TEXT NOT NULL DEFAULT 'media' CHECK (priority IN ('baja', 'media', 'alta')),
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ai_campaign_drafts_org_status ON ai_campaign_drafts(organization_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_ai_campaign_drafts_participant ON ai_campaign_drafts(participant_id);
CREATE INDEX IF NOT EXISTS idx_email_ai_analyses_org_risk ON email_ai_analyses(organization_id, risk_level);
CREATE INDEX IF NOT EXISTS idx_training_recommendations_org ON adaptive_training_recommendations(organization_id);
