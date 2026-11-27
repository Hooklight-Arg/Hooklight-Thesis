BEGIN;

-- Group people by their registration week, keeping the selected observation end.
-- A later contact still belongs to the person's registration week, not its own.
CREATE FUNCTION hooklight_funnel_weekly(start_at timestamptz,end_at timestamptz,selected_product text)
RETURNS TABLE(week timestamptz,registrations bigint,contacts bigint,conversion_percent numeric)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH weeks AS (
        SELECT generate_series(date_trunc('week',start_at AT TIME ZONE 'America/Argentina/Buenos_Aires'),
            date_trunc('week',(end_at-interval '1 microsecond') AT TIME ZONE 'America/Argentina/Buenos_Aires'),
            interval '1 week') AS week
        WHERE start_at<end_at AND selected_product IN ('all','verify','guard')
    ), registered AS (
        SELECT u.id,u.email,u.created_at,
            date_trunc('week',u.created_at AT TIME ZONE 'America/Argentina/Buenos_Aires') AS week
        FROM public.app_users u WHERE u.oidc_issuer LIKE 'hooklight-self-service-%'
          AND u.created_at>=start_at AND u.created_at<end_at
    ), observed AS (
        SELECT r.week,EXISTS (
            SELECT 1 FROM public.public_contact_leads l
            WHERE lower(l.email)=lower(r.email) AND l.need<>'privacy'
              AND l.created_at>=q.at AND l.created_at<end_at
        ) AS contacted
        FROM registered r CROSS JOIN LATERAL (
            SELECT min(a.occurred_at) AS at FROM public.funnel_person_activity a
            WHERE a.user_id=r.id AND a.occurred_at>=r.created_at AND a.occurred_at<end_at
              AND (selected_product='all' OR a.product=selected_product)
        ) q
    ), totals AS (
        SELECT week,count(*) AS registrations,count(*) FILTER (WHERE contacted) AS contacts
        FROM observed GROUP BY week
    )
    SELECT w.week AT TIME ZONE 'America/Argentina/Buenos_Aires',
        coalesce(t.registrations,0),coalesce(t.contacts,0),
        round(t.contacts*100.0/nullif(t.registrations,0),2)
    FROM weeks w LEFT JOIN totals t USING(week) ORDER BY w.week
$$;

REVOKE ALL ON FUNCTION hooklight_funnel_weekly(timestamptz,timestamptz,text) FROM PUBLIC,hooklight_rls_runtime;
GRANT EXECUTE ON FUNCTION hooklight_funnel_weekly(timestamptz,timestamptz,text) TO hooklight_funnel_reader;
COMMIT;
