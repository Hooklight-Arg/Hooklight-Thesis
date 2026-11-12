-- P2 addenda: automatic defaults are applied once by entitlements_migration.py.
BEGIN;
ALTER TABLE entitlement_audit ALTER COLUMN actor_user_id DROP NOT NULL;
ALTER TABLE entitlement_audit ADD COLUMN IF NOT EXISTS actor_kind text NOT NULL DEFAULT 'user';
ALTER TABLE entitlement_audit ADD COLUMN IF NOT EXISTS migration_key text;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='entitlement_audit_actor_kind') THEN
  ALTER TABLE entitlement_audit ADD CONSTRAINT entitlement_audit_actor_kind
   CHECK((actor_kind='user' AND actor_user_id IS NOT NULL) OR (actor_kind='system' AND actor_user_id IS NULL));
 END IF;
END $$;
CREATE TABLE IF NOT EXISTS entitlement_migrations (
 migration_key text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now(),
 summary jsonb NOT NULL
);
REVOKE ALL ON entitlement_migrations FROM PUBLIC,hooklight_rls_runtime;
CREATE OR REPLACE FUNCTION hooklight_entitlement_audit_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Entitlement audit is append-only' USING ERRCODE='42501'; END $$;
DROP TRIGGER IF EXISTS immutable_entitlement_audit ON entitlement_audit;
CREATE TRIGGER immutable_entitlement_audit BEFORE UPDATE OR DELETE OR TRUNCATE ON entitlement_audit
 FOR EACH STATEMENT EXECUTE FUNCTION hooklight_entitlement_audit_immutable();
DROP TRIGGER IF EXISTS immutable_entitlement_migrations ON entitlement_migrations;
CREATE TRIGGER immutable_entitlement_migrations BEFORE UPDATE OR DELETE OR TRUNCATE ON entitlement_migrations
 FOR EACH STATEMENT EXECUTE FUNCTION hooklight_entitlement_audit_immutable();
COMMIT;
