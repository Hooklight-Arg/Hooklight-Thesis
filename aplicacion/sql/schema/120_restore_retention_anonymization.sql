BEGIN;

-- Daily anonymization of expired campaign data works again, also with the API
-- connected as hooklight_app_runtime (migration 119), and permanent deletion of
-- organizations with authority notices works again. Idempotent.
--
-- 1. retention_transactions.campaign_ids: migration 078 used CREATE TABLE IF NOT
--    EXISTS over the two-column table of 058, so databases built from the
--    migrations never got the column that hooklight_anonymize_expired writes.
ALTER TABLE retention_transactions ADD COLUMN IF NOT EXISTS campaign_ids text[];
UPDATE retention_transactions SET campaign_ids='{}' WHERE campaign_ids IS NULL;
ALTER TABLE retention_transactions ALTER COLUMN campaign_ids SET NOT NULL;

-- 2. Migration 090 replaced hooklight_campaign_edit_guard and
--    hooklight_execution_scope and dropped the retention exception that 078
--    had merged into them, so every expired (finished) campaign was rejected
--    with "La campaña terminó.". Merge the same scoped exception back. It only
--    opens inside the anonymization transaction, for the redaction columns of
--    the listed campaigns (hooklight_retention_update_allowed).
DO $merge$
DECLARE name text; definition text;
 guard constant text := ' IF TG_OP=''UPDATE'' AND public.hooklight_retention_update_allowed(TG_TABLE_NAME,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;';
BEGIN
 FOREACH name IN ARRAY ARRAY['hooklight_revision_immutable','hooklight_domain_draft_immutable',
  'hooklight_execution_scope','hooklight_protect_institutional_request','hooklight_campaign_edit_guard'] LOOP
  SELECT pg_get_functiondef(to_regprocedure('public.'||name||'()')) INTO STRICT definition;
  IF definition IS NULL OR strpos(definition,'hooklight_operational_delete')=0 THEN
   RAISE EXCEPTION 'Definición base inesperada para %',name;
  END IF;
  CONTINUE WHEN strpos(definition,guard)<>0;
  EXECUTE regexp_replace(definition,'\mBEGIN\M','BEGIN'||guard);
 END LOOP;
END
$merge$;

-- 3. The redaction witness no longer requires current_user=session_user. Since
--    119 the session belongs to hooklight_app_runtime and the owner's work runs
--    inside SECURITY DEFINER functions. What still holds: the current role must
--    act as the owner of retention_transactions (never a runtime role), and the
--    witness row must exist in this very transaction.
CREATE OR REPLACE FUNCTION hooklight_retention_write_allowed(old_row jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
 IF current_user IN ('hooklight_rls_runtime','hooklight_app_runtime','hooklight_system_runtime') OR NOT pg_has_role(current_user,
  (SELECT relowner FROM pg_class WHERE oid='public.retention_transactions'::regclass),'USAGE') THEN RETURN false; END IF;
 RETURN EXISTS(SELECT 1 FROM public.retention_transactions r WHERE r.transaction_id=txid_current()
  AND r.organization_id::text=old_row->>'organization_id');
END $$;

-- 4. Witness tables are written only by the owner's functions. Migration 119
--    granted DML on every public table to the runtime roles; take it back here.
DO $$
DECLARE runtime text; witness text;
BEGIN
 FOREACH runtime IN ARRAY ARRAY['hooklight_app_runtime','hooklight_system_runtime'] LOOP
  CONTINUE WHEN NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname=runtime);
  FOREACH witness IN ARRAY ARRAY['retention_transactions','organization_deletion_transactions','organization_deletion_migration_witness'] LOOP
   IF to_regclass('public.'||witness) IS NOT NULL THEN
    EXECUTE format('REVOKE ALL ON public.%I FROM %I',witness,runtime);
   END IF;
  END LOOP;
  EXECUTE format('REVOKE EXECUTE ON FUNCTION hooklight_anonymize_expired(timestamptz) FROM %I',runtime);
 END LOOP;
END $$;

-- 5. Entry point of the authenticated n8n maintenance endpoint. It runs as the
--    owner and always uses the server clock: the caller chooses neither the date
--    nor the campaigns. Eligibility stays in hooklight_retention_due (closed
--    campaigns past the authorized retention; never demonstration campaigns,
--    organizations with demonstration data, or archived/deleted organizations).
CREATE OR REPLACE FUNCTION hooklight_run_retention_maintenance() RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE owner_name text := (SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid='public.retention_transactions'::regclass);
BEGIN
 IF session_user::text NOT IN ('hooklight_app_runtime',owner_name) THEN
  RAISE EXCEPTION 'Maintenance session required' USING ERRCODE='42501'; END IF;
 RETURN public.hooklight_anonymize_expired(now());
END $$;

DO $$
DECLARE owner_name text := (SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid='public.retention_transactions'::regclass);
 caller text;
BEGIN
 EXECUTE format('ALTER FUNCTION hooklight_run_retention_maintenance() OWNER TO %I',owner_name);
 REVOKE ALL ON FUNCTION hooklight_run_retention_maintenance() FROM PUBLIC;
 FOREACH caller IN ARRAY ARRAY['hooklight_rls_runtime','hooklight_research_runtime','hooklight_system_data_reader','hooklight_funnel_reader','hooklight_app_runtime'] LOOP
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname=caller) THEN
   EXECUTE format('REVOKE ALL ON FUNCTION hooklight_run_retention_maintenance() FROM %I',caller);
  END IF;
 END LOOP;
 IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hooklight_system_runtime') THEN
  GRANT EXECUTE ON FUNCTION hooklight_run_retention_maintenance() TO hooklight_system_runtime;
 END IF;
END $$;

-- 6. Permanent deletion of an organization that received authority notices
--    failed: maintenance_authorization_scope (078) had no ON DELETE action, so
--    deleting the organization's authorizations hit the notices first. The
--    notices are an outgoing mail queue of that organization; the other key of
--    the same table already cascades from the campaign enrollment. Evidence of
--    the deletion stays in security_audit_logs.
ALTER TABLE campaign_authority_notifications DROP CONSTRAINT IF EXISTS maintenance_authorization_scope;
ALTER TABLE campaign_authority_notifications ADD CONSTRAINT maintenance_authorization_scope
 FOREIGN KEY(organization_id,authorization_id) REFERENCES organization_authorizations(organization_id,id) ON DELETE CASCADE;

COMMIT;
