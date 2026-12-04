BEGIN;

-- The API stops connecting as the database superuser.
--
-- hooklight_app_runtime is the login role of the API. It owns no table, holds no
-- superuser, CREATEROLE, CREATEDB or REPLICATION power, and has no BYPASSRLS:
-- by default every query it runs is held to the per-organization policies.
--
-- hooklight_system_runtime is the only role here with BYPASSRLS. It cannot log
-- in. The API code opts into it explicitly (admin_audit.system_connect) only
-- where it has to work across organizations: sign-in, webhooks, workers and
-- platform administration.
--
-- Migrations keep running as the owner. The deployment turns on LOGIN and sets
-- the password of hooklight_app_runtime; this file never holds a credential.
DO $$
BEGIN
  CREATE ROLE hooklight_app_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT NOBYPASSRLS;
EXCEPTION WHEN duplicate_object THEN
  ALTER ROLE hooklight_app_runtime NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION INHERIT NOBYPASSRLS;
END $$;

DO $$
BEGIN
  CREATE ROLE hooklight_system_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT BYPASSRLS;
EXCEPTION WHEN duplicate_object THEN
  ALTER ROLE hooklight_system_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT BYPASSRLS;
END $$;

DO $$
DECLARE scoped text;
BEGIN
  FOREACH scoped IN ARRAY ARRAY['hooklight_system_runtime','hooklight_rls_runtime','hooklight_research_runtime','hooklight_system_data_reader','hooklight_funnel_reader'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = scoped) THEN
      EXECUTE format('GRANT %I TO hooklight_app_runtime', scoped);
    END IF;
  END LOOP;
END $$;

DO $$
DECLARE runtime text;
BEGIN
  FOREACH runtime IN ARRAY ARRAY['hooklight_app_runtime','hooklight_system_runtime'] LOOP
    EXECUTE format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO %I', current_database(), runtime);
    EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', runtime);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO %I', runtime);
    EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO %I', runtime);
    EXECUTE format('GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO %I', runtime);
    EXECUTE format('GRANT USAGE ON SCHEMA hooklight_data TO %I', runtime);
    EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA hooklight_data TO %I', runtime);
    -- Objects that later migrations create get the same privileges.
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I', runtime);
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO %I', runtime);
    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO %I', runtime);
  END LOOP;
END $$;

COMMIT;
