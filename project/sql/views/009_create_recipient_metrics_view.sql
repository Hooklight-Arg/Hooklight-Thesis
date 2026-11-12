-- Metricas separadas por tipo de destinatario.
-- Las casillas compartidas se informan por direccion/proceso y nunca por persona.

CREATE OR REPLACE VIEW recipient_metrics WITH (security_invoker = true) AS
SELECT
  c.organization_id,
  e.campaign_id,
  COALESCE(p.recipient_type, 'individual') AS recipient_type,
  CASE
    WHEN p.recipient_type = 'shared_mailbox'
      THEN COALESCE(NULLIF(BTRIM(p.shared_mailbox_label), ''), p.email)
    ELSE COALESCE(NULLIF(BTRIM(p.area), ''), 'N/A')
  END AS reporting_group,
  CASE
    WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_usage_scope
    ELSE NULL
  END AS shared_mailbox_usage_scope,
  CASE
    WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_estimated_users
    ELSE NULL
  END AS shared_mailbox_estimated_users,
  COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END) AS sent_recipients,
  COUNT(DISTINCT CASE WHEN e.event_type IN ('open', 'click') THEN e.user_id END) AS open_recipients,
  COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END) AS click_recipients,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type IN ('open', 'click') THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0)
    * 100,
    2
  ) AS open_rate_percent,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0)
    * 100,
    2
  ) AS click_rate_percent,
  COUNT(DISTINCT CASE WHEN e.event_type = 'bounce' THEN e.user_id END) AS bounced_recipients
FROM events e
LEFT JOIN participants p ON p.id = e.user_id
LEFT JOIN campaigns c ON c.id = e.campaign_id
GROUP BY
  c.organization_id,
  e.campaign_id,
  COALESCE(p.recipient_type, 'individual'),
  CASE
    WHEN p.recipient_type = 'shared_mailbox'
      THEN COALESCE(NULLIF(BTRIM(p.shared_mailbox_label), ''), p.email)
    ELSE COALESCE(NULLIF(BTRIM(p.area), ''), 'N/A')
  END,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_usage_scope ELSE NULL END,
  CASE WHEN p.recipient_type = 'shared_mailbox' THEN p.shared_mailbox_estimated_users ELSE NULL END;

GRANT SELECT ON recipient_metrics TO hooklight_rls_runtime;
