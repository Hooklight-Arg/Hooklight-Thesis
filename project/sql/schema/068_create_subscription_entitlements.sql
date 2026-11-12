-- Candidate only. Explicit subscription enrollment; no inference from memberships.
BEGIN;
CREATE TABLE IF NOT EXISTS entitlement_products (
 code text PRIMARY KEY CHECK(code IN ('verify','guard','simulation','academy','metrics','partners')),
 name text NOT NULL, description text NOT NULL, enabled boolean NOT NULL DEFAULT true,
 revision integer NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS entitlement_plans (
 code text PRIMARY KEY CHECK(code IN ('free','plus','pro','clients')),
 name text NOT NULL, audience text NOT NULL CHECK(audience IN ('person','company','partner')),
 price_ars integer CHECK(price_ars>=0), billing_note text NOT NULL,
 verify_limit integer NOT NULL CHECK(verify_limit BETWEEN 1 AND 10000),
 verify_window_hours integer NOT NULL CHECK(verify_window_hours BETWEEN 1 AND 8760),
 revision integer NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS entitlement_plan_products (
 plan_code text NOT NULL REFERENCES entitlement_plans(code),
 product_code text NOT NULL REFERENCES entitlement_products(code), PRIMARY KEY(plan_code,product_code)
);
CREATE TABLE IF NOT EXISTS entitlement_subscribers (
 id uuid PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('person','company','partner')),
 user_id uuid UNIQUE REFERENCES app_users(id), organization_id uuid UNIQUE REFERENCES organizations(id),
 plan_code text REFERENCES entitlement_plans(code), active boolean NOT NULL DEFAULT true,
 revision integer NOT NULL DEFAULT 1, updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK((kind='person' AND user_id IS NOT NULL AND organization_id IS NULL)
    OR (kind IN ('company','partner') AND organization_id IS NOT NULL AND user_id IS NULL))
);
ALTER TABLE organization_entitlements ADD COLUMN IF NOT EXISTS subscription_id uuid UNIQUE REFERENCES entitlement_subscribers(id);
CREATE TABLE IF NOT EXISTS entitlement_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor_user_id uuid NOT NULL REFERENCES app_users(id), action text NOT NULL,
 resource text NOT NULL, before_value jsonb, after_value jsonb,
 reason text NOT NULL CHECK(length(reason)>=3), occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS personal_guard_analyses (
 id uuid PRIMARY KEY, subscriber_id uuid NOT NULL REFERENCES entitlement_subscribers(id),
 content_hash text NOT NULL, risk_level text NOT NULL, risk_score integer NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON personal_guard_analyses FROM PUBLIC,hooklight_rls_runtime;
REVOKE ALL ON entitlement_products,entitlement_plans,entitlement_plan_products,entitlement_subscribers,entitlement_audit FROM PUBLIC;
REVOKE ALL ON entitlement_products,entitlement_plans,entitlement_plan_products,entitlement_subscribers,entitlement_audit FROM hooklight_rls_runtime;
INSERT INTO entitlement_products(code,name,description) VALUES
 ('verify','Verificación','Consultas manuales de mensajes y enlaces sospechosos.'),
 ('guard','Guard','Análisis voluntario del correo seleccionado en Gmail.'),
 ('simulation','Simulación','Campañas de phishing controladas y autorizadas.'),
 ('academy','Formación / Academia','Ejercicios y capacitación según el riesgo.'),
 ('metrics','Métricas e informes','Resultados, evolución e informe final.'),
 ('partners','Operación partners','Clientes, equipos y alcances separados.') ON CONFLICT DO NOTHING;
INSERT INTO entitlement_plans VALUES
 ('free','Gratis','person',0,'Para siempre',1,168,1),
 ('plus','Plus','person',15000,'ARS / mes · estimativo',120,24,1),
 ('pro','Pro','company',30000,'ARS / mes · desde',120,24,1),
 ('clients','Clientes','partner',NULL,'A consultar',120,24,1) ON CONFLICT DO NOTHING;
INSERT INTO entitlement_plan_products VALUES
 ('free','verify'),('plus','verify'),('plus','guard'),
 ('pro','verify'),('pro','guard'),('pro','simulation'),('pro','academy'),('pro','metrics'),
 ('clients','verify'),('clients','guard'),('clients','simulation'),('clients','academy'),('clients','metrics'),('clients','partners')
 ON CONFLICT DO NOTHING;

-- Legacy boolean remains a projection for old readers, never independent authority
-- for an explicitly enrolled subscription. This also blocks old Guard toggles.
CREATE OR REPLACE FUNCTION hooklight_subscription_guard(sid uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,public AS $$
 SELECT EXISTS(SELECT 1 FROM entitlement_subscribers s
 JOIN entitlement_plan_products pp ON pp.plan_code=s.plan_code AND pp.product_code='guard'
 JOIN entitlement_products p ON p.code=pp.product_code AND p.enabled
 WHERE s.id=sid AND s.active)
$$;
REVOKE ALL ON FUNCTION hooklight_subscription_guard(uuid) FROM PUBLIC;
CREATE OR REPLACE FUNCTION hooklight_entitlement_projection() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
 SELECT id INTO NEW.subscription_id FROM entitlement_subscribers WHERE organization_id=NEW.organization_id;
 IF NEW.subscription_id IS NOT NULL THEN NEW.email_analysis_enabled=hooklight_subscription_guard(NEW.subscription_id); END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS subscription_guard_projection ON organization_entitlements;
CREATE TRIGGER subscription_guard_projection BEFORE INSERT OR UPDATE ON organization_entitlements
 FOR EACH ROW EXECUTE FUNCTION hooklight_entitlement_projection();
REVOKE ALL ON FUNCTION hooklight_entitlement_projection() FROM PUBLIC;
COMMIT;
