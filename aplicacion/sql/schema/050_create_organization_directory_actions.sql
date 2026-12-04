-- Directory lifecycle only: business evidence and organization identities survive.
ALTER TABLE organization_classifications ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
ALTER TABLE organization_classifications ADD COLUMN IF NOT EXISTS purged_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS organization_bulk_operations (
 actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 idempotency_key UUID NOT NULL, request_hash TEXT NOT NULL, result JSONB NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(actor_user_id,idempotency_key)
);
ALTER TABLE organization_bulk_operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_bulk_operations FORCE ROW LEVEL SECURITY;
REVOKE ALL ON organization_bulk_operations FROM PUBLIC,hooklight_rls_runtime;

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
 -- Inventory actual FK dependencies, without changing or cascading any FK.
 FOR relation IN
  SELECT DISTINCT ns.nspname,c.relname,a.attname FROM pg_constraint f
  JOIN pg_class c ON c.oid=f.conrelid JOIN pg_namespace ns ON ns.oid=c.relnamespace
  JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=f.conkey[1]
  WHERE f.contype='f' AND f.confrelid='public.organizations'::regclass
    AND cardinality(f.conkey)=1 AND ns.nspname='public'
    AND c.relname NOT IN ('organization_classifications','organization_classification_history',
      'manual_organization_requests','security_audit_logs')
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
REVOKE ALL ON FUNCTION hooklight_directory_inspect(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_directory_inspect(UUID) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_apply_organization_batch(
 actor UUID, request_key UUID, digest TEXT, operation TEXT, targets JSONB,
 deadline DOUBLE PRECISION, reason TEXT
) RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE previous_request public.organization_bulk_operations%ROWTYPE;
 item JSONB; before_value public.organization_classifications%ROWTYPE;
 after_value public.organization_classifications%ROWTYPE; inspection JSONB;
 target UUID; visible_name TEXT; response JSONB; affected JSONB:='[]';
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR current_setting('hooklight.read_scope',true) IS DISTINCT FROM 'global'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Directory command denied' USING ERRCODE='42501';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended(actor::text||request_key::text,50));
 SELECT * INTO previous_request FROM public.organization_bulk_operations
  WHERE actor_user_id=actor AND idempotency_key=request_key;
 IF FOUND THEN
  IF previous_request.request_hash<>digest THEN
   RAISE EXCEPTION 'Idempotency mismatch' USING ERRCODE='40001';
  END IF;
  RETURN previous_request.result||jsonb_build_object('replayed',true);
 END IF;
 IF deadline IS NULL OR deadline<extract(epoch FROM clock_timestamp()) THEN
  RAISE EXCEPTION 'Preview expired' USING ERRCODE='40001';
 END IF;
 IF operation IS NULL OR reason IS NULL OR targets IS NULL
 OR operation NOT IN ('archive','restore','trash','purge') OR length(btrim(reason)) NOT BETWEEN 10 AND 1000
 OR jsonb_typeof(targets)<>'array' OR jsonb_array_length(targets) NOT BETWEEN 1 AND 1000 THEN
  RAISE EXCEPTION 'Invalid batch' USING ERRCODE='22023';
 END IF;
 IF (SELECT count(DISTINCT value->>'id') FROM jsonb_array_elements(targets))<>jsonb_array_length(targets) THEN
  RAISE EXCEPTION 'Duplicate target' USING ERRCODE='22023';
 END IF;
 -- Lock in stable order. All checks and changes are one atomic transaction.
 FOR item IN SELECT value FROM jsonb_array_elements(targets) ORDER BY value->>'id' LOOP
  target:=(item->>'id')::uuid;
  SELECT name INTO visible_name FROM public.organizations WHERE id=target FOR UPDATE;
  IF NOT FOUND OR visible_name IS DISTINCT FROM item->>'name' THEN
   RAISE EXCEPTION 'Organization changed' USING ERRCODE='40001';
  END IF;
  inspection:=public.hooklight_directory_inspect(target);
  SELECT * INTO before_value FROM public.organization_classifications WHERE organization_id=target FOR UPDATE;
  IF NOT FOUND OR before_value.version<>(item->>'version')::int OR before_value.purged_at IS NOT NULL THEN
   RAISE EXCEPTION 'Metadata changed' USING ERRCODE='40001';
  END IF;
  IF operation IN ('archive','trash','purge') AND (inspection->>'attention')::boolean THEN
   RAISE EXCEPTION 'Campaign requires attention' USING ERRCODE='40001';
  END IF;
  IF (operation='archive' AND (before_value.archived OR before_value.deleted_at IS NOT NULL))
   OR (operation='restore' AND NOT before_value.archived AND before_value.deleted_at IS NULL)
   OR (operation='trash' AND before_value.deleted_at IS NOT NULL)
   OR (operation='purge' AND (before_value.deleted_at IS NULL OR inspection->'dependencies'<>'{}'::jsonb)) THEN
   RAISE EXCEPTION 'Lifecycle or dependencies changed' USING ERRCODE='40001';
  END IF;
  UPDATE public.organization_classifications SET
   archived=(operation<>'restore'),
   deleted_at=CASE WHEN operation='restore' THEN NULL WHEN operation='trash' THEN clock_timestamp() ELSE deleted_at END,
   purged_at=CASE WHEN operation='purge' THEN clock_timestamp() ELSE NULL END,
   reason=btrim(hooklight_apply_organization_batch.reason),source='admin_review',
   version=version+1,updated_by=actor,updated_at=clock_timestamp()
  WHERE organization_id=target RETURNING * INTO after_value;
  INSERT INTO public.organization_classification_history(organization_id,actor_user_id,previous_value,new_value,reason)
   VALUES(target,actor,to_jsonb(before_value),to_jsonb(after_value),btrim(reason));
  INSERT INTO public.security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,
    action,resource_type,resource_id,details)
   SELECT gen_random_uuid(),target,actor,u.email,'platform_admin','organization_'||operation,
    'organization',target::text,jsonb_build_object('idempotency_key',request_key,'reason',btrim(reason))
    FROM public.app_users u WHERE u.id=actor;
  affected:=affected||jsonb_build_array(jsonb_build_object('id',target,'name',visible_name,'version',after_value.version));
 END LOOP;
 response:=jsonb_build_object('action',operation,'count',jsonb_array_length(targets),'items',affected,'replayed',false);
 INSERT INTO public.organization_bulk_operations(actor_user_id,idempotency_key,request_hash,result)
  VALUES(actor,request_key,digest,response);
 RETURN response;
END $$;
REVOKE ALL ON FUNCTION hooklight_apply_organization_batch(UUID,UUID,TEXT,TEXT,JSONB,DOUBLE PRECISION,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_apply_organization_batch(UUID,UUID,TEXT,TEXT,JSONB,DOUBLE PRECISION,TEXT) TO hooklight_rls_runtime;
