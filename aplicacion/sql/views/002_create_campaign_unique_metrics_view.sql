-- Vista: metricas unicas por campana (mas confiables para analisis humano)
CREATE OR REPLACE VIEW campaign_unique_metrics WITH (security_invoker = true) AS
SELECT 
  campaign_id,
  COUNT(DISTINCT CASE WHEN event_type = 'sent' THEN user_id END) AS sent_unicos,
  COUNT(DISTINCT CASE WHEN event_type IN ('open', 'click') THEN user_id END) AS opens_unicos,
  COUNT(DISTINCT CASE WHEN event_type = 'click' THEN user_id END) AS clicks_unicos,
  ROUND(
    COUNT(DISTINCT CASE WHEN event_type IN ('open', 'click') THEN user_id END) * 100.0 /
    NULLIF(COUNT(DISTINCT CASE WHEN event_type = 'sent' THEN user_id END), 0),
    2
  ) AS open_rate_unico_percent,
  ROUND(
    COUNT(DISTINCT CASE WHEN event_type = 'click' THEN user_id END) * 100.0 /
    NULLIF(COUNT(DISTINCT CASE WHEN event_type IN ('open', 'click') THEN user_id END), 0),
    2
  ) AS tasa_vulnerabilidad
FROM events
GROUP BY campaign_id;

GRANT SELECT ON campaign_unique_metrics TO hooklight_rls_runtime;
