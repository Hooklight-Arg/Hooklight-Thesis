-- Pending intake is not a tenant, consent admission or an execution command.
CREATE TABLE IF NOT EXISTS institutional_requests (
 id UUID PRIMARY KEY, payload_hash TEXT NOT NULL CHECK(payload_hash ~ '^[a-f0-9]{64}$'),
 payload JSONB NOT NULL, state TEXT NOT NULL DEFAULT 'pending'
 CHECK(state IN ('pending','approved','correction_requested','rejected','linked')),
 version INTEGER NOT NULL DEFAULT 1, organization_id UUID REFERENCES organizations(id) ON DELETE RESTRICT,
 resolution_key UUID, resolution_hash TEXT, resolution_actor UUID REFERENCES app_users(id) ON DELETE RESTRICT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS institutional_request_decisions (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), request_id UUID NOT NULL REFERENCES institutional_requests(id) ON DELETE RESTRICT,
 actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 idempotency_key UUID NOT NULL, request_hash TEXT NOT NULL, decision TEXT NOT NULL,
 notes TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), result JSONB NOT NULL,
 UNIQUE(request_id,idempotency_key)
);
ALTER TABLE institutional_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE institutional_requests FORCE ROW LEVEL SECURITY;
ALTER TABLE institutional_request_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE institutional_request_decisions FORCE ROW LEVEL SECURITY;
REVOKE ALL ON institutional_requests,institutional_request_decisions FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON institutional_requests,institutional_request_decisions TO hooklight_rls_runtime;
DROP POLICY IF EXISTS request_admin_read ON institutional_requests;
CREATE POLICY request_admin_read ON institutional_requests FOR SELECT USING(hooklight_global_read_allowed());
DROP POLICY IF EXISTS request_admin_read ON institutional_request_decisions;
CREATE POLICY request_admin_read ON institutional_request_decisions FOR SELECT USING(hooklight_global_read_allowed());

CREATE OR REPLACE FUNCTION hooklight_receive_institutional_request(request_id UUID,digest TEXT,body JSONB)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE previous public.institutional_requests%ROWTYPE;
BEGIN
 IF current_setting('hooklight.command',true) IS DISTINCT FROM 'receive_fictional_request'
 OR request_id IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' OR body IS NULL THEN
  RAISE EXCEPTION 'Invalid intake command' USING ERRCODE='42501';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('request:'||request_id::text,0));
 SELECT * INTO previous FROM public.institutional_requests WHERE id=request_id;
 IF FOUND THEN
  IF previous.payload_hash<>digest THEN RAISE EXCEPTION 'Request key reused' USING ERRCODE='40001'; END IF;
  RETURN jsonb_build_object('id',previous.id,'replayed',true);
 END IF;
 INSERT INTO public.institutional_requests(id,payload_hash,payload) VALUES(request_id,digest,body);
 RETURN jsonb_build_object('id',request_id,'replayed',false);
END $$;

-- B03's temporary barrier must admit the durable B10 command, never a flag.
CREATE OR REPLACE FUNCTION hooklight_contextual_campaign_execution_gate() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF (NEW.is_active OR NEW.status='running' OR NEW.activation_status='authorized')
 AND EXISTS(SELECT 1 FROM public.campaign_creation_requests WHERE campaign_id=NEW.id)
 AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_activations a
   JOIN public.campaign_manifest_schedules s ON (s.organization_id,s.campaign_id,s.id,s.version,s.content_hash)=
     (a.organization_id,a.campaign_id,a.schedule_id,a.schedule_version,a.schedule_hash)
   WHERE a.organization_id=NEW.organization_id AND a.campaign_id=NEW.id
    AND a.configuration->>'mode'='local_safe' AND a.configuration->>'transport'='mailpit') THEN
  RAISE EXCEPTION 'La campaña requiere una autorización B10 exacta.' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION hooklight_review_institutional_request(actor UUID,request_id UUID,expected INTEGER,
 decision_key UUID,digest TEXT,action TEXT,note TEXT)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE r public.institutional_requests%ROWTYPE; prior public.institutional_request_decisions%ROWTYPE; response JSONB;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human admin required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO r FROM public.institutional_requests WHERE id=request_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Request missing' USING ERRCODE='P0002'; END IF;
 SELECT * INTO prior FROM public.institutional_request_decisions WHERE institutional_request_decisions.request_id=r.id AND idempotency_key=decision_key;
 IF FOUND THEN
  IF prior.request_hash<>digest OR prior.actor_user_id<>actor THEN RAISE EXCEPTION 'Conflicting decision retry' USING ERRCODE='40001'; END IF;
  RETURN prior.result;
 END IF;
 IF r.state='linked' OR r.version<>expected OR action NOT IN ('approved','rejected','correction_requested')
 OR decision_key IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
  RAISE EXCEPTION 'Stale request decision' USING ERRCODE='40001';
 END IF;
 UPDATE public.institutional_requests SET state=action,version=version+1 WHERE id=r.id;
 response:=jsonb_build_object('id',r.id,'state',action,'version',r.version+1);
 INSERT INTO public.institutional_request_decisions(request_id,actor_user_id,idempotency_key,request_hash,decision,notes,result)
 VALUES(r.id,actor,decision_key,digest,action,COALESCE(note,''),response);
 RETURN response;
END $$;

CREATE OR REPLACE FUNCTION hooklight_resolve_institutional_request(actor UUID,request_id UUID,expected INTEGER,
 resolution UUID,digest TEXT,target_org UUID)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE r public.institutional_requests%ROWTYPE; chosen UUID; p JSONB;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human admin required' USING ERRCODE='42501';
 END IF;
 SELECT * INTO r FROM public.institutional_requests WHERE id=request_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Request missing' USING ERRCODE='P0002'; END IF;
 IF r.state='linked' THEN
  IF r.resolution_key<>resolution OR r.resolution_hash<>digest OR r.resolution_actor<>actor THEN RAISE EXCEPTION 'Conflicting resolution' USING ERRCODE='40001'; END IF;
  RETURN jsonb_build_object('organization_id',r.organization_id,'authorization_id',r.id,'replayed',true);
 END IF;
 IF r.state<>'approved' OR r.version<>expected OR resolution IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
  RAISE EXCEPTION 'Approved current request required' USING ERRCODE='40001';
 END IF;
 p:=r.payload;
 IF public.hooklight_campaign_window_end((p->>'allowed_end_date')::date)<clock_timestamp() THEN
  RAISE EXCEPTION 'Institutional window expired' USING ERRCODE='40001';
 END IF;
 IF target_org IS NULL THEN
  PERFORM pg_advisory_xact_lock(742394);
  IF EXISTS(SELECT 1 FROM public.organizations WHERE lower(btrim(name))=lower(btrim(p->>'organization_name'))) THEN
   RAISE EXCEPTION 'Choose the existing organization explicitly' USING ERRCODE='23505';
  END IF;
  chosen:=gen_random_uuid();
  INSERT INTO public.organizations(id,name,industry,country,province,corporate_domain)
  VALUES(chosen,p->>'organization_name',p->>'organization_sector',p->>'organization_country',p->>'organization_province',p->>'organization_domain');
 ELSE
  chosen:=target_org;
  IF NOT EXISTS(SELECT 1 FROM public.organizations o JOIN public.organization_classifications m ON m.organization_id=o.id
    WHERE o.id=chosen AND NOT m.archived) THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 END IF;
 UPDATE public.institutional_requests SET state='linked',version=version+1,organization_id=chosen,resolution_key=resolution,resolution_hash=digest,resolution_actor=actor WHERE id=r.id;
 RETURN jsonb_build_object('organization_id',chosen,'authorization_id',r.id,'replayed',false);
END $$;

REVOKE ALL ON FUNCTION hooklight_receive_institutional_request(UUID,TEXT,JSONB),
 hooklight_review_institutional_request(UUID,UUID,INTEGER,UUID,TEXT,TEXT,TEXT),
 hooklight_resolve_institutional_request(UUID,UUID,INTEGER,UUID,TEXT,UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_receive_institutional_request(UUID,TEXT,JSONB),
 hooklight_review_institutional_request(UUID,UUID,INTEGER,UUID,TEXT,TEXT,TEXT),
 hooklight_resolve_institutional_request(UUID,UUID,INTEGER,UUID,TEXT,UUID) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_protect_institutional_request() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF TG_OP='DELETE' OR NEW.id IS DISTINCT FROM OLD.id OR NEW.payload IS DISTINCT FROM OLD.payload
 OR NEW.payload_hash IS DISTINCT FROM OLD.payload_hash OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
  RAISE EXCEPTION 'Institutional request evidence is immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS request_immutable ON institutional_requests;
CREATE TRIGGER request_immutable BEFORE UPDATE OR DELETE ON institutional_requests FOR EACH ROW EXECUTE FUNCTION hooklight_protect_institutional_request();
DROP TRIGGER IF EXISTS request_decisions_immutable ON institutional_request_decisions;
CREATE TRIGGER request_decisions_immutable BEFORE UPDATE OR DELETE ON institutional_request_decisions FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

-- A participant can consent to several requests without moving the legacy
-- intake pointer or changing demographic data used by historical metrics.
CREATE TABLE IF NOT EXISTS institutional_recipient_authorizations (
 organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 authorization_id UUID NOT NULL,
 participant_id UUID NOT NULL,
 source_document JSONB NOT NULL,
 PRIMARY KEY(authorization_id,participant_id),
 FOREIGN KEY(authorization_id,organization_id) REFERENCES organization_authorizations(id,organization_id) ON DELETE RESTRICT,
 FOREIGN KEY(organization_id,participant_id) REFERENCES participants(organization_id,id) ON DELETE RESTRICT
);
ALTER TABLE institutional_recipient_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE institutional_recipient_authorizations FORCE ROW LEVEL SECURITY;
REVOKE ALL ON institutional_recipient_authorizations FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT,INSERT ON institutional_recipient_authorizations TO hooklight_rls_runtime;
DROP POLICY IF EXISTS admitted_roster_read ON institutional_recipient_authorizations;
CREATE POLICY admitted_roster_read ON institutional_recipient_authorizations FOR SELECT
 USING(organization_id=hooklight_current_organization_id());
DROP POLICY IF EXISTS admitted_roster_write ON institutional_recipient_authorizations;
CREATE POLICY admitted_roster_write ON institutional_recipient_authorizations FOR INSERT
 WITH CHECK(organization_id=hooklight_current_organization_id() AND hooklight_read_authority(NULL,'platform_admin')
 AND current_setting('hooklight.token_kind',true)='user');
DROP TRIGGER IF EXISTS admitted_roster_immutable ON institutional_recipient_authorizations;
CREATE TRIGGER admitted_roster_immutable BEFORE UPDATE OR DELETE ON institutional_recipient_authorizations
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

CREATE OR REPLACE FUNCTION hooklight_is_admitted_request(request_id UUID,target_org UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.institutional_requests WHERE id=request_id AND organization_id=target_org AND state='linked')
$$;
CREATE OR REPLACE FUNCTION hooklight_recipient_in_authorization(target_org UUID,target_participant UUID,target_auth UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.participants p JOIN public.organization_authorizations a
 ON a.organization_id=p.organization_id AND a.id=target_auth
 WHERE p.id=target_participant AND p.organization_id=target_org AND p.consent AND
 (p.intake_submission_id=target_auth OR EXISTS(SELECT 1 FROM public.institutional_recipient_authorizations m
  WHERE m.organization_id=target_org AND m.participant_id=p.id AND m.authorization_id=target_auth)))
$$;
REVOKE ALL ON FUNCTION hooklight_is_admitted_request(UUID,UUID),hooklight_recipient_in_authorization(UUID,UUID,UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_is_admitted_request(UUID,UUID),hooklight_recipient_in_authorization(UUID,UUID,UUID) TO hooklight_rls_runtime;
DROP POLICY admitted_roster_write ON institutional_recipient_authorizations;
CREATE POLICY admitted_roster_write ON institutional_recipient_authorizations FOR INSERT
 WITH CHECK(organization_id=hooklight_current_organization_id() AND hooklight_read_authority(NULL,'platform_admin')
 AND current_setting('hooklight.token_kind',true)='user' AND hooklight_is_admitted_request(authorization_id,organization_id));

-- Narrow adapters retain every other check of the applied B06/B08/B09/B10
-- validators. Existing migration files and legacy row relationships stay intact.
DO $$
DECLARE fn RECORD; definition TEXT; updated TEXT;
BEGIN
 definition:=pg_get_functiondef('public.hooklight_sync_intake_recipients()'::regprocedure);
 IF position('hooklight_is_admitted_request' IN definition)=0 THEN
  updated:=replace(definition,E'BEGIN\n',E'BEGIN\n  IF public.hooklight_is_admitted_request(NEW.id,NEW.organization_id) THEN RETURN NEW; END IF;\n');
  IF updated=definition THEN RAISE EXCEPTION 'Unsupported legacy intake importer'; END IF;
  EXECUTE updated;
 END IF;
 FOR fn IN SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='public' AND p.proname IN ('hooklight_recipient_scope','hooklight_execution_selection_scope',
  'hooklight_manifest_schedule_scope','hooklight_validate_manifest_execution') LOOP
  definition:=pg_get_functiondef(fn.oid);
  updated:=replace(definition,'p.intake_submission_id=c.authorization_id',
   'public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)');
  updated:=replace(updated,'p.intake_submission_id IS DISTINCT FROM c.authorization_id',
   'NOT public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)');
  IF updated<>definition THEN EXECUTE updated; END IF;
 END LOOP;
 -- The invoker cannot read an admin's membership in a different tenant. Use
 -- B12's narrow authority predicate, rather than manufacturing a membership.
 definition:=pg_get_functiondef('public.hooklight_execution_scope()'::regprocedure);
 updated:=replace(definition,$old$NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
     WHERE m.user_id=NEW.actor_user_id AND m.is_active AND u.is_active
      AND ((m.organization_id=NEW.organization_id AND m.role IN ('platform_admin','approver')) OR m.role='platform_admin'))$old$,
  $new$NOT (public.hooklight_read_authority(NEW.organization_id,'platform_admin') OR public.hooklight_read_authority(NEW.organization_id,'approver'))$new$);
 IF updated<>definition THEN EXECUTE updated;
 ELSIF position('hooklight_read_authority' IN definition)=0 THEN RAISE EXCEPTION 'Unsupported execution authority predicate'; END IF;
END $$;
