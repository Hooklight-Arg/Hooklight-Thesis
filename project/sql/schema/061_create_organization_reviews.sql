-- Administrative approval is independent from classification and lifecycle.
CREATE TABLE IF NOT EXISTS organization_reviews (
 organization_id UUID PRIMARY KEY REFERENCES organizations(id) ON DELETE RESTRICT,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','approved','correction_requested','rejected')),
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
 waiting_since TIMESTAMPTZ NOT NULL DEFAULT now(),
 reviewed_by UUID REFERENCES app_users(id) ON DELETE RESTRICT,
 reviewed_by_name TEXT,
 reviewed_at TIMESTAMPTZ,
 reason TEXT,
 CHECK ((state='pending' AND reviewed_by IS NULL AND reviewed_at IS NULL AND reason IS NULL)
     OR (state<>'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND length(btrim(reason)) BETWEEN 10 AND 1000))
);
CREATE TABLE IF NOT EXISTS organization_review_history (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 version INTEGER NOT NULL,
 previous_state TEXT NOT NULL,
 decision TEXT NOT NULL CHECK(decision IN ('approved','correction_requested','rejected')),
 actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 actor_name TEXT NOT NULL,
 reviewed_at TIMESTAMPTZ NOT NULL,
 reason TEXT NOT NULL CHECK(length(btrim(reason)) BETWEEN 10 AND 1000),
 PRIMARY KEY(organization_id,version)
);
ALTER TABLE organization_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_reviews FORCE ROW LEVEL SECURITY;
ALTER TABLE organization_review_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_review_history FORCE ROW LEVEL SECURITY;
REVOKE ALL ON organization_reviews,organization_review_history FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON organization_reviews,organization_review_history TO hooklight_rls_runtime;
DROP POLICY IF EXISTS organization_review_read ON organization_reviews;
CREATE POLICY organization_review_read ON organization_reviews FOR SELECT TO hooklight_rls_runtime
 USING ((SELECT public.hooklight_global_read_allowed()) OR organization_id=(SELECT public.hooklight_current_organization_id()));
DROP POLICY IF EXISTS organization_review_history_read ON organization_review_history;
CREATE POLICY organization_review_history_read ON organization_review_history FOR SELECT TO hooklight_rls_runtime
 USING ((SELECT public.hooklight_global_read_allowed()) OR organization_id=(SELECT public.hooklight_current_organization_id()));

INSERT INTO organization_reviews(organization_id,waiting_since)
 SELECT id,COALESCE(created_at,now()) FROM organizations ON CONFLICT DO NOTHING;
CREATE OR REPLACE FUNCTION hooklight_initialize_organization_review() RETURNS trigger
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 INSERT INTO public.organization_reviews(organization_id,waiting_since)
 VALUES(NEW.id,COALESCE(NEW.created_at,now())) ON CONFLICT DO NOTHING;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hooklight_initialize_organization_review() FROM PUBLIC,hooklight_rls_runtime;
DROP TRIGGER IF EXISTS initialize_organization_review ON organizations;
CREATE TRIGGER initialize_organization_review AFTER INSERT ON organizations
 FOR EACH ROW EXECUTE FUNCTION hooklight_initialize_organization_review();

CREATE OR REPLACE FUNCTION hooklight_review_organization(actor UUID,target UUID,expected_version INTEGER,decision TEXT,notes TEXT)
 RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE before_value public.organization_reviews%ROWTYPE; after_value public.organization_reviews%ROWTYPE;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR current_setting('hooklight.read_scope',true) IS DISTINCT FROM 'global'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Review authority denied' USING ERRCODE='42501';
 END IF;
 IF decision IS NULL OR decision NOT IN ('approved','correction_requested','rejected')
 OR notes IS NULL OR length(btrim(notes)) NOT BETWEEN 10 AND 1000 OR expected_version IS NULL THEN
  RAISE EXCEPTION 'Invalid review' USING ERRCODE='22023';
 END IF;
 -- Match the same availability boundary used by canonical resource reads.
 PERFORM o.id FROM public.organizations o LEFT JOIN public.organization_classifications m ON m.organization_id=o.id
 WHERE o.id=target AND m.deleted_at IS NULL AND m.purged_at IS NULL FOR UPDATE OF o;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 SELECT * INTO before_value FROM public.organization_reviews WHERE organization_id=target FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Review unavailable' USING ERRCODE='P0002'; END IF;
 IF before_value.version<>expected_version THEN RAISE EXCEPTION 'Review changed' USING ERRCODE='40001'; END IF;
 UPDATE public.organization_reviews SET state=decision,version=version+1,reviewed_by=actor,
  reviewed_at=clock_timestamp(),reason=btrim(notes),
  reviewed_by_name=(SELECT COALESCE(NULLIF(u.display_name,''),u.email) FROM public.app_users u WHERE u.id=actor)
 WHERE organization_id=target RETURNING * INTO after_value;
 INSERT INTO public.organization_review_history(organization_id,version,previous_state,decision,actor_user_id,actor_name,reviewed_at,reason)
 VALUES(target,after_value.version,before_value.state,decision,actor,after_value.reviewed_by_name,after_value.reviewed_at,after_value.reason);
 INSERT INTO public.security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,action,resource_type,resource_id,details)
 SELECT gen_random_uuid(),target,actor,u.email,'platform_admin','organization_'||decision,'organization',target::text,
  jsonb_build_object('previous_state',before_value.state,'decision',decision,'review_version',after_value.version)
 FROM public.app_users u WHERE u.id=actor;
 RETURN to_jsonb(after_value);
END $$;
REVOKE ALL ON FUNCTION hooklight_review_organization(UUID,UUID,INTEGER,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_review_organization(UUID,UUID,INTEGER,TEXT,TEXT) TO hooklight_rls_runtime;

-- New review sidecars are metadata, like classification history. They must not
-- turn every empty organization into a permanently blocked directory purge.
-- Purge continues to hide the directory entry; no evidence is deleted.
CREATE OR REPLACE FUNCTION hooklight_directory_inspect(target UUID)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE dependencies JSONB:='{}'; relation RECORD; amount BIGINT; attention BOOLEAN;
BEGIN
 IF current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR current_setting('hooklight.read_scope',true) IS DISTINCT FROM 'global'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin')
 OR NOT EXISTS(SELECT 1 FROM public.hooklight_operator_organizations(
   current_setting('hooklight.actor_user_id',true)::uuid) o WHERE o.organization_id=target) THEN
  RAISE EXCEPTION 'Directory authority denied' USING ERRCODE='42501';
 END IF;
 FOR relation IN
  SELECT DISTINCT ns.nspname,c.relname,a.attname FROM pg_constraint f
  JOIN pg_class c ON c.oid=f.conrelid JOIN pg_namespace ns ON ns.oid=c.relnamespace
  JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=f.conkey[1]
  WHERE f.contype='f' AND f.confrelid='public.organizations'::regclass
    AND cardinality(f.conkey)=1 AND ns.nspname='public'
    AND c.relname NOT IN ('organization_classifications','organization_classification_history',
      'organization_reviews','organization_review_history','manual_organization_requests','security_audit_logs')
 LOOP
  EXECUTE format('SELECT count(*) FROM %I.%I WHERE %I=$1',relation.nspname,relation.relname,relation.attname)
   INTO amount USING target;
  IF amount>0 THEN dependencies:=dependencies||jsonb_build_object(relation.relname,amount); END IF;
 END LOOP;
 SELECT EXISTS(SELECT 1 FROM public.campaigns WHERE organization_id=target AND (is_active OR status='running'))
  OR EXISTS(SELECT 1 FROM public.live_test_runs WHERE organization_id=target
     AND state IN ('armed','reserved','accepted_unconfirmed','failed_or_uncertain')) INTO attention;
 RETURN jsonb_build_object('dependencies',dependencies,'attention',attention);
END $$;
