CREATE OR REPLACE FUNCTION hooklight_directory_inspect(target UUID)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE dependencies JSONB:='{}'; relation RECORD; amount BIGINT; attention BOOLEAN;
BEGIN
 IF current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR current_setting('hooklight.read_scope',true) IS DISTINCT FROM 'global'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin')
 OR NOT EXISTS(SELECT 1 FROM public.hooklight_operator_organizations(
   current_setting('hooklight.actor_user_id',true)::uuid,true) o WHERE o.organization_id=target) THEN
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
 IF operation IN ('trash','purge') THEN
  RAISE EXCEPTION 'La acción se retiró; usá Archivar o Restaurar' USING ERRCODE='22023';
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
 OR operation NOT IN ('archive','restore') OR length(btrim(reason)) NOT BETWEEN 10 AND 1000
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
  IF operation='archive' AND (inspection->>'attention')::boolean THEN
   RAISE EXCEPTION 'Campaign requires attention' USING ERRCODE='40001';
  END IF;
  IF before_value.deleted_at IS NOT NULL OR before_value.archived=(operation='archive') THEN
   RAISE EXCEPTION 'Lifecycle changed' USING ERRCODE='40001';
  END IF;
  UPDATE public.organization_classifications SET
   archived=(operation='archive'),
   reason=btrim(hooklight_apply_organization_batch.reason),source='admin_review',
   version=version+1,updated_by=actor,updated_at=clock_timestamp()
  WHERE organization_id=target RETURNING * INTO after_value;
  INSERT INTO public.organization_classification_history(organization_id,actor_user_id,previous_value,new_value,reason)
   VALUES(target,actor,to_jsonb(before_value),to_jsonb(after_value),btrim(reason));
  INSERT INTO public.security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,
    action,resource_type,resource_id,details)
   SELECT gen_random_uuid(),target,actor,u.email,'platform_admin','organization_'||operation,
    'organization',target::text,jsonb_build_object('idempotency_key',request_key,'reason',btrim(reason),
       'organization_name',visible_name,'before',jsonb_build_object('archived',before_value.archived),
       'after',jsonb_build_object('archived',after_value.archived))
    FROM public.app_users u WHERE u.id=actor;
  affected:=affected||jsonb_build_array(jsonb_build_object('id',target,'name',visible_name,'version',after_value.version));
 END LOOP;
 response:=jsonb_build_object('action',operation,'count',jsonb_array_length(targets),'items',affected,'replayed',false);
 INSERT INTO public.organization_bulk_operations(actor_user_id,idempotency_key,request_hash,result)
  VALUES(actor,request_key,digest,response);
 RETURN response;
END $$;

CREATE OR REPLACE VIEW hooklight_data.organizations WITH(security_barrier=true) AS  SELECT (o.id)::text AS id,
    o.name AS nombre,
    o.industry AS sector,
    o.province AS provincia,
        CASE
            WHEN cl.archived THEN 'archived'::text
            ELSE 'current'::text
        END AS estado,
    COALESCE(r.state, 'pending'::text) AS revision,
    o.created_at AS fecha,
    ( SELECT count(*) AS count
           FROM campaigns c
          WHERE (c.organization_id = o.id)) AS campanas,
    ( SELECT count(*) AS count
           FROM participants p
          WHERE (p.organization_id = o.id)) AS destinatarios
   FROM ((organizations o
     LEFT JOIN organization_classifications cl ON ((cl.organization_id = o.id)))
     LEFT JOIN organization_reviews r ON ((r.organization_id = o.id)))
  WHERE public.hooklight_client_visible(o.id,true) AND cl.deleted_at IS NULL;

-- Preserve the archive and deletion protections on operational tables.
-- This change only moves classifications that are still in the old trash.
LOCK TABLE public.organization_classifications IN SHARE ROW EXCLUSIVE MODE;

DO $check$
BEGIN
  IF EXISTS (
    SELECT FROM public.organization_classifications m
    JOIN public.campaigns c ON c.organization_id=m.organization_id
    WHERE m.deleted_at IS NOT NULL AND m.purged_at IS NULL AND c.id LIKE 'defensa-%'
  ) THEN
    RAISE EXCEPTION 'Hay organizaciones en Papelera con campañas de defensa';
  END IF;
END
$check$;

WITH prior AS MATERIALIZED (
  SELECT m.organization_id, o.name, to_jsonb(m) AS previous_value
  FROM public.organization_classifications m
  JOIN public.organizations o ON o.id=m.organization_id
  WHERE m.deleted_at IS NOT NULL AND m.purged_at IS NULL
  ORDER BY m.organization_id FOR UPDATE OF m
), moved AS (
  UPDATE public.organization_classifications m
  SET archived=true, deleted_at=NULL, version=m.version+1, updated_at=clock_timestamp(),
      reason='077 · Traslado de Papelera a Archivadas'
  FROM prior WHERE prior.organization_id=m.organization_id
  RETURNING m.organization_id, prior.name, prior.previous_value, to_jsonb(m) AS new_value, m.version
), history AS (
  INSERT INTO public.organization_classification_history(organization_id,previous_value,new_value,reason)
  SELECT organization_id,previous_value,new_value,'077 · Traslado de Papelera a Archivadas' FROM moved
)
INSERT INTO public.platform_operation_audit
  (actor_email,actor_name,actor_role,actor_kind,action,category,resource_type,resource_id,organization_id,source_key,details)
SELECT 'Sistema','Migración 077','system','system','organization_archive_migrated','operations',
       'organization',organization_id::text,organization_id,
       'unificar-archivar-077:'||organization_id||':'||version,
       jsonb_build_object('organization_name',name,'before',jsonb_build_object('state','trash'),
                          'after',jsonb_build_object('state','archived'))
FROM moved;
