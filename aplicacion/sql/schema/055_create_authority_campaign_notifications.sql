-- Administrative lifecycle mail, distinct from simulation deliveries and metrics.
-- Enrollment applies only to future activation changes; no historical backfill.
CREATE UNIQUE INDEX IF NOT EXISTS campaigns_authority_notification_scope ON campaigns(organization_id,id);
CREATE TABLE IF NOT EXISTS campaign_authority_notification_enrollments (
 organization_id UUID NOT NULL, campaign_id TEXT NOT NULL, authorization_id UUID NOT NULL,
 enrolled_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 PRIMARY KEY(organization_id,campaign_id,authorization_id),
 FOREIGN KEY(organization_id,campaign_id) REFERENCES campaigns(organization_id,id),
 FOREIGN KEY(organization_id,authorization_id) REFERENCES organization_authorizations(organization_id,id)
);
CREATE TABLE IF NOT EXISTS campaign_authority_notifications (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), organization_id UUID NOT NULL,
 campaign_id TEXT NOT NULL, authorization_id UUID NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('before_start','before_end','results')),
 state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','dispatching','sent','blocked','expired','uncertain')),
 due_at TIMESTAMPTZ, expires_at TIMESTAMPTZ, retry_after TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 dispatching_at TIMESTAMPTZ, completed_at TIMESTAMPTZ, recipient_email TEXT,
 subject TEXT, text_body TEXT, html_body TEXT, attachment_pdf BYTEA, attachment_sha256 TEXT,
 context_sha256 TEXT, provider_message_id TEXT, failure_code TEXT,
 UNIQUE(campaign_id,authorization_id,kind),
 FOREIGN KEY(organization_id,campaign_id,authorization_id)
  REFERENCES campaign_authority_notification_enrollments(organization_id,campaign_id,authorization_id),
 CHECK(kind='results' OR attachment_pdf IS NULL),
 CHECK(state NOT IN ('dispatching','sent') OR
  (recipient_email IS NOT NULL AND subject IS NOT NULL AND text_body IS NOT NULL AND html_body IS NOT NULL
   AND context_sha256 IS NOT NULL AND (kind<>'results' OR attachment_pdf IS NOT NULL)))
);
CREATE INDEX IF NOT EXISTS campaign_authority_notifications_due
 ON campaign_authority_notifications(due_at,id) WHERE state='queued';
DO $$ DECLARE t TEXT; BEGIN
 FOREACH t IN ARRAY ARRAY['campaign_authority_notification_enrollments','campaign_authority_notifications'] LOOP
  EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
  EXECUTE format('REVOKE ALL ON %I FROM PUBLIC,hooklight_rls_runtime',t);
  EXECUTE format('GRANT SELECT ON %I TO hooklight_rls_runtime',t);
  EXECUTE format('DROP POLICY IF EXISTS authority_notification_admin_read ON %I',t);
  EXECUTE format('CREATE POLICY authority_notification_admin_read ON %I FOR SELECT USING
   (organization_id=hooklight_current_organization_id() AND current_setting(''hooklight.token_kind'',true)=''user''
    AND hooklight_read_authority(organization_id,''platform_admin''))',t);
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION hooklight_enroll_authority_notifications() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.activation_status='authorized' AND NEW.status IN ('scheduled','running')
  AND NEW.organization_id IS NOT NULL AND NEW.authorization_id IS NOT NULL THEN
  INSERT INTO public.campaign_authority_notification_enrollments(organization_id,campaign_id,authorization_id)
  SELECT NEW.organization_id,NEW.id,NEW.authorization_id WHERE EXISTS(
   SELECT 1 FROM public.organization_authorizations a WHERE a.id=NEW.authorization_id
    AND a.organization_id=NEW.organization_id AND a.authorization_confirmed)
  ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS campaign_authority_notification_enrollment ON campaigns;
CREATE TRIGGER campaign_authority_notification_enrollment AFTER INSERT OR UPDATE OF activation_status,authorization_id ON campaigns
 FOR EACH ROW EXECUTE FUNCTION hooklight_enroll_authority_notifications();

-- Extend observation for actual (potentially delayed) sends of enrolled campaigns.
CREATE OR REPLACE FUNCTION hooklight_authority_observation_window() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
 IF NEW.status='sent' AND NEW.sent_at IS NOT NULL THEN
  UPDATE public.campaigns c SET results_close_at=GREATEST(c.results_close_at,NEW.sent_at+INTERVAL '72 hours')
  WHERE c.id=NEW.campaign_id AND c.organization_id=NEW.organization_id AND c.results_closed_at IS NULL
   AND EXISTS(SELECT 1 FROM public.campaign_authority_notification_enrollments n
    WHERE n.campaign_id=c.id AND n.organization_id=c.organization_id AND n.authorization_id=c.authorization_id);
 END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS campaign_authority_observation_window ON campaign_deliveries;
CREATE TRIGGER campaign_authority_observation_window AFTER INSERT OR UPDATE OF status,sent_at ON campaign_deliveries
 FOR EACH ROW EXECUTE FUNCTION hooklight_authority_observation_window();
