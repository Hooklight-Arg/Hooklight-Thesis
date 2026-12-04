-- LOCAL permission registry. No import from env, no backfill, no historical reset.
CREATE TABLE IF NOT EXISTS local_test_email_authorizations (
 email TEXT PRIMARY KEY CHECK(email=lower(btrim(email)) AND email ~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$'),
 active BOOLEAN NOT NULL, version INTEGER NOT NULL CHECK(version>0),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS local_test_email_authorization_events (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), email TEXT NOT NULL REFERENCES local_test_email_authorizations(email),
 active BOOLEAN NOT NULL, version INTEGER NOT NULL, notes TEXT NOT NULL CHECK(length(btrim(notes)) BETWEEN 1 AND 1000),
 actor_user_id UUID NOT NULL REFERENCES app_users(id),idempotency_key UUID NOT NULL UNIQUE,
 request_hash TEXT NOT NULL,result JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),UNIQUE(email,version)
);
ALTER TABLE local_test_email_authorizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE local_test_email_authorizations FORCE ROW LEVEL SECURITY;
ALTER TABLE local_test_email_authorization_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE local_test_email_authorization_events FORCE ROW LEVEL SECURITY;
REVOKE ALL ON local_test_email_authorizations,local_test_email_authorization_events FROM PUBLIC,hooklight_rls_runtime;
GRANT SELECT ON local_test_email_authorizations,local_test_email_authorization_events TO hooklight_rls_runtime;
DROP POLICY IF EXISTS local_test_admin_read ON local_test_email_authorizations;
CREATE POLICY local_test_admin_read ON local_test_email_authorizations FOR SELECT USING(hooklight_global_read_allowed());
DROP POLICY IF EXISTS local_test_admin_read ON local_test_email_authorization_events;
CREATE POLICY local_test_admin_read ON local_test_email_authorization_events FOR SELECT USING(hooklight_global_read_allowed());
DROP TRIGGER IF EXISTS local_test_event_immutable ON local_test_email_authorization_events;
CREATE TRIGGER local_test_event_immutable BEFORE UPDATE OR DELETE ON local_test_email_authorization_events
 FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

-- Exact-address predicate, usable by tenant execution without exposing the registry.
CREATE OR REPLACE FUNCTION hooklight_local_address_authorized(address TEXT) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE permitted BOOLEAN;
BEGIN
 SELECT active INTO permitted FROM public.local_test_email_authorizations WHERE email=lower(btrim(address)) FOR SHARE;
 RETURN COALESCE(permitted,false);
END $$;
REVOKE ALL ON FUNCTION hooklight_local_address_authorized(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_local_address_authorized(TEXT) TO hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_change_local_test_authorization(actor UUID,address TEXT,enabled BOOLEAN,
 expected INTEGER,command_key UUID,digest TEXT,note TEXT,environment TEXT) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE prior public.local_test_email_authorization_events; current_row public.local_test_email_authorizations; response JSONB;
BEGIN
 IF environment IS DISTINCT FROM 'local' OR actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human platform administrator required' USING ERRCODE='42501'; END IF;
 IF address IS NULL OR address<>lower(btrim(address)) OR enabled IS NULL OR command_key IS NULL
 OR expected IS NULL OR expected<0 OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$'
 OR note IS NULL OR length(btrim(note)) NOT BETWEEN 1 AND 1000 THEN
  RAISE EXCEPTION 'Invalid authorization command' USING ERRCODE='22023'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('local-test-key:'||command_key::text,0));
 SELECT * INTO prior FROM public.local_test_email_authorization_events WHERE idempotency_key=command_key;
 IF FOUND THEN
  IF prior.request_hash<>digest OR prior.actor_user_id<>actor THEN RAISE EXCEPTION 'Command reused' USING ERRCODE='40001'; END IF;
  RETURN prior.result||jsonb_build_object('replayed',true);
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('local-test-address:'||address,0));
 SELECT * INTO current_row FROM public.local_test_email_authorizations WHERE email=address FOR UPDATE;
 IF COALESCE(current_row.version,0)<>expected THEN RAISE EXCEPTION 'Stale authorization' USING ERRCODE='40001'; END IF;
 INSERT INTO public.local_test_email_authorizations(email,active,version) VALUES(address,enabled,expected+1)
 ON CONFLICT(email) DO UPDATE SET active=EXCLUDED.active,version=EXCLUDED.version,updated_at=NOW();
 response=jsonb_build_object('email',address,'active',enabled,'version',expected+1,'replayed',false);
 INSERT INTO public.local_test_email_authorization_events(email,active,version,notes,actor_user_id,idempotency_key,request_hash,result)
 VALUES(address,enabled,expected+1,note,actor,command_key,digest,response);
 RETURN response;
END $$;
REVOKE ALL ON FUNCTION hooklight_change_local_test_authorization(UUID,TEXT,BOOLEAN,INTEGER,UUID,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_change_local_test_authorization(UUID,TEXT,BOOLEAN,INTEGER,UUID,TEXT,TEXT,TEXT) TO hooklight_rls_runtime;
