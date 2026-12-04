-- Aggregate first clicks relative to each individual's first recorded send.
-- event_time is UTC without timezone, as in campaign_reaction_metrics.
-- Missing/inverted send timestamps invalidate the whole curve, not its denominator.
WITH scope AS (
  SELECT id, organization_id, %s::timestamptz AT TIME ZONE 'UTC' AS observed_until
  FROM campaigns WHERE id = %s AND organization_id = %s::uuid
), first_events AS (
  SELECT e.user_id,
    MIN(e.event_time) FILTER (WHERE e.event_type='sent') AS sent,
    MIN(e.event_time) FILTER (WHERE e.event_type='click') AS clicked,
    COUNT(*) FILTER (WHERE e.event_type='click') AS click_events
  FROM scope c
  JOIN events e ON e.campaign_id=c.id
  JOIN participants p ON p.id=e.user_id AND p.organization_id=c.organization_id
  WHERE p.recipient_type='individual' AND e.event_type IN ('sent','click')
    AND (e.event_time IS NULL OR e.event_time<=c.observed_until)
  GROUP BY e.user_id
), clickers AS (
  SELECT EXTRACT(EPOCH FROM (clicked-sent)) AS elapsed,
    clicked IS NOT NULL AND sent<=clicked AS valid
  FROM first_events WHERE click_events>0
), stats AS (
  SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE valid) AS valid_n,
    CEIL(MAX(elapsed)/3600)::integer AS last_hour
  FROM clickers
), buckets AS (
  SELECT hour FROM stats,
    LATERAL (SELECT hour FROM (VALUES (0),(1),(2),(4),(8),(24),(48),(72),(168),(336),(720)) b(hour)
             WHERE hour<=last_hour UNION SELECT last_hour) hours
  WHERE n>=5 AND n=valid_n
)
SELECT b.hour AS hours, COUNT(*) FILTER (WHERE c.elapsed<=b.hour*3600.0) AS cumulative,
  (SELECT n FROM stats) AS clickers
FROM buckets b CROSS JOIN clickers c
GROUP BY b.hour ORDER BY b.hour
