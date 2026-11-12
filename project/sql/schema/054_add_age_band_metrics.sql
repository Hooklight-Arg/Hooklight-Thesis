-- New intake accepts bands only. Preserve historical authorizations and resolve
-- old numeric values on read; never rewrite signed source documents.
CREATE OR REPLACE FUNCTION public.hooklight_age_band(value TEXT) RETURNS TEXT
LANGUAGE SQL IMMUTABLE PARALLEL SAFE AS $$
 SELECT CASE
   WHEN value IN ('18-25','26-35','36-45','46-55','56+') THEN value
   WHEN value ~ '^[0-9]{1,3}$' THEN CASE
     WHEN value::int BETWEEN 18 AND 25 THEN '18-25'
     WHEN value::int BETWEEN 26 AND 35 THEN '26-35'
     WHEN value::int BETWEEN 36 AND 45 THEN '36-45'
     WHEN value::int BETWEEN 46 AND 55 THEN '46-55'
     WHEN value::int BETWEEN 56 AND 100 THEN '56+'
   END
 END;
$$;

-- No names or addresses are exposed by the aggregate projection.
CREATE OR REPLACE VIEW public.anonymized_age_metrics WITH (security_invoker=true) AS
SELECT c.organization_id,e.campaign_id,
 COALESCE(public.hooklight_age_band(p.age_range),'Sin informar') AS age_band,
 COUNT(DISTINCT e.user_id) FILTER (WHERE e.event_type='sent') AS sent_users,
 COUNT(DISTINCT e.user_id) FILTER (WHERE e.event_type IN ('open','click')) AS open_users,
 COUNT(DISTINCT e.user_id) FILTER (WHERE e.event_type='click') AS click_users
FROM public.events e
JOIN public.participants p ON p.id=e.user_id
JOIN public.campaigns c ON c.id=e.campaign_id AND c.organization_id=p.organization_id
WHERE COALESCE(p.recipient_type,'individual')='individual'
GROUP BY c.organization_id,e.campaign_id,COALESCE(public.hooklight_age_band(p.age_range),'Sin informar');
GRANT SELECT ON public.anonymized_age_metrics TO hooklight_rls_runtime;
