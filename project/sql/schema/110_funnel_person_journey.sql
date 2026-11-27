BEGIN;

-- Each measured step is a subset of the preceding one, with ordered timestamps.
-- Anonymous page counters cannot be joined to people: NULL means unknown, not 0.
CREATE FUNCTION hooklight_funnel_journey(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(step integer, stage text, persons bigint, previous_persons bigint, pass_percent numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH registered AS (
        SELECT u.id,u.email,u.created_at
        FROM public.app_users u
        WHERE u.oidc_issuer LIKE 'hooklight-self-service-%'
          AND u.created_at>=start_at AND u.created_at<end_at
    ), consulted AS (
        SELECT r.id,r.email,first_query.at
        FROM registered r CROSS JOIN LATERAL (
            SELECT min(a.occurred_at) AS at FROM public.funnel_person_activity a
            WHERE a.user_id=r.id AND a.occurred_at>=r.created_at AND a.occurred_at<end_at
        ) first_query WHERE first_query.at IS NOT NULL
    ), interested AS (
        SELECT c.id FROM consulted c WHERE EXISTS (
            SELECT 1 FROM public.public_contact_leads l
            WHERE lower(l.email)=lower(c.email) AND l.need<>'privacy'
              AND l.created_at>=c.at AND l.created_at<end_at
        )
    ), counts AS (
        SELECT (SELECT count(*) FROM registered) AS registered,
               (SELECT count(*) FROM consulted) AS consulted,
               (SELECT count(*) FROM interested) AS interested
    )
    SELECT v.step,v.stage,v.persons,v.previous_persons,
        round(v.persons*100.0/nullif(v.previous_persons,0),2)
    FROM counts c CROSS JOIN LATERAL (VALUES
        (1,'visited'::text,NULL::bigint,NULL::bigint),
        (2,'registered',c.registered,NULL::bigint),
        (3,'consulted',c.consulted,c.registered),
        (4,'interested',c.interested,c.consulted)
    ) v(step,stage,persons,previous_persons) ORDER BY v.step
$$;

CREATE FUNCTION hooklight_funnel_usage_simple(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(product text, average_per_person numeric, maximum_per_person bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH per_person AS (
        SELECT product,user_id,count(*) AS uses FROM public.funnel_person_activity
        WHERE occurred_at>=start_at AND occurred_at<end_at GROUP BY product,user_id
    )
    SELECT product,round(avg(uses),2),max(uses) FROM per_person
    GROUP BY product HAVING count(*)>=5
$$;

CREATE FUNCTION hooklight_funnel_registrations(start_at timestamptz, end_at timestamptz)
RETURNS TABLE(day timestamptz, registrations bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH days AS (
        SELECT generate_series((start_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date,
            ((end_at-interval '1 microsecond') AT TIME ZONE 'America/Argentina/Buenos_Aires')::date,
            interval '1 day')::date AS day WHERE start_at<end_at
    ), actual AS (
        SELECT (u.created_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date AS day,count(*) AS n
        FROM public.app_users u WHERE u.oidc_issuer LIKE 'hooklight-self-service-%'
          AND u.created_at>=start_at AND u.created_at<end_at GROUP BY 1
    )
    SELECT d.day::timestamp AT TIME ZONE 'America/Argentina/Buenos_Aires',coalesce(a.n,0)
    FROM days d LEFT JOIN actual a USING(day) ORDER BY d.day
$$;

REVOKE ALL ON FUNCTION hooklight_funnel_journey(timestamptz,timestamptz),
    hooklight_funnel_usage_simple(timestamptz,timestamptz),
    hooklight_funnel_registrations(timestamptz,timestamptz) FROM PUBLIC,hooklight_rls_runtime;
GRANT EXECUTE ON FUNCTION hooklight_funnel_journey(timestamptz,timestamptz),
    hooklight_funnel_usage_simple(timestamptz,timestamptz),
    hooklight_funnel_registrations(timestamptz,timestamptz) TO hooklight_funnel_reader;
COMMIT;
