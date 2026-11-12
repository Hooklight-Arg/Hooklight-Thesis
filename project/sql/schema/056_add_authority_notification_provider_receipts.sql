-- Dormant Mailgun adapter; installing this migration never enables a transport.
ALTER TABLE campaign_authority_notifications ADD COLUMN IF NOT EXISTS prepared_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS campaign_authority_notification_receipts (
 provider_event_id TEXT PRIMARY KEY,signature_hash TEXT NOT NULL UNIQUE,
 notification_id UUID NOT NULL REFERENCES campaign_authority_notifications(id),
 event_type TEXT NOT NULL CHECK(event_type IN ('delivered','bounce')),
 occurred_at TIMESTAMPTZ NOT NULL,received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE campaign_authority_notification_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE campaign_authority_notification_receipts FORCE ROW LEVEL SECURITY;
REVOKE ALL ON campaign_authority_notification_receipts FROM PUBLIC,hooklight_rls_runtime;
