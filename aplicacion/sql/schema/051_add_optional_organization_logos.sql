-- Optional logo admitted only with an approved, explicitly resolved request.
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS logo_data_url TEXT
 CHECK (logo_data_url IS NULL OR (length(logo_data_url)<=96000
 AND logo_data_url ~ '^data:image/png;base64,[A-Za-z0-9+/=]+$'));

CREATE OR REPLACE FUNCTION hooklight_attach_request_logo(request_id UUID)
RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE r public.institutional_requests%ROWTYPE; changed INTEGER;
BEGIN
 IF current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT COALESCE(public.hooklight_global_read_allowed(),false) THEN
  RAISE EXCEPTION 'Human global administrator required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO r FROM public.institutional_requests WHERE id=request_id FOR UPDATE;
 IF NOT FOUND OR r.state<>'linked' OR r.organization_id IS NULL
 OR r.resolution_actor IS DISTINCT FROM NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid THEN
  RAISE EXCEPTION 'Resolved request required' USING ERRCODE='42501';
 END IF;
 IF r.payload->>'organization_logo' IS NULL THEN RETURN false; END IF;
 UPDATE public.organizations SET logo_data_url=r.payload->>'organization_logo'
 WHERE id=r.organization_id AND logo_data_url IS NULL;
 GET DIAGNOSTICS changed=ROW_COUNT;
 RETURN changed=1;
END $$;
REVOKE ALL ON FUNCTION hooklight_attach_request_logo(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_attach_request_logo(UUID) TO hooklight_rls_runtime;
