-- Campaign lifetime aggregates only. The recipient-level CTE is not exposed.
-- Existing event_time timestamps represent UTC; interval subtraction is timezone independent.
CREATE OR REPLACE VIEW public.campaign_reaction_metrics WITH (security_invoker = true) AS
WITH first_events AS (
  SELECT c.organization_id, e.campaign_id, e.user_id,
    MIN(e.event_time) FILTER (WHERE e.event_type = 'sent') AS first_sent,
    MIN(e.event_time) FILTER (WHERE e.event_type = 'open') AS first_open,
    MIN(e.event_time) FILTER (WHERE e.event_type = 'click') AS first_click
  FROM public.events e
  JOIN public.campaigns c ON c.id = e.campaign_id
  JOIN public.participants p ON p.id = e.user_id AND p.organization_id = c.organization_id
  WHERE p.recipient_type = 'individual' AND e.event_type IN ('sent', 'open', 'click')
  GROUP BY c.organization_id, e.campaign_id, e.user_id
), clickers AS (
  SELECT *,
    -- Click is opening evidence: absent/later pixel => opening inferred at first click.
    EXTRACT(EPOCH FROM (first_click - LEAST(first_open, first_click))) AS open_to_click_seconds
  FROM first_events WHERE first_click IS NOT NULL
), aggregates AS (
  SELECT organization_id, campaign_id, COUNT(*) AS individual_clickers,
    COUNT(*) FILTER (WHERE first_open IS NULL OR first_open > first_click) AS inferred_open_clickers,
    COUNT(*) FILTER (WHERE first_sent <= first_click) AS clickers_with_valid_send,
    COUNT(*) FILTER (WHERE first_click BETWEEN first_sent AND first_sent + INTERVAL '60 minutes') AS first_hour_clickers,
    ROUND((percentile_cont(0.5) WITHIN GROUP (ORDER BY open_to_click_seconds))::numeric, 2) AS median_seconds
  FROM clickers GROUP BY organization_id, campaign_id
)
SELECT c.organization_id, c.id AS campaign_id,
  COALESCE(a.individual_clickers, 0) AS individual_clickers,
  COALESCE(a.inferred_open_clickers, 0) AS inferred_open_clickers,
  COALESCE(a.clickers_with_valid_send, 0) AS clickers_with_valid_send,
  5 AS minimum_clickers,
  CASE WHEN a.individual_clickers >= 5 THEN a.median_seconds END AS median_open_to_click_seconds,
  CASE WHEN a.individual_clickers >= 5 AND a.clickers_with_valid_send = a.individual_clickers
    THEN ROUND(a.first_hour_clickers * 100.0 / a.individual_clickers, 2)
  END AS first_hour_click_percent,
  CASE WHEN COALESCE(a.individual_clickers, 0) < 5 THEN 'insufficient_sample'
    ELSE 'available' END AS median_status,
  CASE WHEN COALESCE(a.individual_clickers, 0) < 5 THEN 'insufficient_sample'
    WHEN a.clickers_with_valid_send < a.individual_clickers THEN 'insufficient_timestamps'
    ELSE 'available' END AS first_hour_status
FROM public.campaigns c
LEFT JOIN aggregates a ON a.campaign_id = c.id AND a.organization_id = c.organization_id;

GRANT SELECT ON public.campaign_reaction_metrics TO hooklight_rls_runtime;
