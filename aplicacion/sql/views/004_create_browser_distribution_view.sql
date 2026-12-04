-- Vista: distribución de eventos por user agent (navegador/cliente)
CREATE OR REPLACE VIEW event_user_agent_distribution WITH (security_invoker = true) AS
SELECT 
  user_agent,
  COUNT(*) AS total_eventos
FROM events
GROUP BY user_agent;

GRANT SELECT ON event_user_agent_distribution TO hooklight_rls_runtime;
