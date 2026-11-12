-- B12: explicit read scope, never a write policy or a tenant='*'.
-- The sole definer reads authority, not tenant content. API supplies the
-- authenticated actor in a transaction-local setting after JWT validation.
CREATE OR REPLACE FUNCTION hooklight_read_authority(target_organization UUID, requested_role TEXT)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS (
   SELECT 1 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
   WHERE u.id=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid
     AND u.is_active AND m.is_active AND m.role=requested_role
     AND (requested_role='platform_admin' OR m.organization_id=target_organization)
 )
$$;
REVOKE ALL ON FUNCTION hooklight_read_authority(UUID,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_read_authority(UUID,TEXT) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_global_read_allowed()
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY INVOKER
SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT current_setting('hooklight.read_scope',true)='global'
   AND public.hooklight_current_organization_id() IS NULL
   AND public.hooklight_read_authority(NULL,'platform_admin')
$$;
REVOKE ALL ON FUNCTION hooklight_global_read_allowed() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_global_read_allowed() TO hooklight_rls_runtime;

-- Deliberately enumerated inventory tables. No global participants, drafts,
-- artifacts, recipient sets, deliveries, events, guards, tokens or write grants.
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['organizations','organization_classifications','campaigns',
   'campaign_emails','campaign_email_revisions','campaign_revision_reviews',
   'security_audit_logs','intake_submissions','live_test_runs'] LOOP
   EXECUTE format('DROP POLICY IF EXISTS b12_global_read ON public.%I',t);
   EXECUTE format('CREATE POLICY b12_global_read ON public.%I FOR SELECT TO hooklight_rls_runtime USING ((SELECT public.hooklight_global_read_allowed()))',t);
 END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS b12_campaign_name ON campaigns(lower(name),id);
CREATE INDEX IF NOT EXISTS b12_email_name ON campaign_emails(lower(name),id);
CREATE INDEX IF NOT EXISTS b12_activity_page ON security_audit_logs(occurred_at DESC,id);
CREATE INDEX IF NOT EXISTS b12_intake_pending ON intake_submissions(operator_review_status,id);
CREATE INDEX IF NOT EXISTS b12_revision_review ON campaign_revision_reviews(revision_id,number DESC);
