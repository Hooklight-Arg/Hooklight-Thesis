BEGIN;
CREATE TABLE public.institutional_receipt_files (
 request_id uuid PRIMARY KEY REFERENCES public.institutional_requests(id) ON DELETE RESTRICT,
 document bytea NOT NULL CHECK (octet_length(document) BETWEEN 1 AND 16777216),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.partner_consent_links (
 token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash)=32),
 portfolio_id uuid NOT NULL,
 client_id uuid NOT NULL,
 organization_id uuid NOT NULL REFERENCES public.organizations(id) ON DELETE CASCADE,
 expires_at timestamptz NOT NULL DEFAULT now()+interval '7 days',
 request_id uuid UNIQUE REFERENCES public.institutional_requests(id) ON DELETE RESTRICT,
 FOREIGN KEY(portfolio_id,client_id) REFERENCES public.partner_clients(partner_organization_id,id) ON DELETE CASCADE
);
CREATE TABLE public.partner_client_settings (
 portfolio_id uuid NOT NULL,
 client_id uuid PRIMARY KEY,
 difficulty text NOT NULL CHECK (difficulty IN ('baja','media','alta')),
 reminders boolean NOT NULL,
 FOREIGN KEY(portfolio_id,client_id) REFERENCES public.partner_clients(partner_organization_id,id) ON DELETE CASCADE
);
ALTER TABLE public.partner_client_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_client_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY partner_client_settings_scope ON public.partner_client_settings
 USING (portfolio_id=public.hooklight_current_organization_id() AND portfolio_id IN (SELECT id FROM public.hooklight_partner_portfolios()));
GRANT SELECT,INSERT,UPDATE ON public.partner_client_settings TO hooklight_rls_runtime;
CREATE TABLE public.partner_campaign_notes (
 portfolio_id uuid NOT NULL,
 client_id uuid NOT NULL,
 campaign_id text NOT NULL,
 note text NOT NULL CHECK (length(note)<=1200),
 PRIMARY KEY(client_id,campaign_id),
 FOREIGN KEY(portfolio_id,client_id) REFERENCES public.partner_clients(partner_organization_id,id) ON DELETE CASCADE
);
ALTER TABLE public.partner_campaign_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_campaign_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY partner_campaign_notes_scope ON public.partner_campaign_notes
 USING (portfolio_id=public.hooklight_current_organization_id() AND portfolio_id IN (SELECT id FROM public.hooklight_partner_portfolios()));
GRANT SELECT,INSERT,UPDATE ON public.partner_campaign_notes TO hooklight_rls_runtime;
ALTER TABLE public.partner_client_authorizations ADD COLUMN institutional_request_id uuid
 REFERENCES public.institutional_requests(id) ON DELETE RESTRICT;
REVOKE ALL ON public.partner_consent_links,public.institutional_receipt_files FROM PUBLIC,hooklight_rls_runtime;
CREATE FUNCTION public.hooklight_submit_partner_plan_change(target uuid, request_id uuid, product text, request text)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE portfolio uuid:=public.hooklight_current_organization_id();
DECLARE operational_id uuid;
DECLARE actor uuid:=NULLIF(current_setting('hooklight.actor_user_id',true),'')::uuid;
DECLARE body jsonb;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.organization_memberships m WHERE m.organization_id=portfolio
   AND m.user_id=actor AND m.is_active AND m.role IN ('partner_admin','partner_manager'))
 OR product NOT IN ('simulator','guard','verify','academy') OR length(request) NOT BETWEEN 10 AND 1200 THEN
   RAISE EXCEPTION 'Partner plan request denied' USING ERRCODE='42501';
 END IF;
 SELECT s.organization_id INTO STRICT operational_id FROM public.hooklight_partner_client_scope(target) s;
 SELECT jsonb_build_object('_partner_plan',true,'organization_name',coalesce(p.trade_name,p.legal_name),
   'campaign_title','Cambio de plan de '||product,'product',product,'request',request) INTO STRICT body
 FROM public.partner_clients p WHERE p.id=target AND p.partner_organization_id=portfolio;
 INSERT INTO public.institutional_requests(id,payload_hash,payload,organization_id)
 VALUES(request_id,encode(sha256(convert_to(body::text,'UTF8')),'hex'),body,operational_id);
 INSERT INTO public.partner_campaign_requests VALUES(request_id,portfolio,target);
 INSERT INTO public.partner_audit_logs(id,partner_organization_id,actor_user_id,actor_email,actor_role,
   action,resource_type,resource_id,details)
 SELECT gen_random_uuid(),portfolio,u.id,u.email,m.role,'partner.plan_change.requested','partner_client',target,
        jsonb_build_object('request_id',request_id,'product',product)
 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
 WHERE u.id=actor AND m.organization_id=portfolio;
 RETURN request_id;
END $$;
REVOKE ALL ON FUNCTION public.hooklight_submit_partner_plan_change(uuid,uuid,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.hooklight_submit_partner_plan_change(uuid,uuid,text,text) TO hooklight_rls_runtime;
COMMIT;
