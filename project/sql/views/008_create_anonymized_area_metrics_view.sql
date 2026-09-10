-- Vista anonimizada por organizacion, campana y area.
-- Es la vista recomendada para reportes ejecutivos por defecto.

CREATE OR REPLACE VIEW anonymized_area_metrics AS
SELECT
  c.organization_id,
  e.campaign_id,
  COALESCE(NULLIF(TRIM(p.area), ''), 'N/A') AS area,
  COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END) AS sent_users,
  COUNT(DISTINCT CASE WHEN e.event_type = 'open' THEN e.user_id END) AS open_users,
  COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END) AS click_users,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type = 'open' THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0)
    * 100,
    2
  ) AS open_rate_percent,
  ROUND(
    COUNT(DISTINCT CASE WHEN e.event_type = 'click' THEN e.user_id END)::NUMERIC
    / NULLIF(COUNT(DISTINCT CASE WHEN e.event_type = 'sent' THEN e.user_id END), 0)
    * 100,
    2
  ) AS click_rate_percent
FROM events e
LEFT JOIN participants p ON p.id = e.user_id
LEFT JOIN campaigns c ON c.id = e.campaign_id
WHERE COALESCE(p.recipient_type, 'individual') = 'individual'
GROUP BY c.organization_id, e.campaign_id, COALESCE(NULLIF(TRIM(p.area), ''), 'N/A');
