-- B14 completes the explicit B03 organization command. No memberships, consent,
-- campaigns, classifications or historical snapshots are manufactured.
CREATE TABLE IF NOT EXISTS manual_organization_requests (
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  idempotency_key UUID NOT NULL,
  request_hash TEXT NOT NULL CHECK (request_hash ~ '^[a-f0-9]{64}$'),
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  PRIMARY KEY(actor_user_id,idempotency_key)
);
ALTER TABLE manual_organization_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE manual_organization_requests FORCE ROW LEVEL SECURITY;
REVOKE ALL ON manual_organization_requests FROM PUBLIC,hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_create_manual_organization(
  requesting_user UUID, request_key UUID, request_digest TEXT,
  visible_name TEXT, organization_industry TEXT
) RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE previous public.manual_organization_requests%ROWTYPE;
DECLARE created_id UUID;
DECLARE response JSONB;
BEGIN
  IF requesting_user::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
     OR current_setting('hooklight.command',true) IS DISTINCT FROM 'create_organization'
     OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
     OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
    RAISE EXCEPTION 'Manual organization authority denied' USING ERRCODE='42501';
  END IF;
  IF request_key IS NULL OR request_digest IS NULL OR request_digest !~ '^[a-f0-9]{64}$'
     OR visible_name IS NULL OR length(btrim(visible_name)) NOT BETWEEN 1 AND 240
     OR organization_industry IS NULL OR length(btrim(organization_industry)) NOT BETWEEN 1 AND 240 THEN
    RAISE EXCEPTION 'Invalid human organization name' USING ERRCODE='22023';
  END IF;
  PERFORM pg_advisory_xact_lock(742394);
  SELECT * INTO previous FROM public.manual_organization_requests
    WHERE actor_user_id=requesting_user AND idempotency_key=request_key;
  IF FOUND THEN
    IF previous.request_hash<>request_digest THEN
      RAISE EXCEPTION 'Creation key already used' USING ERRCODE='40001';
    END IF;
    RETURN jsonb_build_object('organization',previous.result,'replayed',true);
  END IF;
  IF EXISTS(SELECT 1 FROM public.organizations WHERE
      regexp_replace(lower(btrim(name)),'[[:space:]]+',' ','g')=
      regexp_replace(lower(btrim(visible_name)),'[[:space:]]+',' ','g')) THEN
    RAISE EXCEPTION 'An organization with this name exists; review before linking' USING ERRCODE='23505';
  END IF;
  created_id:=gen_random_uuid();
  INSERT INTO public.organizations(id,name,industry) VALUES(created_id,btrim(visible_name),btrim(organization_industry));
  response:=jsonb_build_object('id',created_id,'name',btrim(visible_name),'industry',btrim(organization_industry));
  INSERT INTO public.manual_organization_requests(actor_user_id,idempotency_key,request_hash,organization_id,result)
    VALUES(requesting_user,request_key,request_digest,created_id,response);
  INSERT INTO public.security_audit_logs(id,organization_id,actor_user_id,actor_email,actor_role,action,resource_type,resource_id,details)
    SELECT gen_random_uuid(),created_id,u.id,u.email,'platform_admin','organization_created','organization',created_id::text,
      jsonb_build_object('origin','manual','idempotency_key',request_key) FROM public.app_users u WHERE u.id=requesting_user;
  RETURN jsonb_build_object('organization',response,'replayed',false);
END $$;
REVOKE ALL ON FUNCTION hooklight_create_manual_organization(UUID,UUID,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_create_manual_organization(UUID,UUID,TEXT,TEXT,TEXT) TO hooklight_rls_runtime;
