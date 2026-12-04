BEGIN;

CREATE FUNCTION hooklight_funnel_journey_product(start_at timestamptz,end_at timestamptz,selected_product text)
RETURNS TABLE(step integer,stage text,persons bigint,previous_persons bigint,
              pass_percent numeric,initial_percent numeric,lost_persons bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH registered AS (
        SELECT id,email,created_at FROM public.app_users
        WHERE oidc_issuer LIKE 'hooklight-self-service-%' AND created_at>=start_at AND created_at<end_at
    ), consulted AS (
        SELECT r.id,r.email,q.at FROM registered r CROSS JOIN LATERAL (
            SELECT min(a.occurred_at) AS at FROM public.funnel_person_activity a
            WHERE a.user_id=r.id AND a.occurred_at>=r.created_at AND a.occurred_at<end_at
              AND (selected_product='all' OR a.product=selected_product)
        ) q WHERE q.at IS NOT NULL
    ), interested AS (
        SELECT c.id FROM consulted c WHERE EXISTS (
            SELECT 1 FROM public.public_contact_leads l WHERE lower(l.email)=lower(c.email)
              AND l.need<>'privacy' AND l.created_at>=c.at AND l.created_at<end_at
        )
    ), counts AS (
        SELECT (SELECT count(*) FROM registered) AS registered,
               (SELECT count(*) FROM consulted) AS consulted,
               (SELECT count(*) FROM interested) AS interested
        WHERE selected_product IN ('all','verify','guard') AND start_at<end_at
    )
    SELECT v.step,v.stage,v.persons,v.previous_persons,
        round(v.persons*100.0/nullif(v.previous_persons,0),2),
        round(v.persons*100.0/nullif(c.registered,0),2),v.previous_persons-v.persons
    FROM counts c CROSS JOIN LATERAL (VALUES
        (1,'visited'::text,NULL::bigint,NULL::bigint),
        (2,'registered',c.registered,NULL::bigint),
        (3,'consulted',c.consulted,c.registered),
        (4,'interested',c.interested,c.consulted)
    ) v(step,stage,persons,previous_persons) ORDER BY v.step
$$;

CREATE FUNCTION hooklight_funnel_trends(start_at timestamptz,end_at timestamptz,selected_product text)
RETURNS TABLE(metric text,current_value numeric,previous_value numeric,change_percent numeric,direction text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH current_period AS (
        SELECT * FROM public.hooklight_funnel_journey_product(start_at,end_at,selected_product)
    ), previous_period AS (
        SELECT * FROM public.hooklight_funnel_journey_product(start_at-(end_at-start_at),start_at,selected_product)
    ), measurements AS (
        SELECT 'registrations'::text AS metric,c.persons::numeric AS current_value,p.persons::numeric AS previous_value
        FROM current_period c JOIN previous_period p USING(step) WHERE c.step=2
        UNION ALL
        SELECT 'conversion',c.persons*100.0/nullif(cr.persons,0),p.persons*100.0/nullif(pr.persons,0)
        FROM current_period c JOIN previous_period p USING(step)
        CROSS JOIN current_period cr CROSS JOIN previous_period pr
        WHERE c.step=4 AND cr.step=2 AND pr.step=2
    )
    SELECT metric,round(current_value,2),round(previous_value,2),
        round((current_value-previous_value)*100.0/nullif(previous_value,0),2),
        CASE WHEN current_value IS NULL OR previous_value IS NULL THEN 'unknown'
             WHEN current_value>previous_value THEN 'up' WHEN current_value<previous_value THEN 'down'
             ELSE 'same' END FROM measurements
$$;

REVOKE ALL ON FUNCTION hooklight_funnel_journey_product(timestamptz,timestamptz,text),
    hooklight_funnel_trends(timestamptz,timestamptz,text) FROM PUBLIC,hooklight_rls_runtime;
GRANT EXECUTE ON FUNCTION hooklight_funnel_journey_product(timestamptz,timestamptz,text),
    hooklight_funnel_trends(timestamptz,timestamptz,text) TO hooklight_funnel_reader;
COMMIT;
