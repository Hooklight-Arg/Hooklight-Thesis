-- Candidate migration: apply only during an approved installation.
BEGIN;
SELECT pg_advisory_xact_lock(681102);
CREATE TABLE entitlement_addon_products (
 code text PRIMARY KEY,
 name text NOT NULL,
 product_code text NOT NULL REFERENCES entitlement_products(code) CHECK(product_code IN ('verify','guard')),
 quota integer NOT NULL CHECK(quota > 0),
 window_months integer NOT NULL DEFAULT 1 CHECK(window_months=1),
 price_usd numeric(12,2) NOT NULL CHECK(price_usd>=0 AND price_usd<>'NaN'::numeric),
 price_ars integer CHECK(price_ars>=0),
 active boolean NOT NULL DEFAULT true
);
INSERT INTO entitlement_addon_products(code,name,product_code,quota,price_usd) VALUES
 ('verify_pack_30','Verify suelto','verify',30,5),
 ('guard_pack_60','Guard suelto','guard',60,6);
CREATE TABLE entitlement_subscriber_addons (
 id uuid PRIMARY KEY,
 subscriber_id uuid NOT NULL REFERENCES entitlement_subscribers(id) ON DELETE CASCADE,
 addon_code text NOT NULL REFERENCES entitlement_addon_products(code),
 quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 100),
 quota integer NOT NULL CHECK(quota>0),
 period_start timestamptz NOT NULL,
 period_end timestamptz NOT NULL,
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','cancelled')),
 auto_renew boolean NOT NULL DEFAULT true,
 CHECK(period_end=period_start+interval '1 month')
);
CREATE INDEX subscriber_addons_owner ON entitlement_subscriber_addons(subscriber_id,status);
-- The original period is the billing anchor. Reads derive each calendar month
-- from that anchor (including Jan 31), without jobs, writes, or accumulated drift.
CREATE FUNCTION hooklight_addon_periods(owner_id uuid, at_time timestamptz DEFAULT now())
RETURNS TABLE(id uuid,product_code text,quota integer,period_start timestamptz,period_end timestamptz)
LANGUAGE sql STABLE SET search_path=pg_catalog,public SET timezone='UTC' AS $$
 SELECT a.id,p.product_code,a.quota,b.start_at,
        a.period_start+make_interval(months=>b.n+1)
 FROM entitlement_subscriber_addons a
 JOIN entitlement_addon_products p ON p.code=a.addon_code AND p.active
 JOIN entitlement_subscribers s ON s.id=a.subscriber_id AND s.active AND s.plan_code IS NOT NULL
 CROSS JOIN LATERAL (SELECT ((extract(year FROM at_time)-extract(year FROM a.period_start))*12
                           +extract(month FROM at_time)-extract(month FROM a.period_start))::integer AS n) m
 CROSS JOIN LATERAL (SELECT m.n-CASE WHEN a.period_start+make_interval(months=>m.n)>at_time THEN 1 ELSE 0 END AS n) adjusted
 CROSS JOIN LATERAL (SELECT adjusted.n,a.period_start+make_interval(months=>adjusted.n) AS start_at) b
 WHERE a.subscriber_id=owner_id AND a.status='active'
   AND a.period_start<=at_time AND at_time<a.period_start+make_interval(months=>b.n+1)
   AND (a.auto_renew OR at_time<a.period_end)
$$;
CREATE TABLE entitlement_addon_usage (
 product_code text NOT NULL CHECK(product_code IN ('verify','guard')),
 usage_id uuid NOT NULL,
 addon_id uuid NOT NULL REFERENCES entitlement_subscriber_addons(id) ON DELETE CASCADE,
 period_start timestamptz NOT NULL,
 PRIMARY KEY(product_code,usage_id)
);
CREATE INDEX addon_usage_period ON entitlement_addon_usage(addon_id,period_start);
ALTER TABLE public_contact_leads ADD COLUMN addon_selection jsonb NOT NULL DEFAULT '{}';
REVOKE ALL ON entitlement_addon_products,entitlement_subscriber_addons,entitlement_addon_usage FROM PUBLIC,hooklight_rls_runtime;
REVOKE ALL ON FUNCTION hooklight_addon_periods(uuid,timestamptz) FROM PUBLIC,hooklight_rls_runtime;
COMMENT ON TABLE entitlement_subscriber_addons IS 'Habilitación administrativa auditada. Un pedido de contacto nunca activa cuota ni cobra.';
COMMIT;
