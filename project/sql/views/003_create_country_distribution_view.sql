-- Vista: distribución de eventos por país
CREATE OR REPLACE VIEW event_country_distribution WITH (security_invoker = true) AS
SELECT 
  country,
  COUNT(*) AS total_eventos
FROM events
GROUP BY country;

GRANT SELECT ON event_country_distribution TO hooklight_rls_runtime;
