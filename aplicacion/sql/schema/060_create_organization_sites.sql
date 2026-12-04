-- Workplace dimensions. Never infer a workplace from residence, event IP or country.
CREATE TABLE IF NOT EXISTS organization_sites (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(btrim(name)) BETWEEN 1 AND 120),
 country TEXT, province TEXT, department TEXT, locality TEXT,
 is_default BOOLEAN NOT NULL DEFAULT false,
 legacy_incomplete BOOLEAN NOT NULL DEFAULT false,
 location_source TEXT NOT NULL DEFAULT 'organizations',
 UNIQUE(organization_id,id),
 CHECK(legacy_incomplete OR (nullif(btrim(country),'') IS NOT NULL
   AND nullif(btrim(province),'') IS NOT NULL AND nullif(btrim(department),'') IS NOT NULL
   AND nullif(btrim(locality),'') IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS organization_sites_name ON organization_sites(organization_id,lower(btrim(name)));
CREATE UNIQUE INDEX IF NOT EXISTS organization_sites_default ON organization_sites(organization_id) WHERE is_default;
CREATE INDEX IF NOT EXISTS organization_sites_geography ON organization_sites(country,province,department,locality);
-- Signed intake keys remain immutable even when an exact existing site is reused.
CREATE TABLE IF NOT EXISTS organization_site_keys (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
 client_id UUID NOT NULL,site_id UUID NOT NULL,
 PRIMARY KEY(organization_id,client_id),
 FOREIGN KEY(organization_id,site_id) REFERENCES organization_sites(organization_id,id) ON DELETE RESTRICT
);
ALTER TABLE participants ADD COLUMN IF NOT EXISTS site_id UUID;

-- Explicit user-approved repair, identified by immutable IDs. No authorizations/memberships.
DO $$
DECLARE item RECORD; target UUID;
BEGIN
 FOR item IN SELECT * FROM (VALUES
 ('bea7e682-16d1-5539-b816-11c9ee8ecd19'::uuid,'fc769a55-d5a1-5400-9267-000000000001'::uuid,'MVP Prueba'),
 ('af549480-431a-5f83-a98c-14dd9e188924'::uuid,'fc769a55-d5a1-5400-9267-000000000002'::uuid,'Hooklight')) v(pid,oid,label)
 LOOP
  IF EXISTS(SELECT 1 FROM participants WHERE id=item.pid AND organization_id IS NULL) THEN
   IF EXISTS(SELECT 1 FROM organizations WHERE lower(name)=lower(item.label) AND id<>item.oid) THEN
    RAISE EXCEPTION 'Historical organization name now exists; review exact mapping';
   END IF;
   INSERT INTO organizations(id,name,industry,country) VALUES(item.oid,item.label,'Sin informar',NULL) ON CONFLICT(id) DO NOTHING;
   UPDATE participants SET organization_id=item.oid WHERE id=item.pid AND organization_id IS NULL;
  END IF;
 END LOOP;
 IF EXISTS(SELECT 1 FROM participants WHERE organization_id IS NULL) THEN
  RAISE EXCEPTION 'Unmapped historical participants: resolve before migration' USING ERRCODE='23514';
 END IF;
END $$;

INSERT INTO organization_sites(id,organization_id,name,country,province,department,is_default,legacy_incomplete)
SELECT md5('hooklight-default-site:'||id)::uuid,id,'Sede principal',country,province,
 COALESCE(department,(SELECT min(i.payload->>'organization_department') FROM intake_submissions i
  WHERE i.organization_id=o.id AND i.operator_review_status='approved' AND nullif(btrim(i.payload->>'organization_department'),'') IS NOT NULL
  HAVING count(DISTINCT i.payload->>'organization_department')=1)),true,true
FROM organizations o WHERE NOT EXISTS(SELECT 1 FROM organization_sites s WHERE s.organization_id=o.id);
UPDATE participants p SET site_id=s.id FROM organization_sites s
WHERE p.organization_id=s.organization_id AND s.is_default AND p.site_id IS NULL;
UPDATE organization_sites s SET location_source='approved_intake'
FROM organizations o WHERE s.organization_id=o.id AND o.department IS NULL AND s.department IS NOT NULL AND s.legacy_incomplete
 AND s.location_source IS DISTINCT FROM 'approved_intake';
ALTER TABLE participants ALTER COLUMN site_id SET NOT NULL;
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='participants_site_scope') THEN
  ALTER TABLE participants ADD CONSTRAINT participants_site_scope FOREIGN KEY(organization_id,site_id)
   REFERENCES organization_sites(organization_id,id) ON DELETE RESTRICT;
 END IF;
END $$;
CREATE INDEX IF NOT EXISTS participants_site ON participants(organization_id,site_id);

CREATE OR REPLACE FUNCTION hooklight_initialize_site() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$ BEGIN
 IF TG_OP='INSERT' THEN
  INSERT INTO public.organization_sites(id,organization_id,name,country,province,department,is_default,legacy_incomplete)
  VALUES(md5('hooklight-default-site:'||NEW.id)::uuid,NEW.id,'Sede principal',NEW.country,NEW.province,NEW.department,true,true);
 ELSE
  UPDATE public.organization_sites SET country=COALESCE(NEW.country,country),province=COALESCE(NEW.province,province),department=COALESCE(NEW.department,department)
   WHERE organization_id=NEW.id AND is_default AND legacy_incomplete;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS organizations_initialize_site ON organizations;
CREATE TRIGGER organizations_initialize_site AFTER INSERT OR UPDATE OF country,province,department ON organizations
 FOR EACH ROW EXECUTE FUNCTION hooklight_initialize_site();

CREATE OR REPLACE FUNCTION hooklight_require_site() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$ BEGIN
 IF NEW.organization_id IS NULL THEN RAISE EXCEPTION 'Organization required' USING ERRCODE='23514'; END IF;
 IF NEW.site_id IS NULL THEN
  IF (SELECT count(*) FROM public.organization_sites WHERE organization_id=NEW.organization_id)<>1 THEN
   RAISE EXCEPTION 'Choose a workplace site' USING ERRCODE='23514';
  END IF;
  SELECT id INTO NEW.site_id FROM public.organization_sites WHERE organization_id=NEW.organization_id;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS participants_require_site ON participants;
CREATE TRIGGER participants_require_site BEFORE INSERT OR UPDATE OF site_id,organization_id ON participants
 FOR EACH ROW EXECUTE FUNCTION hooklight_require_site();

CREATE OR REPLACE FUNCTION hooklight_site_minimum() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE oid UUID;
BEGIN
 oid:=CASE WHEN TG_OP='DELETE' THEN OLD.organization_id ELSE NEW.organization_id END;
 -- Serialize competing removals; deferred check sees this transaction's final state.
 PERFORM pg_advisory_xact_lock(hashtextextended('sites:'||oid::text,0));
 IF EXISTS(SELECT 1 FROM public.organizations WHERE id=oid) AND
   (NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid)
    OR NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid AND is_default)) THEN
  RAISE EXCEPTION 'An organization requires a default site' USING ERRCODE='23514';
 END IF;
 IF TG_OP='UPDATE' AND NEW.organization_id<>OLD.organization_id THEN
  RAISE EXCEPTION 'A workplace site cannot move between organizations' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS organization_sites_minimum ON organization_sites;
CREATE CONSTRAINT TRIGGER organization_sites_minimum AFTER INSERT OR UPDATE OR DELETE ON organization_sites
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION hooklight_site_minimum();

-- Private materializer: invoked only after authorized intake admission / renewal.
CREATE OR REPLACE FUNCTION hooklight_materialize_sites(oid UUID,body JSONB) RETURNS VOID LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE item JSONB; sid UUID; requested_id UUID; first_id UUID; count_sites INTEGER; used_ids UUID[]:='{}'; existing public.organization_sites%ROWTYPE;
BEGIN
 PERFORM pg_advisory_xact_lock(hashtextextended('sites:'||oid::text,0));
 count_sites:=jsonb_array_length(COALESCE(body->'sites','[]'));
 IF count_sites=0 THEN RETURN; END IF;
 IF count_sites>100 THEN RAISE EXCEPTION 'Too many sites' USING ERRCODE='23514'; END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(body->'sites') LOOP
  requested_id:=(item->>'id')::uuid;sid:=requested_id;
  IF EXISTS(SELECT 1 FROM public.organization_sites WHERE id=sid AND organization_id<>oid) THEN
   RAISE EXCEPTION 'Site outside organization' USING ERRCODE='42501';
  END IF;
  SELECT site_id INTO sid FROM public.organization_site_keys WHERE organization_id=oid AND client_id=requested_id;
  sid:=COALESCE(sid,requested_id);
  IF NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE id=sid) THEN
   SELECT * INTO existing FROM public.organization_sites WHERE organization_id=oid AND lower(btrim(name))=lower(btrim(item->>'name'));
   IF FOUND THEN
    IF ROW(existing.country,existing.province,existing.department,existing.locality) IS DISTINCT FROM
       ROW(item->>'country',item->>'province',item->>'department',item->>'locality')
       AND NOT(existing.legacy_incomplete
        AND (existing.country IS NULL OR existing.country=item->>'country')
        AND (existing.province IS NULL OR existing.province=item->>'province')
        AND (existing.department IS NULL OR existing.department=item->>'department')
        AND (existing.locality IS NULL OR existing.locality=item->>'locality')) THEN
     RAISE EXCEPTION 'Existing site has different geography; use reviewed renewal' USING ERRCODE='23514';
    END IF;
    sid:=existing.id;
   END IF;
  END IF;
  IF first_id IS NULL THEN first_id:=sid; END IF;
  used_ids:=array_append(used_ids,sid);
  INSERT INTO public.organization_sites(id,organization_id,name,country,province,department,locality,legacy_incomplete,location_source)
  VALUES(sid,oid,item->>'name',item->>'country',item->>'province',item->>'department',item->>'locality',
    EXISTS(SELECT 1 FROM public.organization_sites s WHERE s.id=sid AND s.organization_id=oid AND s.legacy_incomplete)
    AND (nullif(btrim(item->>'country'),'') IS NULL OR nullif(btrim(item->>'province'),'') IS NULL
      OR nullif(btrim(item->>'department'),'') IS NULL OR nullif(btrim(item->>'locality'),'') IS NULL),'declared_intake')
  ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,country=EXCLUDED.country,province=EXCLUDED.province,
    department=EXCLUDED.department,locality=EXCLUDED.locality,legacy_incomplete=EXCLUDED.legacy_incomplete,location_source='declared_intake';
  INSERT INTO public.organization_site_keys(organization_id,client_id,site_id) VALUES(oid,requested_id,sid) ON CONFLICT DO NOTHING;
 END LOOP;
 -- A new organization starts with a compatibility default; remove only if unused.
 DELETE FROM public.organization_sites s WHERE s.organization_id=oid AND s.legacy_incomplete
 AND NOT(s.id=ANY(used_ids))
 AND NOT EXISTS(SELECT 1 FROM public.participants p WHERE p.site_id=s.id)
 AND s.id=md5('hooklight-default-site:'||oid::text)::uuid;
 UPDATE public.organization_sites SET is_default=false WHERE organization_id=oid AND is_default AND id<>first_id;
 UPDATE public.organization_sites SET is_default=true WHERE organization_id=oid AND id=first_id;
END $$;

CREATE OR REPLACE FUNCTION hooklight_payload_site(oid UUID,item JSONB) RETURNS UUID LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE sid UUID;
BEGIN
 sid:=nullif(item->>'site_id','')::uuid;
 IF sid IS NOT NULL THEN
  SELECT COALESCE((SELECT k.site_id FROM public.organization_site_keys k WHERE k.organization_id=oid AND k.client_id=sid),sid) INTO sid;
 END IF;
 IF sid IS NULL AND (SELECT count(*) FROM public.organization_sites WHERE organization_id=oid)=1 THEN
  SELECT id INTO sid FROM public.organization_sites WHERE organization_id=oid;
 END IF;
 IF sid IS NULL OR NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid AND id=sid) THEN
  RAISE EXCEPTION 'Choose a site in this organization' USING ERRCODE='23514';
 END IF;
 RETURN sid;
END $$;

CREATE OR REPLACE FUNCTION hooklight_prepare_intake_sites() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$ BEGIN
 PERFORM public.hooklight_materialize_sites(NEW.organization_id,NEW.payload); RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS intake_prepare_sites ON intake_submissions;
CREATE TRIGGER intake_prepare_sites BEFORE INSERT ON intake_submissions FOR EACH ROW EXECUTE FUNCTION hooklight_prepare_intake_sites();

-- Replace the legacy importer while retaining the institutional-admission boundary.
CREATE OR REPLACE FUNCTION hooklight_sync_intake_recipients() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE item JSONB; kind TEXT;
BEGIN
 IF public.hooklight_is_admitted_request(NEW.id,NEW.organization_id) THEN RETURN NEW; END IF;
 FOR kind IN SELECT unnest(ARRAY['participants','shared_mailboxes']) LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(COALESCE(NEW.payload->kind,'[]')) LOOP
   INSERT INTO participants(id,organization_id,intake_submission_id,name,email,consent,first_name,last_name,
     area,role,age_range,recipient_type,shared_mailbox_label,shared_mailbox_usage_scope,shared_mailbox_estimated_users,site_id)
   VALUES(md5(NEW.id::text||':'||lower(item->>'email'))::uuid,NEW.organization_id,NEW.id,
    CASE WHEN kind='participants' THEN concat_ws(' ',item->>'first_name',item->>'last_name') ELSE item->>'label' END,
    lower(item->>'email'),true,COALESCE(item->>'first_name',item->>'label'),item->>'last_name',item->>'area',
    COALESCE(item->>'role','Casilla compartida'),item->>'age',CASE WHEN kind='participants' THEN 'individual' ELSE 'shared_mailbox' END,
    item->>'label',CASE WHEN kind='shared_mailboxes' THEN COALESCE(item->>'usage_scope','single_area') END,
    (item->>'estimated_users')::int,public.hooklight_payload_site(NEW.organization_id,item))
   ON CONFLICT(organization_id,email) WHERE organization_id IS NOT NULL DO UPDATE SET
    name=EXCLUDED.name,consent=true,first_name=EXCLUDED.first_name,last_name=EXCLUDED.last_name,area=EXCLUDED.area,
    role=EXCLUDED.role,age_range=EXCLUDED.age_range,recipient_type=EXCLUDED.recipient_type,
    shared_mailbox_label=EXCLUDED.shared_mailbox_label,shared_mailbox_usage_scope=EXCLUDED.shared_mailbox_usage_scope,
    shared_mailbox_estimated_users=EXCLUDED.shared_mailbox_estimated_users,site_id=EXCLUDED.site_id,intake_submission_id=NEW.id;
  END LOOP;
 END LOOP;
 RETURN NEW;
END $$;

-- Keep the reviewed renewal's authority/version/idempotency implementation intact.
CREATE OR REPLACE FUNCTION hooklight_renewal_site_source_matches(oid UUID,baseline JSONB) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE current_source JSONB;
BEGIN
 current_source:=public.hooklight_renewal_source(oid);
 IF baseline ? 'sites' THEN RETURN current_source IS NOT DISTINCT FROM baseline; END IF;
 -- Old capabilities can continue ONLY while the migration's single default
 -- remains unchanged/incomplete. A newly added or edited site requires a new link.
 IF (SELECT count(*) FROM public.organization_sites WHERE organization_id=oid)<>1
 OR NOT EXISTS(SELECT 1 FROM public.organization_sites WHERE organization_id=oid AND legacy_incomplete
   AND id=md5('hooklight-default-site:'||oid::text)::uuid) THEN RETURN false; END IF;
 current_source:=current_source-'sites';
 current_source:=jsonb_set(current_source,'{participants}',COALESCE((SELECT jsonb_agg(item-'site_id' ORDER BY ord)
  FROM jsonb_array_elements(current_source->'participants') WITH ORDINALITY v(item,ord)),'[]'::jsonb));
 RETURN current_source IS NOT DISTINCT FROM baseline;
END $$;
REVOKE ALL ON FUNCTION hooklight_renewal_site_source_matches(UUID,JSONB) FROM PUBLIC;

DO $$ DECLARE original TEXT; updated TEXT;
BEGIN
 original:=pg_get_functiondef('public.hooklight_review_renewal(uuid,uuid,integer,uuid,text,text,text)'::regprocedure);
 IF position('site_id=public.hooklight_payload_site' IN original)=0 THEN
  updated:=replace(original,'age_range=item->>''age'',province=p->>''organization_province'',department=item->>''location'',',
    'age_range=item->>''age'',site_id=public.hooklight_payload_site(l.organization_id,item),');
  updated:=replace(updated,'INSERT INTO public.participants(id,organization_id,intake_submission_id,name,email,consent)',
    'INSERT INTO public.participants(id,organization_id,intake_submission_id,name,email,consent,site_id)');
  updated:=replace(updated,'item->>''email'',true);','item->>''email'',true,public.hooklight_payload_site(l.organization_id,item));');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported renewal writer: no changes applied'; END IF;
  EXECUTE updated;
 END IF;
 original:=pg_get_functiondef('public.hooklight_renewal_source(uuid)'::regprocedure);
 IF position('''sites''' IN original)=0 THEN
  updated:=replace(original,'''organization'',o,','''organization'',o,''sites'',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.is_default DESC,s.name,s.id) FROM public.organization_sites s WHERE s.organization_id=oid),''[]''::jsonb),');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported renewal source'; END IF;
  EXECUTE updated;
 END IF;
 original:=pg_get_functiondef('public.hooklight_receive_renewal(text,uuid,text,jsonb)'::regprocedure);
 IF position('hooklight_renewal_site_source_matches' IN original)=0 THEN
  updated:=replace(original,'public.hooklight_renewal_source(l.organization_id) IS DISTINCT FROM l.source',
    'NOT public.hooklight_renewal_site_source_matches(l.organization_id,l.source)');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported renewal receive source guard'; END IF;
  EXECUTE updated;
 END IF;
 original:=pg_get_functiondef('public.hooklight_review_renewal(uuid,uuid,integer,uuid,text,text,text)'::regprocedure);
 IF position('hooklight_renewal_site_source_matches' IN original)=0 THEN
  updated:=replace(original,'public.hooklight_renewal_source(l.organization_id) IS DISTINCT FROM l.source',
    'NOT public.hooklight_renewal_site_source_matches(l.organization_id,l.source)');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported renewal review source guard'; END IF;
  EXECUTE updated;
 END IF;
END $$;

ALTER TABLE participants DROP CONSTRAINT IF EXISTS participants_shared_mailbox_metadata_valid;
ALTER TABLE participants ADD CONSTRAINT participants_shared_mailbox_metadata_valid CHECK(
 (recipient_type='individual' AND shared_mailbox_label IS NULL AND shared_mailbox_usage_scope IS NULL AND shared_mailbox_estimated_users IS NULL)
 OR (recipient_type='shared_mailbox' AND nullif(btrim(shared_mailbox_label),'') IS NOT NULL
 AND shared_mailbox_usage_scope IN ('single_area','multiple_areas','organization') AND shared_mailbox_estimated_users BETWEEN 1 AND 1000));

-- An additive snapshot freezes workplace metadata without rewriting signed JSON.
ALTER TABLE campaign_deliveries ADD COLUMN IF NOT EXISTS site_snapshot JSONB;
UPDATE campaign_deliveries d SET site_snapshot=jsonb_build_object('id',s.id,'name',s.name,'country',s.country,
 'province',s.province,'department',s.department,'locality',s.locality)
FROM participants p JOIN organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
WHERE (d.organization_id,d.participant_id)=(p.organization_id,p.id) AND d.site_snapshot IS NULL;
CREATE OR REPLACE FUNCTION hooklight_delivery_site() RETURNS TRIGGER LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE frozen JSONB;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.site_snapshot IS DISTINCT FROM OLD.site_snapshot THEN RAISE EXCEPTION 'Immutable delivery workplace' USING ERRCODE='23514'; END IF;
  RETURN NEW;
 END IF;
 SELECT payload->'recipient'->'site' INTO frozen FROM public.campaign_execution_units
 WHERE id=NEW.execution_unit_id AND organization_id=NEW.organization_id AND campaign_id=NEW.campaign_id;
 IF frozen IS NULL OR frozen='null'::jsonb THEN
  SELECT jsonb_build_object('id',s.id,'name',s.name,'country',s.country,'province',s.province,'department',s.department,'locality',s.locality)
  INTO frozen FROM public.participants p JOIN public.organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
  WHERE p.id=NEW.participant_id AND p.organization_id=NEW.organization_id;
 END IF;
 NEW.site_snapshot:=frozen; RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS campaign_deliveries_site ON campaign_deliveries;
CREATE TRIGGER campaign_deliveries_site BEFORE INSERT OR UPDATE OF site_snapshot ON campaign_deliveries
 FOR EACH ROW EXECUTE FUNCTION hooklight_delivery_site();

-- Coordinates are declared catalog data; a department fallback is explicitly approximate.
CREATE TABLE IF NOT EXISTS organization_site_geo (
 country TEXT NOT NULL,province TEXT NOT NULL,department TEXT NOT NULL,locality TEXT NOT NULL DEFAULT '',
 lat DOUBLE PRECISION NOT NULL CHECK(lat BETWEEN -90 AND 90),
 lon DOUBLE PRECISION NOT NULL CHECK(lon BETWEEN -180 AND 180),
 source TEXT NOT NULL,precision TEXT NOT NULL CHECK(precision IN ('locality','department')),
 PRIMARY KEY(country,province,department,locality)
);
INSERT INTO organization_site_geo(country,province,department,locality,lat,lon,source,precision)
SELECT 'Argentina','Mendoza',department,'',lat,lon,'Catálogo de departamentos de Mendoza: centroide aproximado','department'
FROM mendoza_departments_geo ON CONFLICT DO NOTHING;
-- Existing repository reference: queries/012_seed_mendoza_departments_geo.sql.
-- Fill a missing catalog without overwriting any installed coordinates.
INSERT INTO organization_site_geo(country,province,department,locality,lat,lon,source,precision)
SELECT 'Argentina','Mendoza',department,'',lat,lon,'Referencia de departamentos de Mendoza: centroide aproximado','department'
FROM (VALUES ('Capital',-32.8895,-68.8458),('Godoy Cruz',-32.9290,-68.8272),('Guaymallen',-32.8850,-68.7370),
 ('Las Heras',-32.8520,-68.8280),('Lujan de Cuyo',-33.0393,-68.8802),('Maipu',-32.9767,-68.7808),
 ('San Martin',-33.0810,-68.4681),('Junin',-33.1463,-68.4784),('Rivadavia',-33.1900,-68.4670),
 ('Santa Rosa',-33.2547,-68.1480),('La Paz',-33.4600,-67.5600),('Lavalle',-32.7137,-68.3159),
 ('Tunuyan',-33.5763,-69.0165),('Tupungato',-33.3714,-69.1479),('San Carlos',-33.7710,-69.0417),
 ('San Rafael',-34.6177,-68.3301),('General Alvear',-34.9766,-67.6954),('Malargue',-35.4752,-69.5843)) v(department,lat,lon)
ON CONFLICT DO NOTHING;
CREATE OR REPLACE VIEW organization_sites_geo WITH(security_invoker=true) AS
SELECT s.*,g.lat,g.lon,g.source AS coordinates_source,g.precision AS coordinates_precision
FROM organization_sites s LEFT JOIN LATERAL (
 SELECT g.* FROM organization_site_geo g WHERE lower(g.country)=lower(s.country) AND lower(g.province)=lower(s.province)
 AND translate(lower(g.department),'áéíóúü','aeiouu')=translate(lower(s.department),'áéíóúü','aeiouu')
 AND (lower(g.locality)=lower(s.locality) OR g.locality='')
 ORDER BY (g.locality<>'') DESC LIMIT 1
) g ON true;

ALTER TABLE organization_sites ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_sites FORCE ROW LEVEL SECURITY;
ALTER TABLE organization_site_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_site_keys FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_site_keys_read ON organization_site_keys;
CREATE POLICY organization_site_keys_read ON organization_site_keys FOR SELECT USING(
 organization_id=hooklight_current_organization_id() OR hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS organization_sites_read ON organization_sites;
CREATE POLICY organization_sites_read ON organization_sites FOR SELECT USING(
 organization_id=hooklight_current_organization_id() OR hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS organization_sites_write ON organization_sites;
CREATE POLICY organization_sites_write ON organization_sites FOR ALL USING(
 organization_id=hooklight_current_organization_id() AND hooklight_read_authority(NULL,'platform_admin'))
 WITH CHECK(organization_id=hooklight_current_organization_id() AND hooklight_read_authority(NULL,'platform_admin'));
REVOKE ALL ON organization_sites,organization_site_keys,organization_site_geo,organization_sites_geo FROM PUBLIC;
GRANT SELECT ON organization_sites,organization_site_geo,organization_sites_geo TO hooklight_rls_runtime;
REVOKE ALL ON FUNCTION hooklight_initialize_site(),hooklight_require_site(),hooklight_site_minimum(),
 hooklight_materialize_sites(UUID,JSONB),hooklight_payload_site(UUID,JSONB),hooklight_prepare_intake_sites(),hooklight_delivery_site() FROM PUBLIC;
-- Narrow reader validates scope even though the materializer remains private.
CREATE OR REPLACE FUNCTION hooklight_recipient_site(oid UUID,item JSONB) RETURNS UUID LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$ BEGIN
 IF oid IS DISTINCT FROM public.hooklight_current_organization_id() OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human organization authority required' USING ERRCODE='42501'; END IF;
 RETURN public.hooklight_payload_site(oid,item);
END $$;
REVOKE ALL ON FUNCTION hooklight_recipient_site(UUID,JSONB) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_recipient_site(UUID,JSONB) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_complete_manual_site(actor UUID,request_key UUID,declared_locality TEXT,digest TEXT)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE receipt public.manual_organization_requests%ROWTYPE; response JSONB;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human organization authority required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO receipt FROM public.manual_organization_requests WHERE actor_user_id=actor AND idempotency_key=request_key FOR UPDATE;
 IF NOT FOUND OR receipt.request_hash IS DISTINCT FROM digest OR length(btrim(declared_locality)) NOT BETWEEN 1 AND 120
 OR (receipt.result ? 'locality' AND receipt.result->>'locality' IS DISTINCT FROM btrim(declared_locality)) THEN
  RAISE EXCEPTION 'Conflicting manual site receipt' USING ERRCODE='40001';
 END IF;
 UPDATE public.organization_sites SET locality=btrim(declared_locality),legacy_incomplete=false,location_source='manual_profile'
 WHERE organization_id=receipt.organization_id AND is_default;
 response:=receipt.result||jsonb_build_object('locality',btrim(declared_locality));
 UPDATE public.manual_organization_requests SET result=response WHERE actor_user_id=actor AND idempotency_key=request_key;
 RETURN response;
END $$;
REVOKE ALL ON FUNCTION hooklight_complete_manual_site(UUID,UUID,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_complete_manual_site(UUID,UUID,TEXT,TEXT) TO hooklight_rls_runtime;

-- These are aggregate dimensions, never identity fields. Preserve them during
-- the existing conservative retention operation without changing its eligibility.
DO $$ DECLARE original TEXT; updated TEXT;
BEGIN
 IF to_regprocedure('public.hooklight_retention_scrub(jsonb,jsonb)') IS NOT NULL THEN
 original:=pg_get_functiondef('public.hooklight_retention_scrub(jsonb,jsonb)'::regprocedure);
 IF position('''site_snapshot''' IN original)=0 THEN
  updated:=replace(original,'''organization'',''organization_name''','''site'',''sites'',''site_snapshot'',''locality'',''organization'',''organization_name''');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported retention dimension whitelist'; END IF;
  EXECUTE updated;
 END IF;
 END IF;
 IF to_regprocedure('public.hooklight_anonymize_expired(timestamp with time zone)') IS NOT NULL THEN
 original:=pg_get_functiondef('public.hooklight_anonymize_expired(timestamp with time zone)'::regprocedure);
 IF position('''site_snapshot''' IN original)=0 THEN
  updated:=replace(original,'''country'',''province'',''department'',''status''','''site_snapshot'',''locality'',''country'',''province'',''department'',''status''');
  IF updated=original THEN RAISE EXCEPTION 'Unsupported retention column whitelist'; END IF;
  EXECUTE updated;
 END IF;
 END IF;
END $$;

-- Replace location consumers through this NEW migration; do not rewrite receipts
-- or reapply earlier migrations. Country_norm remains event diagnostics only.
CREATE OR REPLACE VIEW mendoza_department_distribution WITH(security_invoker=true) AS
SELECT COALESCE(NULLIF(trim(COALESCE(d.site_snapshot->>'department',s.department)),''),'N/A') AS departamento,
 count(*) AS total_eventos,count(*) FILTER(WHERE e.event_type='sent') AS sent,
 count(*) FILTER(WHERE e.event_type='open') AS opens,count(*) FILTER(WHERE e.event_type='click') AS clicks,
 count(DISTINCT e.user_id) AS participantes_unicos
FROM events e JOIN campaigns c ON c.id=e.campaign_id JOIN participants p ON p.id=e.user_id AND p.organization_id=c.organization_id
JOIN organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
LEFT JOIN campaign_deliveries d ON (d.organization_id,d.campaign_id,d.id,d.participant_id)=(c.organization_id,c.id,e.delivery_id,p.id)
WHERE COALESCE(d.site_snapshot->>'province',s.province) ILIKE 'Mendoza' GROUP BY 1;

CREATE OR REPLACE VIEW event_facts WITH(security_invoker=true) AS
SELECT e.id,e.event_time,e.event_type,e.user_id,e.campaign_id,COALESCE(c.name,e.campaign_id) AS campaign_name,
 c.is_active AS campaign_is_active,c.start_date AS campaign_start_date,c.end_date AS campaign_end_date,
 COALESCE(NULLIF(trim(e.country),''),'N/A') AS country_norm,
 CASE WHEN e.user_agent ILIKE '%Edg%' THEN 'Edge' WHEN e.user_agent ILIKE '%Chrome%' THEN 'Chrome'
 WHEN e.user_agent ILIKE '%Firefox%' THEN 'Firefox' WHEN e.user_agent ILIKE '%Safari%' AND e.user_agent NOT ILIKE '%Chrome%' THEN 'Safari'
 WHEN e.user_agent ILIKE '%Opera%' OR e.user_agent ILIKE '%OPR/%' THEN 'Opera' ELSE 'Otro / N/A' END AS browser_family,
 e.user_agent,e.ip,p.email,p.consent,
 COALESCE(NULLIF(trim(COALESCE(d.site_snapshot->>'province',s.province)),''),'N/A') AS province_norm,
 COALESCE(NULLIF(trim(COALESCE(d.site_snapshot->>'department',s.department)),''),'N/A') AS department_norm,
 CASE WHEN c.start_date IS NOT NULL AND e.event_time<c.start_date-interval '1 day' THEN true
 WHEN c.end_date IS NOT NULL AND e.event_time>c.end_date+interval '30 day' THEN true ELSE false END AS out_of_campaign_window,
 COALESCE(p.recipient_type,'individual') AS recipient_type,
 CASE WHEN p.recipient_type='shared_mailbox' THEN COALESCE(NULLIF(trim(p.shared_mailbox_label),''),p.email) ELSE NULL END AS shared_mailbox_reporting_label
FROM events e LEFT JOIN participants p ON p.id=e.user_id LEFT JOIN campaigns c ON c.id=e.campaign_id
LEFT JOIN organization_sites s ON s.organization_id=c.organization_id AND s.id=p.site_id
LEFT JOIN campaign_deliveries d ON (d.organization_id,d.campaign_id,d.id,d.participant_id)=(c.organization_id,c.id,e.delivery_id,p.id);
