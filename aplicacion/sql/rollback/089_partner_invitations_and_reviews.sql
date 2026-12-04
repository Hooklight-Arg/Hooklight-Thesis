BEGIN;

DROP FUNCTION IF EXISTS public.hooklight_renewal_link_status(uuid);
DROP FUNCTION IF EXISTS public.hooklight_invitation_request_states();

DROP FUNCTION IF EXISTS public.hooklight_partner_admit_company(uuid, uuid, integer, uuid, text);
DROP FUNCTION IF EXISTS public.hooklight_partner_review_request(uuid, uuid, integer, uuid, text, text, text);
DROP FUNCTION IF EXISTS public.hooklight_admit_renewal(uuid, uuid, uuid, text);
DROP FUNCTION IF EXISTS public.hooklight_partner_intake_request(uuid);
DROP FUNCTION IF EXISTS public.hooklight_partner_intake_requests();
DROP FUNCTION IF EXISTS public.hooklight_partner_request_source(uuid);
DROP FUNCTION IF EXISTS public.hooklight_partner_writer_portfolio();
DROP FUNCTION IF EXISTS public.hooklight_mark_renewal_link_sent(text, boolean);
DROP FUNCTION IF EXISTS public.hooklight_bind_company_invitation(text, uuid);
DROP FUNCTION IF EXISTS public.hooklight_load_company_invitation(text);
DROP FUNCTION IF EXISTS public.hooklight_invitation_revoke(uuid);
DROP FUNCTION IF EXISTS public.hooklight_invitation_reissue(uuid, text);
DROP FUNCTION IF EXISTS public.hooklight_invitation_mark_sent(uuid, boolean);

-- Vuelve la lectura de enlaces de renovacion de la 053.
CREATE OR REPLACE FUNCTION public.hooklight_load_renewal_link(digest text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE;
BEGIN
  IF current_setting('hooklight.command', true) IS DISTINCT FROM 'receive_fictional_request' THEN
    RAISE EXCEPTION 'Invalid command' USING ERRCODE = '42501';
  END IF;
  SELECT * INTO l FROM public.authorization_renewal_links WHERE token_hash = digest AND expires_at > clock_timestamp();
  IF NOT FOUND OR NOT public.hooklight_read_authority_for_renewal(l.created_by) THEN
    RAISE EXCEPTION 'Renewal unavailable or expired' USING ERRCODE = 'P0002';
  END IF;
  RETURN l.source || jsonb_build_object('request_id', l.request_id);
END $$;
DROP FUNCTION IF EXISTS public.hooklight_renewal_issuer_active(uuid, uuid);
DROP FUNCTION IF EXISTS public.hooklight_invitation_issuer_active(uuid, uuid);

DELETE FROM public.operator_notification_reads r USING public.operator_notifications n
 WHERE r.notification_id = n.id AND n.kind = 'partner_request_approved';
DELETE FROM public.operator_notifications WHERE kind = 'partner_request_approved';
ALTER TABLE public.operator_notifications DROP CONSTRAINT IF EXISTS operator_notifications_kind_check;
ALTER TABLE public.operator_notifications ADD CONSTRAINT operator_notifications_kind_check
  CHECK (kind IN ('request_received', 'campaign_started', 'campaign_completed'));

ALTER TABLE public.authorization_renewal_links DROP COLUMN IF EXISTS emailed,
  DROP COLUMN IF EXISTS sent_at, DROP COLUMN IF EXISTS created_at;

DROP POLICY IF EXISTS company_invitation_drafts_admin_read ON public.company_invitation_drafts;
ALTER TABLE public.company_invitation_drafts DROP CONSTRAINT IF EXISTS company_invitation_token_expiry,
  DROP COLUMN IF EXISTS organization_id, DROP COLUMN IF EXISTS request_id, DROP COLUMN IF EXISTS revoked_at,
  DROP COLUMN IF EXISTS emailed, DROP COLUMN IF EXISTS sent_at, DROP COLUMN IF EXISTS expires_at,
  DROP COLUMN IF EXISTS token_hash;

COMMIT;
