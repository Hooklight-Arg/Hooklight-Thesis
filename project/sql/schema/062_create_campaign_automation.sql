-- Review candidate: no backfill, no execution or workflow activation.
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS content_review_required_at TIMESTAMPTZ;
ALTER TABLE campaign_emails ADD COLUMN IF NOT EXISTS generation_variant INTEGER NOT NULL DEFAULT 1 CHECK(generation_variant BETWEEN 1 AND 32);
GRANT UPDATE(generation_variant) ON campaign_emails TO hooklight_rls_runtime;

-- B06's pre-site equality must accept the frozen workplace dimension introduced
-- by 060, while checking that dimension separately against the actual workplace.
DO $$ DECLARE definition TEXT; BEGIN
 definition:=pg_get_functiondef('hooklight_recipient_scope()'::regprocedure);
 definition:=replace(definition,'actual IS DISTINCT FROM NEW.document','actual IS DISTINCT FROM (NEW.document-''site'')');
 definition:=replace(definition,'p.intake_submission_id=c.authorization_id',
   'public.hooklight_recipient_in_authorization(c.organization_id,p.id,c.authorization_id)');
 EXECUTE definition;
END $$;
CREATE OR REPLACE FUNCTION hooklight_recipient_workplace_scope() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE actual JSONB;
BEGIN
 IF NEW.document ? 'site' THEN
  SELECT jsonb_build_object('id',s.id::text,'name',s.name,'country',s.country,'province',s.province,
   'department',s.department,'locality',s.locality) INTO actual
  FROM public.participants p JOIN public.organization_sites s ON (s.organization_id,s.id)=(p.organization_id,p.site_id)
  WHERE p.organization_id=NEW.organization_id AND p.id=NEW.participant_id FOR SHARE OF p;
  IF actual IS NULL OR actual IS DISTINCT FROM NEW.document->'site' THEN
   RAISE EXCEPTION 'La sede no coincide con el destinatario autorizado.' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS recipient_workplace_scope ON campaign_email_recipient_members;
CREATE TRIGGER recipient_workplace_scope BEFORE INSERT ON campaign_email_recipient_members
 FOR EACH ROW EXECUTE FUNCTION hooklight_recipient_workplace_scope();
CREATE TABLE IF NOT EXISTS campaign_automatic_preparations (
 organization_id UUID NOT NULL,
 authorization_id UUID NOT NULL,
 campaign_id TEXT NOT NULL UNIQUE,
 actor_user_id UUID NOT NULL REFERENCES app_users(id),
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','ready','blocked')),
 schedule_preview JSONB, failure_code TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(organization_id,authorization_id),
 FOREIGN KEY(campaign_id,organization_id,authorization_id) REFERENCES campaigns(id,organization_id,authorization_id)
);
CREATE TABLE IF NOT EXISTS campaign_batch_review_requests (
 organization_id UUID NOT NULL, campaign_id TEXT NOT NULL,
 idempotency_key UUID NOT NULL, actor_user_id UUID NOT NULL REFERENCES app_users(id),
 request_hash TEXT NOT NULL, result JSONB NOT NULL,
 PRIMARY KEY(organization_id,campaign_id,idempotency_key),
 FOREIGN KEY(organization_id,campaign_id) REFERENCES campaigns(organization_id,id)
);
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_automatic_preparations','campaign_batch_review_requests'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT,INSERT,UPDATE ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('DROP POLICY IF EXISTS campaign_automation_scope ON %I',t);
  EXECUTE format('CREATE POLICY campaign_automation_scope ON %I USING
   (organization_id=hooklight_current_organization_id()) WITH CHECK
   (organization_id=hooklight_current_organization_id())',t);
 END LOOP;
END $$;

-- Lifecycle news share the existing unread/read mechanism.
ALTER TABLE operator_notifications ALTER COLUMN request_id DROP NOT NULL;
ALTER TABLE operator_notifications ADD COLUMN IF NOT EXISTS campaign_id TEXT REFERENCES campaigns(id);
ALTER TABLE operator_notifications DROP CONSTRAINT IF EXISTS operator_notifications_kind_check;
ALTER TABLE operator_notifications ADD CONSTRAINT operator_notifications_kind_check
 CHECK(kind IN ('request_received','campaign_started','campaign_completed'));
CREATE UNIQUE INDEX IF NOT EXISTS operator_campaign_news ON operator_notifications(campaign_id,kind)
 WHERE campaign_id IS NOT NULL;
ALTER TABLE campaign_authority_notifications DROP CONSTRAINT IF EXISTS campaign_authority_notifications_kind_check;
ALTER TABLE campaign_authority_notifications ADD CONSTRAINT campaign_authority_notifications_kind_check
 CHECK(kind IN ('before_start','before_end','results','authorization_expiry','operator_digest','started','completed'));

CREATE OR REPLACE FUNCTION hooklight_campaign_lifecycle_news() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE k TEXT; label TEXT;
BEGIN
 IF NEW.status IS NOT DISTINCT FROM OLD.status OR NEW.status NOT IN ('running','completed')
  OR NEW.authorization_id IS NULL OR NEW.organization_id IS NULL THEN RETURN NEW; END IF;
 -- Existing enrollment proves explicit execution activation. No historical backfill.
 IF NOT EXISTS(SELECT 1 FROM public.campaign_authority_notification_enrollments n
   WHERE (n.organization_id,n.campaign_id,n.authorization_id)=(NEW.organization_id,NEW.id,NEW.authorization_id))
 THEN RETURN NEW; END IF;
 k:=CASE NEW.status WHEN 'running' THEN 'started' ELSE 'completed' END;
 SELECT name INTO label FROM public.organizations WHERE id=NEW.organization_id;
 INSERT INTO public.campaign_authority_notifications(organization_id,campaign_id,authorization_id,kind,due_at)
 VALUES(NEW.organization_id,NEW.id,NEW.authorization_id,k,clock_timestamp()) ON CONFLICT DO NOTHING;
 INSERT INTO public.operator_notifications(campaign_id,kind,title)
 VALUES(NEW.id,'campaign_'||k,CASE k WHEN 'started' THEN 'Comenzó la campaña de ' ELSE 'Finalizó la campaña de ' END||label)
 ON CONFLICT DO NOTHING;
 INSERT INTO public.security_audit_logs(id,organization_id,actor_email,actor_role,action,resource_type,resource_id,details)
 VALUES(gen_random_uuid(),NEW.organization_id,'system@hooklight.local','system','campaign_'||k,'campaign',NEW.id,
   jsonb_build_object('campaign_id',NEW.id,'previous_status',OLD.status,'status',NEW.status));
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS zz_campaign_lifecycle_news ON campaigns;
CREATE TRIGGER zz_campaign_lifecycle_news AFTER UPDATE OF status ON campaigns
 FOR EACH ROW EXECUTE FUNCTION hooklight_campaign_lifecycle_news();

-- Every current explicit email must have its current revision approved.
-- Check in PostgreSQL as well, so an alternate activation path cannot skip it.
CREATE OR REPLACE FUNCTION hooklight_all_campaign_emails_approved() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF (NEW.is_active OR NEW.status='running' OR (NEW.activation_status='authorized' AND OLD.activation_status IS DISTINCT FROM 'authorized')) AND EXISTS(
  SELECT 1 FROM public.campaign_emails e WHERE e.campaign_id=NEW.id
   AND (e.origin='explicit' OR EXISTS(SELECT 1 FROM public.campaign_email_revisions r WHERE r.email_id=e.id AND r.origin<>'legacy_snapshot')) AND NOT EXISTS(
   SELECT 1 FROM public.campaign_email_revisions r
   JOIN public.campaign_revision_reviews v ON v.revision_id=r.id AND v.email_id=e.id
   WHERE r.id=(SELECT id FROM public.campaign_email_revisions WHERE email_id=e.id ORDER BY number DESC LIMIT 1)
    AND v.id=(SELECT id FROM public.campaign_revision_reviews WHERE email_id=e.id ORDER BY number DESC LIMIT 1)
    AND v.decision='approved' AND v.revision_hash=r.content_hash
    AND (NEW.content_review_required_at IS NULL OR r.captured_at>=NEW.content_review_required_at)
    AND v.set_hash=(SELECT content_hash FROM public.campaign_email_recipient_sets WHERE email_id=e.id ORDER BY version DESC LIMIT 1)))
 THEN RAISE EXCEPTION 'Todos los correos requieren aprobación humana vigente antes del inicio.' USING ERRCODE='23514'; END IF;
 IF (NEW.is_active OR NEW.status='running' OR (NEW.activation_status='authorized' AND OLD.activation_status IS DISTINCT FROM 'authorized')) AND EXISTS(
  SELECT 1 FROM public.ai_campaign_drafts d WHERE d.campaign_id=NEW.id AND d.model_kind='legacy'
   AND d.approval_status NOT IN ('approved','sent')
   AND NOT EXISTS(SELECT 1 FROM public.campaign_legacy_draft_links l JOIN public.campaign_email_revisions r ON r.email_id=l.email_id
    WHERE l.legacy_draft_id=d.id AND r.origin<>'legacy_snapshot'))
 THEN RAISE EXCEPTION 'Todos los borradores requieren aprobación humana antes del inicio.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS all_campaign_emails_approved ON campaigns;
CREATE TRIGGER all_campaign_emails_approved BEFORE UPDATE OF status,is_active,activation_status ON campaigns
 FOR EACH ROW EXECUTE FUNCTION hooklight_all_campaign_emails_approved();
