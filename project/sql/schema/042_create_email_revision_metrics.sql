-- B11: read-only operational evidence. No backfill or historical rewrite.
-- One row per Delivery; every join is unique and constrained to its full scope.
CREATE OR REPLACE VIEW campaign_delivery_attribution WITH (security_invoker=true) AS
SELECT d.organization_id,d.campaign_id,d.id AS delivery_id,d.participant_id,
 d.status,d.scheduled_for,d.sent_at,
 CASE WHEN r.id IS NOT NULL THEN i.email_id END AS email_id,
 CASE WHEN r.id IS NOT NULL THEN i.revision_id END AS revision_id,
 CASE WHEN r.id IS NOT NULL THEN r.number END AS revision_number,
 CASE WHEN r.id IS NOT NULL THEN e.name END AS email_name,
 CASE WHEN r.id IS NOT NULL THEN 'explicit' ELSE 'legacy_unattributed' END AS attribution,
 CASE WHEN r.id IS NOT NULL THEN u.payload->'recipient'->>'recipient_type'
      ELSE p.recipient_type END AS recipient_type,
 -- Keys are used only inside the aggregate loader, never returned to the API/PDF.
 CASE WHEN r.id IS NOT NULL THEN lower(u.payload->'recipient'->>'address')
      ELSE lower(p.email) END AS recipient_key
FROM campaign_deliveries d
LEFT JOIN campaign_execution_units u ON (u.organization_id,u.campaign_id,u.id,u.delivery_id)
 = (d.organization_id,d.campaign_id,d.execution_unit_id,d.id)
LEFT JOIN campaign_schedule_intentions i ON (i.organization_id,i.campaign_id,i.schedule_id,i.schedule_version,i.intention_id,i.participant_id,i.draft_id)
 = (u.organization_id,u.campaign_id,u.schedule_id,u.schedule_version,u.intention_id,d.participant_id,d.draft_id)
LEFT JOIN campaign_email_revisions r ON (r.organization_id,r.campaign_id,r.email_id,r.id)
 = (i.organization_id,i.campaign_id,i.email_id,i.revision_id)
LEFT JOIN campaign_emails e ON (e.organization_id,e.campaign_id,e.id)=(r.organization_id,r.campaign_id,r.email_id)
LEFT JOIN participants p ON (p.organization_id,p.id)=(d.organization_id,d.participant_id);

-- Client-supplied event IDs cannot supply dimensions. Inconsistent legacy links
-- remain in their original campaign aggregate and explicitly unattributed.
CREATE OR REPLACE VIEW campaign_event_attribution WITH (security_invoker=true) AS
SELECT c.organization_id,v.campaign_id,v.id AS event_id,v.event_type,
 v.event_time AT TIME ZONE 'UTC' AS event_at,v.user_id,
 d.delivery_id,d.email_id,d.revision_id,
 COALESCE(d.attribution,'legacy_unattributed') AS attribution
FROM events v
JOIN campaigns c ON c.id=v.campaign_id
LEFT JOIN campaign_delivery_attribution d ON d.organization_id=c.organization_id
 AND d.campaign_id=v.campaign_id AND d.delivery_id=v.delivery_id
 AND d.participant_id=v.user_id;

CREATE OR REPLACE VIEW campaign_receipt_attribution WITH (security_invoker=true) AS
SELECT v.organization_id,v.campaign_id,v.provider_event_id,v.event_type,v.received_at,
 d.delivery_id,d.email_id,d.revision_id,
 COALESCE(d.attribution,'legacy_unattributed') AS attribution
FROM mailgun_webhook_receipts v
LEFT JOIN campaign_delivery_attribution d ON (d.organization_id,d.campaign_id,d.delivery_id)
 = (v.organization_id,v.campaign_id,v.delivery_id);

REVOKE ALL ON campaign_delivery_attribution,campaign_event_attribution,campaign_receipt_attribution FROM PUBLIC;
GRANT SELECT ON campaign_delivery_attribution,campaign_event_attribution,campaign_receipt_attribution TO hooklight_rls_runtime;
CREATE INDEX IF NOT EXISTS events_campaign_delivery_metrics ON events(campaign_id,delivery_id);
CREATE INDEX IF NOT EXISTS receipts_campaign_delivery_metrics ON mailgun_webhook_receipts(campaign_id,delivery_id);
