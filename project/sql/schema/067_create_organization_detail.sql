-- Additive operator projections. Signed intake payloads and consent stay immutable.
CREATE UNIQUE INDEX IF NOT EXISTS organization_detail_intake_identity ON intake_submissions(organization_id,id);
CREATE UNIQUE INDEX IF NOT EXISTS organization_detail_campaign_identity ON campaigns(organization_id,id);
CREATE TABLE IF NOT EXISTS organization_operator_profiles (
 organization_id UUID PRIMARY KEY REFERENCES organizations(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL DEFAULT 0 CHECK(version>=0),
 data JSONB NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(data)='object'),
 updated_by UUID REFERENCES app_users(id), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS organization_simulation_requests (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 submission_id UUID PRIMARY KEY REFERENCES intake_submissions(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL DEFAULT 0 CHECK(version>=0),
 edits JSONB NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(edits)='object'),
 campaign_id TEXT REFERENCES campaigns(id) ON DELETE RESTRICT,
 updated_by UUID REFERENCES app_users(id), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 FOREIGN KEY(organization_id,submission_id) REFERENCES intake_submissions(organization_id,id),
 FOREIGN KEY(organization_id,campaign_id) REFERENCES campaigns(organization_id,id)
);
CREATE TABLE IF NOT EXISTS organization_pending_request_edits (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 submission_id UUID PRIMARY KEY REFERENCES institutional_requests(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL DEFAULT 0 CHECK(version>=0),
 edits JSONB NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(edits)='object'),
 updated_by UUID REFERENCES app_users(id),updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Never expose renewal capabilities or their token hashes to the runtime role.
CREATE OR REPLACE FUNCTION hooklight_organization_pending_requests(target UUID)
 RETURNS TABLE(organization_id UUID,id UUID,payload JSONB,state TEXT,version INTEGER,created_at TIMESTAMPTZ)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR current_setting('hooklight.read_scope',true) IS DISTINCT FROM 'global'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human administrator required' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT l.organization_id,r.id,r.payload,r.state,r.version,r.created_at FROM public.institutional_requests r
 JOIN public.authorization_renewal_links l ON l.request_id=r.id WHERE (target IS NULL OR l.organization_id=target)
 AND NOT EXISTS(SELECT 1 FROM public.intake_submissions i WHERE i.id=r.id);
END $$;
CREATE OR REPLACE FUNCTION hooklight_lock_organization_pending_request(target UUID,rid UUID,expected INTEGER)
 RETURNS VOID LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE actual INTEGER;
BEGIN
 PERFORM 1 FROM public.hooklight_organization_pending_requests(target) r WHERE r.id=rid;
 IF NOT FOUND THEN RAISE EXCEPTION 'Pending request unavailable' USING ERRCODE='40001'; END IF;
 SELECT version INTO actual FROM public.institutional_requests WHERE id=rid FOR UPDATE;
 IF actual IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Pending request changed' USING ERRCODE='40001'; END IF;
END $$;
REVOKE ALL ON FUNCTION hooklight_organization_pending_requests(UUID),hooklight_lock_organization_pending_request(UUID,UUID,INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_organization_pending_requests(UUID),hooklight_lock_organization_pending_request(UUID,UUID,INTEGER) TO hooklight_rls_runtime;
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['organization_operator_profiles','organization_simulation_requests','organization_pending_request_edits'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('DROP POLICY IF EXISTS operator_detail_read ON %I',t);
  EXECUTE format('CREATE POLICY operator_detail_read ON %I FOR SELECT TO hooklight_rls_runtime USING (public.hooklight_global_read_allowed() OR organization_id=public.hooklight_current_organization_id())',t);
  EXECUTE format('DROP POLICY IF EXISTS operator_detail_insert ON %I',t);
  EXECUTE format('CREATE POLICY operator_detail_insert ON %I FOR INSERT TO hooklight_rls_runtime WITH CHECK (organization_id=public.hooklight_current_organization_id())',t);
  EXECUTE format('DROP POLICY IF EXISTS operator_detail_update ON %I',t);
  EXECUTE format('CREATE POLICY operator_detail_update ON %I FOR UPDATE TO hooklight_rls_runtime USING (organization_id=public.hooklight_current_organization_id()) WITH CHECK (organization_id=public.hooklight_current_organization_id())',t);
 END LOOP;
END $$;

GRANT UPDATE(name,industry,country,province,department,corporate_domain,employee_count_estimate)
 ON organizations TO hooklight_rls_runtime;
-- Enforced on all tenant business writes, including old HTTP commands. No data
-- backfill; the migration is applied only to the isolated candidate before OK.
CREATE OR REPLACE FUNCTION hooklight_organization_detail_write_guard() RETURNS trigger
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE oid UUID; previous_oid UUID; blocked BOOLEAN;
BEGIN
 IF TG_TABLE_NAME='organizations' THEN
  oid:=CASE WHEN TG_OP='DELETE' THEN OLD.id ELSE NEW.id END;
  previous_oid:=CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.id END;
 ELSE
  oid:=CASE WHEN TG_OP='DELETE' THEN OLD.organization_id ELSE NEW.organization_id END;
  previous_oid:=CASE WHEN TG_OP='INSERT' THEN NULL ELSE OLD.organization_id END;
 END IF;
 -- Shared lock serializes writes with the directory's archive/restore update.
 FOR blocked IN SELECT archived OR deleted_at IS NOT NULL OR purged_at IS NOT NULL
  FROM public.organization_classifications WHERE organization_id IN (oid,previous_oid) FOR SHARE LOOP
  IF blocked THEN RAISE EXCEPTION 'Archived organization is read only' USING ERRCODE='42501'; END IF;
 END LOOP;
 IF TG_TABLE_NAME='campaigns' AND TG_OP='INSERT'
 AND current_setting('hooklight.organization_detail_enabled',true)='true'
 AND NOT EXISTS(SELECT 1 FROM public.organization_reviews WHERE organization_id=oid AND state='approved') THEN
  RAISE EXCEPTION 'Confirm organization data before creating campaign' USING ERRCODE='23514';
 END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
REVOKE ALL ON FUNCTION hooklight_organization_detail_write_guard() FROM PUBLIC,hooklight_rls_runtime;
DO $$ DECLARE t RECORD; BEGIN
 FOR t IN SELECT c.table_name FROM information_schema.columns c
  JOIN information_schema.tables x ON (x.table_schema,x.table_name)=(c.table_schema,c.table_name)
  WHERE c.table_schema='public' AND c.column_name='organization_id' AND x.table_type='BASE TABLE'
   AND c.table_name NOT IN ('organization_classifications','organization_classification_history',
    'security_audit_logs','individual_detail_access_logs','organization_directory_requests','manual_organization_requests')
  UNION SELECT 'organizations'
 LOOP
  EXECUTE format('DROP TRIGGER IF EXISTS organization_detail_write_guard ON public.%I',t.table_name);
  EXECUTE format('CREATE TRIGGER organization_detail_write_guard BEFORE INSERT OR UPDATE OR DELETE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.hooklight_organization_detail_write_guard()',t.table_name);
 END LOOP;
END $$;
