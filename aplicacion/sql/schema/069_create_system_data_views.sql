-- LOCAL system-data viewer: approved installation, 2026-11-02.
-- Provision the dedicated LOGIN separately; the application never uses the migration owner.
-- The seven views expose explicit projections. No emails, passwords, tokens,
-- OIDC identifiers, message bodies, raw audit JSON or research documents.
BEGIN;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hooklight_system_data_reader') THEN
  CREATE ROLE hooklight_system_data_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
 END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS hooklight_data;
REVOKE ALL ON SCHEMA hooklight_data FROM PUBLIC;
GRANT USAGE ON SCHEMA hooklight_data TO hooklight_system_data_reader;

CREATE OR REPLACE VIEW hooklight_data.organizations WITH (security_barrier=true) AS
 SELECT o.id::text AS id,o.name AS nombre,o.industry AS sector,o.province AS provincia,
 CASE WHEN cl.deleted_at IS NOT NULL THEN 'trash' WHEN cl.archived THEN 'archived' ELSE 'current' END AS estado,
 COALESCE(r.state,'pending') AS revision,o.created_at AS fecha,
 (SELECT count(*) FROM public.campaigns c WHERE c.organization_id=o.id) AS campanas,
 (SELECT count(*) FROM public.participants p WHERE p.organization_id=o.id) AS destinatarios
 FROM public.organizations o LEFT JOIN public.organization_classifications cl ON cl.organization_id=o.id
 LEFT JOIN public.organization_reviews r ON r.organization_id=o.id WHERE cl.purged_at IS NULL;
CREATE OR REPLACE VIEW hooklight_data.campaigns WITH (security_barrier=true) AS
 SELECT c.id,c.name AS nombre,o.name AS organizacion,c.status AS estado,
 c.created_at AT TIME ZONE 'UTC' AS fecha,c.start_date AS inicio,c.end_date AS fin,
 c.execution_mode AS modo,c.difficulty AS dificultad
 FROM public.campaigns c LEFT JOIN public.organizations o ON o.id=c.organization_id;
CREATE OR REPLACE VIEW hooklight_data.recipients WITH (security_barrier=true) AS
 SELECT p.id::text AS id,'Destinatario '||left(p.id::text,8) AS nombre,o.name AS organizacion,
 CASE WHEN p.is_active THEN 'active' ELSE 'inactive' END AS estado,
 p.created_at AT TIME ZONE 'UTC' AS fecha,p.recipient_type AS tipo,p.area
 FROM public.participants p LEFT JOIN public.organizations o ON o.id=p.organization_id;
CREATE OR REPLACE VIEW hooklight_data.brands WITH (security_barrier=true) AS
 SELECT b.id::text AS id,b.canonical_name AS nombre,b.enrichment_status AS estado,
 b.created_at AS fecha,b.sector,b.scope AS alcance,b.official_website AS sitio
 FROM public.brand_catalog b;
CREATE OR REPLACE VIEW hooklight_data.references WITH (security_barrier=true) AS
 SELECT r.id::text AS id,b.canonical_name AS nombre,
 COALESCE(rv.decision,'pending') AS estado,r.captured_at AS fecha,
 b.canonical_name AS marca,rv.reviewed_at AS revisada
 FROM public.brand_phishing_references r JOIN public.brand_catalog b ON b.id=r.brand_id
 LEFT JOIN LATERAL (SELECT decision,reviewed_at FROM public.brand_reference_reviews v
  WHERE v.reference_id=r.id ORDER BY v.number DESC LIMIT 1) rv ON true;
CREATE OR REPLACE VIEW hooklight_data.users WITH (security_barrier=true) AS
 SELECT u.id::text AS id,'Usuario '||left(u.id::text,8) AS nombre,
 CASE WHEN u.is_active THEN 'active' ELSE 'inactive' END AS estado,u.created_at AS fecha,
 COALESCE((SELECT string_agg(DISTINCT m.role,', ' ORDER BY m.role)
  FROM public.organization_memberships m WHERE m.user_id=u.id AND m.is_active),'Sin membresía activa') AS roles
 FROM public.app_users u;
CREATE OR REPLACE VIEW hooklight_data.activity WITH (security_barrier=true) AS
 SELECT a.id::text AS id,a.action AS nombre,'recorded'::text AS estado,a.occurred_at AS fecha,
 o.name AS organizacion,a.actor_role AS rol,a.resource_type AS recurso
 FROM public.security_audit_logs a LEFT JOIN public.organizations o ON o.id=a.organization_id;

REVOKE ALL ON ALL TABLES IN SCHEMA hooklight_data FROM PUBLIC,hooklight_system_data_reader;
GRANT SELECT ON hooklight_data.organizations,hooklight_data.campaigns,hooklight_data.recipients,
 hooklight_data.brands,hooklight_data.references,hooklight_data.users,hooklight_data.activity
 TO hooklight_system_data_reader;
ALTER ROLE hooklight_system_data_reader SET default_transaction_read_only=on;
ALTER ROLE hooklight_system_data_reader SET statement_timeout='5s';
ALTER ROLE hooklight_system_data_reader SET search_path=pg_catalog,hooklight_data;
COMMIT;
