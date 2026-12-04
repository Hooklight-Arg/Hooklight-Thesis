-- Add only the missing locality field. Preserve existing organizations and receipts.
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS department TEXT;

CREATE OR REPLACE FUNCTION hooklight_create_manual_organization_profile(
 requesting_user UUID,request_key UUID,request_digest TEXT,visible_name TEXT,
 organization_industry TEXT,organization_country TEXT,organization_province TEXT,
 organization_department TEXT,organization_logo TEXT
) RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE created JSONB; response JSONB; created_id UUID;
BEGIN
 IF organization_country IS NULL OR length(btrim(organization_country)) NOT BETWEEN 1 AND 80
 OR organization_province IS NULL OR length(btrim(organization_province)) NOT BETWEEN 1 AND 120
 OR organization_department IS NULL OR length(btrim(organization_department)) NOT BETWEEN 1 AND 120
 OR organization_industry='Sin informar'
 OR (organization_logo IS NOT NULL AND (length(organization_logo)>96000
      OR organization_logo !~ '^data:image/png;base64,[A-Za-z0-9+/=]+$')) THEN
   RAISE EXCEPTION 'Complete organization profile required' USING ERRCODE='22023';
 END IF;
 -- The existing command checks human authority, locks, duplicate names, and the
 -- actor-bound receipt. A replay must never update an existing organization.
 created:=public.hooklight_create_manual_organization(requesting_user,request_key,request_digest,visible_name,organization_industry);
 IF (created->>'replayed')::boolean THEN RETURN created; END IF;
 created_id:=(created->'organization'->>'id')::uuid;
 UPDATE public.organizations SET country=btrim(organization_country),province=btrim(organization_province),
   department=btrim(organization_department),logo_data_url=organization_logo WHERE id=created_id;
 response:=created->'organization'||jsonb_build_object('country',btrim(organization_country),
   'province',btrim(organization_province),'department',btrim(organization_department),'logo_data_url',organization_logo);
 UPDATE public.manual_organization_requests SET result=response
   WHERE actor_user_id=requesting_user AND idempotency_key=request_key;
 RETURN jsonb_build_object('organization',response,'replayed',false);
END $$;
REVOKE ALL ON FUNCTION hooklight_create_manual_organization_profile(UUID,UUID,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_create_manual_organization_profile(UUID,UUID,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) TO hooklight_rls_runtime;
