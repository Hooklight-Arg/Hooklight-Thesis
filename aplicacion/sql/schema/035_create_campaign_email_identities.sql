-- B04: logical identities and an explicit, conservative legacy correspondence.
-- No revisions, recipient selections, historical updates or execution effects.
CREATE UNIQUE INDEX IF NOT EXISTS campaigns_email_parent_identity
  ON campaigns(organization_id,id);
CREATE UNIQUE INDEX IF NOT EXISTS drafts_email_legacy_identity
  ON ai_campaign_drafts(organization_id,campaign_id,id);

CREATE TABLE IF NOT EXISTS campaign_emails (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  name TEXT NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 240),
  scenario TEXT NOT NULL CHECK (length(btrim(scenario)) BETWEEN 1 AND 1000),
  origin TEXT NOT NULL CHECK (origin IN ('explicit','legacy_draft')),
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(organization_id,campaign_id,id),
  FOREIGN KEY (organization_id,campaign_id)
    REFERENCES campaigns(organization_id,id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS campaign_legacy_draft_links (
  legacy_draft_id UUID PRIMARY KEY,
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  email_id UUID NOT NULL UNIQUE,
  provenance TEXT NOT NULL DEFAULT 'one_identity_per_legacy_draft_v1'
    CHECK (provenance='one_identity_per_legacy_draft_v1'),
  captured_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  FOREIGN KEY (organization_id,campaign_id,legacy_draft_id)
    REFERENCES ai_campaign_drafts(organization_id,campaign_id,id) ON DELETE RESTRICT,
  FOREIGN KEY (organization_id,campaign_id,email_id)
    REFERENCES campaign_emails(organization_id,campaign_id,id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS campaign_email_requests (
  organization_id UUID NOT NULL,
  campaign_id TEXT NOT NULL,
  command TEXT NOT NULL CHECK (command IN ('create_email','rename_email')),
  idempotency_key UUID NOT NULL,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  request_hash TEXT NOT NULL CHECK (request_hash ~ '^[a-f0-9]{64}$'),
  email_id UUID NOT NULL,
  result JSONB NOT NULL CHECK (jsonb_typeof(result)='object'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY (organization_id,campaign_id,command,idempotency_key),
  FOREIGN KEY (organization_id,campaign_id,email_id)
    REFERENCES campaign_emails(organization_id,campaign_id,id) ON DELETE RESTRICT
);

ALTER TABLE campaign_emails ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_emails FORCE ROW LEVEL SECURITY;
ALTER TABLE campaign_legacy_draft_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_legacy_draft_links FORCE ROW LEVEL SECURITY;
ALTER TABLE campaign_email_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_email_requests FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS campaign_emails_tenant ON campaign_emails;
CREATE POLICY campaign_emails_tenant ON campaign_emails
  USING (organization_id=hooklight_current_organization_id())
  WITH CHECK (organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS legacy_draft_links_read ON campaign_legacy_draft_links;
CREATE POLICY legacy_draft_links_read ON campaign_legacy_draft_links FOR SELECT
  USING (organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS legacy_draft_links_insert ON campaign_legacy_draft_links;
CREATE POLICY legacy_draft_links_insert ON campaign_legacy_draft_links FOR INSERT
  WITH CHECK (organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS email_requests_read ON campaign_email_requests;
CREATE POLICY email_requests_read ON campaign_email_requests FOR SELECT
  USING (organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS email_requests_insert ON campaign_email_requests;
CREATE POLICY email_requests_insert ON campaign_email_requests FOR INSERT
  WITH CHECK (organization_id=hooklight_current_organization_id());

REVOKE ALL ON campaign_emails, campaign_legacy_draft_links, campaign_email_requests
  FROM PUBLIC, hooklight_rls_runtime;
GRANT SELECT, INSERT ON campaign_emails, campaign_legacy_draft_links, campaign_email_requests
  TO hooklight_rls_runtime;
-- Names are manageable; identity, ownership and provenance are not mutable.
GRANT UPDATE(name,version,updated_at) ON campaign_emails TO hooklight_rls_runtime;
