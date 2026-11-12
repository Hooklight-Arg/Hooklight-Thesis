-- Shared accepted-delivery cohort; matches campaign_metrics.py at full campaign scope.
-- Templates are rendered by build_dashboard.py; no database schema changes.
WITH bounds AS (
  SELECT $__timeFrom()::timestamptz AS from_ts, $__timeTo()::timestamptz AS to_ts
), cs AS (
  SELECT c.*, COALESCE(o.name,'Organización sin informar') AS organization_name,
    GREATEST(c.start_date,b.from_ts) AS from_ts,
    LEAST(COALESCE(c.results_closed_at,LEAST(c.results_close_at,now()),now()),b.to_ts) AS to_ts
  FROM campaigns c LEFT JOIN organizations o ON o.id=c.organization_id CROSS JOIN bounds b
  WHERE (${campaign:sqlstring}='__all' OR c.id=${campaign:sqlstring})
    AND (${organization:sqlstring}='__all' OR c.organization_id::text=${organization:sqlstring})
    AND (${state:sqlstring}='__all' OR c.status=${state:sqlstring})
    AND (${mode:sqlstring}='__all' OR c.execution_mode=${mode:sqlstring})
), ds AS (
  SELECT d.*, x.transport,
    x.site_snapshot->>'id' AS site_id,x.site_snapshot->>'name' AS site_name,
    COALESCE(NULLIF(trim(x.site_snapshot->>'country'),''),'Sin informar') AS site_country,
    COALESCE(NULLIF(trim(x.site_snapshot->>'province'),''),'Sin informar') AS site_province,
    COALESCE(NULLIF(trim(x.site_snapshot->>'department'),''),'Sin informar') AS department,
    COALESCE(NULLIF(trim(x.site_snapshot->>'locality'),''),'Sin informar') AS locality,
    COALESCE(public.hooklight_age_band(p.age_range),'Sin informar') AS age_band
  FROM campaign_delivery_attribution d
  JOIN cs c ON (c.organization_id,c.id)=(d.organization_id,d.campaign_id)
  JOIN campaign_deliveries x ON (x.organization_id,x.campaign_id,x.id)=(d.organization_id,d.campaign_id,d.delivery_id)
  LEFT JOIN participants p ON (p.organization_id,p.id)=(d.organization_id,d.participant_id)
  WHERE (${department:sqlstring}='__all' OR COALESCE(NULLIF(trim(x.site_snapshot->>'department'),''),'Sin informar')=${department:sqlstring})
    AND (${site:sqlstring}='__all' OR x.site_snapshot->>'id'=${site:sqlstring})
    AND (${site_country:sqlstring}='__all' OR COALESCE(NULLIF(trim(x.site_snapshot->>'country'),''),'Sin informar')=${site_country:sqlstring})
    AND (${site_province:sqlstring}='__all' OR COALESCE(NULLIF(trim(x.site_snapshot->>'province'),''),'Sin informar')=${site_province:sqlstring})
    AND (${locality:sqlstring}='__all' OR COALESCE(NULLIF(trim(x.site_snapshot->>'locality'),''),'Sin informar')=${locality:sqlstring})
    AND (${transport:sqlstring}='__all' OR x.transport=${transport:sqlstring})
), es AS (
  SELECT e.* FROM campaign_event_attribution e JOIN cs c
    ON (c.organization_id,c.id)=(e.organization_id,e.campaign_id)
  WHERE e.event_at BETWEEN c.from_ts AND c.to_ts
), sends AS (
  SELECT organization_id,campaign_id,delivery_id,sent_at AS at FROM ds
  UNION
  SELECT organization_id,campaign_id,delivery_id,event_at FROM es
  WHERE event_type='sent' AND delivery_id IS NOT NULL
), cohort AS (
  SELECT d.*, first_send.at AS cohort_sent_at FROM ds d JOIN cs c
    ON (c.organization_id,c.id)=(d.organization_id,d.campaign_id)
  JOIN LATERAL (
    SELECT min(s.at) AS at FROM sends s
    WHERE (s.organization_id,s.campaign_id,s.delivery_id)=(d.organization_id,d.campaign_id,d.delivery_id)
      AND s.at BETWEEN c.from_ts AND c.to_ts
  ) first_send ON first_send.at IS NOT NULL
  WHERE c.start_date IS NOT NULL
), flags AS (
  SELECT d.organization_id,d.campaign_id,d.delivery_id,d.recipient_key,d.recipient_type,
    d.site_id,d.site_name,d.site_country,d.site_province,d.locality,d.department,d.age_band,d.transport,d.cohort_sent_at,
    COALESCE(bool_or(e.event_type='open'),false) AS pixel_opened,
    COALESCE(bool_or(e.event_type IN ('open','click')),false) AS opened,
    COALESCE(bool_or(e.event_type='click'),false) AS clicked
  FROM cohort d LEFT JOIN es e
    ON (e.organization_id,e.campaign_id,e.delivery_id)=(d.organization_id,d.campaign_id,d.delivery_id)
  GROUP BY d.organization_id,d.campaign_id,d.delivery_id,d.recipient_key,d.recipient_type,
    d.site_id,d.site_name,d.site_country,d.site_province,d.locality,d.department,d.age_band,d.transport,d.cohort_sent_at
), counts AS (
  SELECT organization_id,campaign_id,recipient_type,count(*) AS envios,
    count(DISTINCT nullif(recipient_key,'')) AS n,
    count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE opened) AS aperturas,
    count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE clicked) AS clics,
    count(DISTINCT nullif(recipient_key,'')) FILTER(WHERE opened AND NOT pixel_opened) AS inferidas,
    count(*) FILTER(WHERE nullif(recipient_key,'') IS NULL) AS sin_identidad
  FROM flags GROUP BY organization_id,campaign_id,recipient_type
), rates AS (
  SELECT *, CASE WHEN n>0 THEN LEAST(100.0,GREATEST(0.0,round(clics*100.0/n,2))) END AS tasa_clic,
    CASE WHEN n>0 THEN LEAST(100.0,GREATEST(0.0,round(aperturas*100.0/n,2))) END AS tasa_apertura,
    (clics>aperturas OR aperturas>n OR sin_identidad>0) AS inconsistencia
  FROM counts
)
