-- Persisted news, per-user read receipts and a separate administrative email outbox.
-- Existing requests get only in-app news. NEVER enqueue historical email here.
CREATE TABLE IF NOT EXISTS operator_notifications (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), request_id UUID NOT NULL REFERENCES institutional_requests(id),
 kind TEXT NOT NULL CHECK(kind='request_received'), title TEXT NOT NULL,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE(request_id,kind)
);
CREATE TABLE IF NOT EXISTS operator_notification_reads (
 notification_id UUID NOT NULL REFERENCES operator_notifications(id),user_id UUID NOT NULL REFERENCES app_users(id),
 read_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),PRIMARY KEY(notification_id,user_id)
);
CREATE TABLE IF NOT EXISTS administrative_email_notifications (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),notification_id UUID NOT NULL REFERENCES operator_notifications(id),
 recipient_user_id UUID NOT NULL REFERENCES app_users(id),recipient_email TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','dispatching','sent','blocked','uncertain')),
 prepared_at TIMESTAMPTZ,provider_message_id TEXT,failure_code TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),completed_at TIMESTAMPTZ,
 UNIQUE(notification_id,recipient_user_id)
);
CREATE TABLE IF NOT EXISTS administrative_email_receipts (
 provider_event_id TEXT PRIMARY KEY,signature_hash TEXT NOT NULL UNIQUE,
 notification_email_id UUID NOT NULL REFERENCES administrative_email_notifications(id),
 event_type TEXT NOT NULL CHECK(event_type IN ('delivered','bounce')),occurred_at TIMESTAMPTZ NOT NULL,
 received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['operator_notifications','operator_notification_reads','administrative_email_notifications','administrative_email_receipts'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT ON %I TO hooklight_rls_runtime',t);
 END LOOP;
END $$;
DROP POLICY IF EXISTS notification_admin_read ON operator_notifications;
CREATE POLICY notification_admin_read ON operator_notifications FOR SELECT
 USING(current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS notification_admin_read ON administrative_email_notifications;
CREATE POLICY notification_admin_read ON administrative_email_notifications FOR SELECT
 USING(current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS notification_admin_read ON administrative_email_receipts;
CREATE POLICY notification_admin_read ON administrative_email_receipts FOR SELECT
 USING(current_setting('hooklight.token_kind',true)='user' AND hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS notification_personal_read ON operator_notification_reads;
CREATE POLICY notification_personal_read ON operator_notification_reads FOR SELECT
 USING(user_id::text=current_setting('hooklight.actor_user_id',true) AND current_setting('hooklight.token_kind',true)='user'
 AND hooklight_read_authority(NULL,'platform_admin'));
DROP POLICY IF EXISTS notification_personal_write ON operator_notification_reads;
CREATE POLICY notification_personal_write ON operator_notification_reads FOR INSERT
 WITH CHECK(user_id::text=current_setting('hooklight.actor_user_id',true) AND current_setting('hooklight.token_kind',true)='user'
 AND hooklight_read_authority(NULL,'platform_admin'));
GRANT INSERT ON operator_notification_reads TO hooklight_rls_runtime;
DROP TRIGGER IF EXISTS notification_immutable ON operator_notifications;
CREATE TRIGGER notification_immutable BEFORE UPDATE OR DELETE ON operator_notifications FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
DROP TRIGGER IF EXISTS notification_read_immutable ON operator_notification_reads;
CREATE TRIGGER notification_read_immutable BEFORE UPDATE OR DELETE ON operator_notification_reads FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();
DROP TRIGGER IF EXISTS administrative_receipt_immutable ON administrative_email_receipts;
CREATE TRIGGER administrative_receipt_immutable BEFORE UPDATE OR DELETE ON administrative_email_receipts FOR EACH ROW EXECUTE FUNCTION hooklight_revision_immutable();

CREATE OR REPLACE FUNCTION hooklight_notify_institutional_request() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE nid UUID;
BEGIN
 INSERT INTO public.operator_notifications(request_id,kind,title,created_at)
 VALUES(NEW.id,'request_received','Nueva solicitud recibida',NEW.created_at)
 ON CONFLICT(request_id,kind) DO NOTHING RETURNING id INTO nid;
 IF nid IS NOT NULL THEN
  INSERT INTO public.administrative_email_notifications(notification_id,recipient_user_id,recipient_email)
  SELECT DISTINCT nid,u.id,lower(u.email) FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
  WHERE u.is_active AND m.is_active AND m.role='platform_admin';
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS institutional_request_news ON institutional_requests;
CREATE TRIGGER institutional_request_news AFTER INSERT ON institutional_requests
 FOR EACH ROW EXECUTE FUNCTION hooklight_notify_institutional_request();

INSERT INTO operator_notifications(request_id,kind,title,created_at)
 SELECT id,'request_received','Nueva solicitud recibida',created_at FROM institutional_requests
 ON CONFLICT(request_id,kind) DO NOTHING;

CREATE OR REPLACE FUNCTION hooklight_admin_email_transition() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF TG_OP='DELETE' OR (to_jsonb(NEW)-'state'-'prepared_at'-'provider_message_id'-'failure_code'-'completed_at')
 IS DISTINCT FROM (to_jsonb(OLD)-'state'-'prepared_at'-'provider_message_id'-'failure_code'-'completed_at')
 OR NOT ((OLD.state='queued' AND NEW.state IN ('dispatching','blocked'))
  OR (OLD.state='dispatching' AND NEW.state='dispatching' AND OLD.prepared_at IS NULL AND NEW.prepared_at IS NOT NULL)
  OR (OLD.state='dispatching' AND NEW.state IN ('sent','blocked','uncertain')))
 THEN RAISE EXCEPTION 'Administrative notification cannot be retried or rewritten' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS admin_email_transition ON administrative_email_notifications;
CREATE TRIGGER admin_email_transition BEFORE UPDATE OR DELETE ON administrative_email_notifications
 FOR EACH ROW EXECUTE FUNCTION hooklight_admin_email_transition();

-- Approval is a transition, never another review of an already approved request.
CREATE OR REPLACE FUNCTION hooklight_review_institutional_request(actor UUID,request_id UUID,expected INTEGER,
 decision_key UUID,digest TEXT,action TEXT,note TEXT)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE r public.institutional_requests%ROWTYPE; prior public.institutional_request_decisions%ROWTYPE; response JSONB;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user'
 OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
  RAISE EXCEPTION 'Human admin required' USING ERRCODE='42501'; END IF;
 SELECT * INTO r FROM public.institutional_requests WHERE id=request_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Request missing' USING ERRCODE='P0002'; END IF;
 SELECT * INTO prior FROM public.institutional_request_decisions WHERE institutional_request_decisions.request_id=r.id AND idempotency_key=decision_key;
 IF FOUND THEN
  IF prior.request_hash<>digest OR prior.actor_user_id<>actor THEN RAISE EXCEPTION 'Conflicting decision retry' USING ERRCODE='40001'; END IF;
  RETURN prior.result;
 END IF;
 IF r.state NOT IN ('pending','correction_requested') OR r.state=action OR r.version<>expected
 OR action NOT IN ('approved','rejected','correction_requested') OR decision_key IS NULL OR digest IS NULL OR digest !~ '^[a-f0-9]{64}$' THEN
  RAISE EXCEPTION 'Request already reviewed or obsolete' USING ERRCODE='40001'; END IF;
 UPDATE public.institutional_requests SET state=action,version=version+1 WHERE id=r.id;
 response:=jsonb_build_object('id',r.id,'state',action,'version',r.version+1);
 INSERT INTO public.institutional_request_decisions(request_id,actor_user_id,idempotency_key,request_hash,decision,notes,result)
 VALUES(r.id,actor,decision_key,digest,action,COALESCE(note,''),response);
 RETURN response;
END $$;
