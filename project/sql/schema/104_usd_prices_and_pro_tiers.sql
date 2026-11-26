SELECT pg_advisory_xact_lock(681102);

ALTER TABLE entitlement_plans ADD COLUMN price_usd numeric(12,2)
    CHECK (price_usd >= 0 AND price_usd <> 'NaN'::numeric);

UPDATE entitlement_plans
SET price_usd = CASE code WHEN 'free' THEN 0.00 WHEN 'plus' THEN 10.00 END,
    revision = revision + 1
WHERE code IN ('free', 'plus');

CREATE TABLE entitlement_plan_price_tiers (
    plan_code text NOT NULL REFERENCES entitlement_plans(code) CHECK (plan_code = 'pro'),
    min_personas integer NOT NULL CHECK (min_personas > 0),
    max_personas integer CHECK (max_personas >= min_personas),
    base_usd numeric(12,2) NOT NULL CHECK (base_usd >= 0 AND base_usd <> 'NaN'::numeric),
    adicional_por_persona numeric(12,2) NOT NULL DEFAULT 0
        CHECK (adicional_por_persona >= 0 AND adicional_por_persona <> 'NaN'::numeric),
    umbral_adicional integer CHECK (umbral_adicional >= 0),
    PRIMARY KEY (plan_code, min_personas),
    CHECK ((adicional_por_persona = 0 AND umbral_adicional IS NULL)
        OR (adicional_por_persona > 0 AND umbral_adicional IS NOT NULL)),
    EXCLUDE USING gist (int8range(min_personas::bigint, max_personas::bigint, '[]') WITH &&)
);

REVOKE ALL ON entitlement_plan_price_tiers FROM PUBLIC, hooklight_rls_runtime;

INSERT INTO entitlement_plan_price_tiers
    (plan_code, min_personas, max_personas, base_usd, adicional_por_persona, umbral_adicional)
VALUES ('pro', 1, 10, 25.00, 0.00, NULL), ('pro', 11, 50, 49.00, 0.00, NULL),
       ('pro', 51, 100, 99.00, 0.00, NULL), ('pro', 101, NULL, 99.00, 2.00, 100);
