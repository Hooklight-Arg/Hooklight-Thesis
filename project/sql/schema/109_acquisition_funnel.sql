BEGIN;

-- Missing events only: hourly counts, never a second copy of a lead or analysis.
CREATE TABLE funnel_counters (
    bucket timestamptz NOT NULL,
    event text NOT NULL,
    product text NOT NULL,
    total bigint NOT NULL CHECK (total > 0),
    PRIMARY KEY (bucket,event,product),
    CHECK ((event='visit' AND product='web') OR
           (event='limit' AND product IN ('verify','guard')) OR
           (event='security_limit' AND product='verify'))
);
REVOKE ALL ON funnel_counters FROM PUBLIC, hooklight_rls_runtime;

-- A reference/classification on the existing quota account, not duplicated usage.
-- Legacy rows remain unknown until a real consultation supplies its audience.
ALTER TABLE verify_accounts ADD COLUMN audience text NOT NULL DEFAULT 'legacy'
    CHECK (audience IN ('legacy','anonymous','account'));
ALTER TABLE verify_accounts ADD COLUMN subscriber_id uuid REFERENCES entitlement_subscribers(id) ON DELETE SET NULL;
CREATE INDEX verify_accounts_subscriber_idx ON verify_accounts(subscriber_id) WHERE subscriber_id IS NOT NULL;

CREATE VIEW funnel_person_activity AS
SELECT s.user_id, 'verify'::text AS product, v.created_at AS occurred_at
FROM verify_consultations v JOIN verify_accounts a ON a.visitor_hash=v.visitor_hash
JOIN entitlement_subscribers s ON s.id=a.subscriber_id WHERE s.user_id IS NOT NULL
UNION ALL
SELECT s.user_id, 'guard', g.created_at
FROM personal_guard_analyses g JOIN entitlement_subscribers s ON s.id=g.subscriber_id
WHERE s.user_id IS NOT NULL;
REVOKE ALL ON funnel_person_activity FROM PUBLIC, hooklight_rls_runtime;

CREATE VIEW funnel_events AS
SELECT bucket AS occurred_at, event AS stage, product, total FROM funnel_counters
UNION ALL
SELECT v.created_at, 'anonymous_trial', 'verify', 1
FROM verify_consultations v JOIN verify_accounts a USING(visitor_hash)
WHERE a.audience='anonymous'
UNION ALL
SELECT created_at, 'registration', 'account', 1 FROM app_users
WHERE oidc_issuer LIKE 'hooklight-self-service-%'
UNION ALL
SELECT min(a.occurred_at), 'activation', 'account', 1 FROM funnel_person_activity a
JOIN app_users u ON u.id=a.user_id WHERE u.oidc_issuer LIKE 'hooklight-self-service-%' GROUP BY a.user_id
UNION ALL
SELECT created_at, 'lead', 'contact', 1 FROM public_contact_leads WHERE need<>'privacy';
-- Only aggregate rows leave the database, including when Grafana uses Explore.
CREATE VIEW funnel_daily_totals AS
SELECT (occurred_at AT TIME ZONE 'UTC')::date AS day, stage, product, sum(total)::bigint AS total
FROM funnel_events GROUP BY 1,2,3;
REVOKE ALL ON funnel_events, funnel_daily_totals FROM PUBLIC, hooklight_rls_runtime;

CREATE FUNCTION hooklight_funnel_totals(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(stage text, product text, total bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT stage,product,sum(total)::bigint FROM public.funnel_events
    WHERE occurred_at>=start_at AND occurred_at<end_at GROUP BY stage,product
$$;

CREATE FUNCTION hooklight_funnel_conversion(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(registrations bigint, contacted bigint, conversion_percent numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH cohort AS (
        SELECT u.id, EXISTS(SELECT 1 FROM public.public_contact_leads l
            WHERE lower(l.email)=lower(u.email) AND l.created_at>=u.created_at
            AND l.created_at<end_at AND l.need<>'privacy') AS converted
        FROM public.app_users u WHERE u.oidc_issuer LIKE 'hooklight-self-service-%'
        AND u.created_at>=start_at AND u.created_at<end_at
    )
    SELECT count(*),count(*) FILTER (WHERE converted),
        round(100.0*count(*) FILTER (WHERE converted)/nullif(count(*),0),2) FROM cohort
$$;

CREATE FUNCTION hooklight_funnel_usage(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(product text, active_users bigint, consultations numeric,
              mean_per_user numeric, median_per_user numeric, p95_per_user numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH per_person AS (
        SELECT product,user_id,count(*) AS uses FROM public.funnel_person_activity
        WHERE occurred_at>=start_at AND occurred_at<end_at GROUP BY product,user_id
    )
    SELECT product,count(*),sum(uses),round(avg(uses),2),
        percentile_cont(0.5) WITHIN GROUP (ORDER BY uses)::numeric,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY uses)::numeric
    FROM per_person GROUP BY product HAVING count(*)>=5
$$;
REVOKE ALL ON FUNCTION hooklight_funnel_totals(timestamptz,timestamptz),
    hooklight_funnel_conversion(timestamptz,timestamptz),
    hooklight_funnel_usage(timestamptz,timestamptz) FROM PUBLIC, hooklight_rls_runtime;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hooklight_funnel_reader') THEN
        CREATE ROLE hooklight_funnel_reader NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO hooklight_funnel_reader;
GRANT SELECT ON funnel_daily_totals TO hooklight_funnel_reader;
GRANT EXECUTE ON FUNCTION hooklight_funnel_totals(timestamptz,timestamptz),
    hooklight_funnel_conversion(timestamptz,timestamptz),
    hooklight_funnel_usage(timestamptz,timestamptz) TO hooklight_funnel_reader;
COMMENT ON TABLE funnel_counters IS 'Eventos faltantes del embudo; contadores horarios sin identificadores.';
COMMIT;
