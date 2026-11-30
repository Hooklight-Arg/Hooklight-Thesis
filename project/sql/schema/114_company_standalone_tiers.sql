BEGIN;
SELECT pg_advisory_xact_lock(681102);
-- Enterprise offers follow the same boundaries as Pro; personal packs stay separate.
CREATE TABLE entitlement_company_product_prices (
 plan_code text NOT NULL DEFAULT 'pro' CHECK(plan_code='pro'),
 min_personas integer NOT NULL,
 product_code text NOT NULL REFERENCES entitlement_products(code)
   CHECK(product_code IN ('verify','guard','academy','simulation')),
 price_usd numeric(12,2) NOT NULL CHECK(price_usd>=0 AND price_usd<>'NaN'::numeric),
 PRIMARY KEY(plan_code,min_personas,product_code),
 FOREIGN KEY(plan_code,min_personas) REFERENCES entitlement_plan_price_tiers(plan_code,min_personas)
);
INSERT INTO entitlement_company_product_prices(min_personas,product_code,price_usd) VALUES
 (1,'verify',7),(1,'guard',7),(1,'academy',6),(1,'simulation',15),
 (11,'verify',14),(11,'guard',14),(11,'academy',12),(11,'simulation',30),
 (51,'verify',28),(51,'guard',28),(51,'academy',24),(51,'simulation',60);
REVOKE ALL ON entitlement_company_product_prices FROM PUBLIC,hooklight_rls_runtime;
COMMENT ON TABLE entitlement_company_product_prices IS 'Precios mensuales por equipo para ofertas comerciales; no concede cuotas ni activa productos. Desde 101 personas se solicita contacto.';
COMMIT;
