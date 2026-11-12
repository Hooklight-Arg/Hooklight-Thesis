-- Hooklight Risk Score por organizacion, area y campana.
-- El score combina tasa de apertura, tasa de clic y dificultad.

CREATE OR REPLACE VIEW human_risk_score WITH (security_invoker = true) AS
WITH campaign_events AS (
  SELECT
    c.organization_id,
    e.campaign_id,
    COALESCE(NULLIF(TRIM(p.area), ''), 'N/A') AS area,
    COALESCE(c.difficulty, 'media') AS difficulty,
    COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END) AS sent_users,
    COUNT(DISTINCT CASE WHEN e.event_type IN ('open', 'click') THEN e.user_id END) AS open_users,
    COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END) AS click_users
  FROM events e
  LEFT JOIN campaigns c ON c.id = e.campaign_id
  LEFT JOIN participants p ON p.id = e.user_id
  WHERE COALESCE(p.recipient_type, 'individual') = 'individual'
  GROUP BY c.organization_id, e.campaign_id, COALESCE(NULLIF(TRIM(p.area), ''), 'N/A'), COALESCE(c.difficulty, 'media')
)
SELECT
  organization_id,
  campaign_id,
  area,
  difficulty,
  sent_users,
  open_users,
  click_users,
  ROUND((open_users::NUMERIC / NULLIF(sent_users, 0)) * 100, 2) AS open_rate_percent,
  ROUND((click_users::NUMERIC / NULLIF(sent_users, 0)) * 100, 2) AS click_rate_percent,
  LEAST(
    100,
    ROUND(
      COALESCE((open_users::NUMERIC / NULLIF(sent_users, 0)) * 25, 0)
      + COALESCE((click_users::NUMERIC / NULLIF(sent_users, 0)) * 55, 0)
      + CASE difficulty WHEN 'alta' THEN 5 WHEN 'media' THEN 10 ELSE 15 END,
      0
    )
  )::INTEGER AS hooklight_risk_score
FROM campaign_events;

GRANT SELECT ON human_risk_score TO hooklight_rls_runtime;
