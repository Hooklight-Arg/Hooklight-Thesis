-- Additive LOCAL renewal evidence. Pending consent cannot be selected for execution.
ALTER TABLE participants ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE company_systems ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS organization_domains JSONB;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS email_setup_type TEXT;
CREATE TABLE IF NOT EXISTS authorization_renewal_links (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
 token_hash TEXT NOT NULL UNIQUE CHECK(token_hash ~ '^[a-f0-9]{64}$'), source JSONB NOT NULL,
 created_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW()+interval '7 days'), request_id UUID UNIQUE REFERENCES institutional_requests(id) ON DELETE RESTRICT
);
ALTER TABLE authorization_renewal_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE authorization_renewal_links FORCE ROW LEVEL SECURITY;
REVOKE ALL ON authorization_renewal_links FROM PUBLIC,hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_renewal_source(oid UUID) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE a public.organization_authorizations%ROWTYPE; o JSONB; p JSONB;
BEGIN
 SELECT to_jsonb(t) INTO o FROM public.organizations t JOIN public.organization_classifications m ON m.organization_id=t.id
 WHERE t.id=oid AND NOT m.archived AND m.deleted_at IS NULL AND m.purged_at IS NULL;
 IF o IS NULL THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
 SELECT * INTO a FROM public.organization_authorizations WHERE organization_id=oid AND authorization_confirmed ORDER BY created_at DESC,id DESC LIMIT 1;
 IF NOT FOUND THEN RAISE EXCEPTION 'Previous signed authorization required' USING ERRCODE='P0002'; END IF;
 SELECT payload INTO p FROM public.intake_submissions WHERE organization_id=oid AND id=a.id;
 RETURN jsonb_build_object('organization',o,'authorization',to_jsonb(a),'payload',COALESCE(p,'{}'::jsonb),
 'participants',COALESCE((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id) FROM public.participants r WHERE r.organization_id=oid AND r.consent AND r.is_active),'[]'::jsonb),
 'systems',COALESCE((SELECT jsonb_agg(to_jsonb(s) ORDER BY s.id) FROM public.company_systems s WHERE s.organization_id=oid AND s.is_active AND s.approval_status<>'rejected'),'[]'::jsonb));
END $$;

CREATE OR REPLACE FUNCTION hooklight_issue_renewal_link(actor UUID,oid UUID,digest TEXT) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE;
BEGIN
 IF actor::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',true)
 OR current_setting('hooklight.token_kind',true) IS DISTINCT FROM 'user' OR NOT public.hooklight_read_authority(NULL,'platform_admin') THEN
 RAISE EXCEPTION 'Human administrator required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('renewal:'||oid::text,0));
 INSERT INTO public.authorization_renewal_links(organization_id,token_hash,source,created_by)
 VALUES(oid,digest,public.hooklight_renewal_source(oid),actor) RETURNING * INTO l;
 RETURN jsonb_build_object('expires_at',l.expires_at);
END $$;

CREATE OR REPLACE FUNCTION hooklight_load_renewal_link(digest TEXT) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE;
BEGIN
 IF current_setting('hooklight.command',true) IS DISTINCT FROM 'receive_fictional_request' THEN RAISE EXCEPTION 'Invalid command' USING ERRCODE='42501'; END IF;
 SELECT * INTO l FROM public.authorization_renewal_links WHERE token_hash=digest AND expires_at>clock_timestamp();
 IF NOT FOUND OR NOT public.hooklight_read_authority_for_renewal(l.created_by) THEN
 RAISE EXCEPTION 'Renewal unavailable or expired' USING ERRCODE='P0002'; END IF;
 RETURN l.source||jsonb_build_object('request_id',l.request_id);
END $$;

-- Capability revocation follows the issuing administrator's current membership.
CREATE OR REPLACE FUNCTION hooklight_read_authority_for_renewal(actor UUID) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM public.app_users u JOIN public.organization_memberships m ON m.user_id=u.id
 WHERE u.id=actor AND u.is_active AND m.is_active AND m.role='platform_admin')
$$;

CREATE OR REPLACE FUNCTION hooklight_receive_renewal(digest TEXT,rid UUID,body_hash TEXT,body JSONB) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE; prior public.institutional_requests%ROWTYPE; n TEXT[];
BEGIN
 PERFORM public.hooklight_load_renewal_link(digest);
 SELECT * INTO l FROM public.authorization_renewal_links WHERE token_hash=digest FOR UPDATE;
 PERFORM pg_advisory_xact_lock(hashtextextended('renewal:'||l.organization_id::text,0));
 IF l.request_id IS NOT NULL THEN
  SELECT * INTO prior FROM public.institutional_requests WHERE id=l.request_id;
  IF prior.id IS DISTINCT FROM rid OR prior.payload_hash IS DISTINCT FROM body_hash THEN RAISE EXCEPTION 'Conflicting renewal retry' USING ERRCODE='40001'; END IF;
  RETURN jsonb_build_object('id',prior.id,'replayed',true);
 END IF;
 IF public.hooklight_renewal_source(l.organization_id) IS DISTINCT FROM l.source THEN RAISE EXCEPTION 'Organization changed; request a fresh link' USING ERRCODE='40001'; END IF;
 IF (body->'_renewal'->>'previous_authorization_id')::uuid IS DISTINCT FROM (l.source->'authorization'->>'id')::uuid
 OR body->>'authorization_confirmed' IS DISTINCT FROM 'true' OR body->>'final_signature_confirmation' IS DISTINCT FROM 'true'
 OR body->>'instrument_reviewed' IS DISTINCT FROM 'true' THEN RAISE EXCEPTION 'Signed renewal required' USING ERRCODE='23514'; END IF;
 PERFORM public.hooklight_receive_institutional_request(rid,body_hash,body);
 -- Consent is preserved in the immutable request. Operational admission remains false until review.
 n:=string_to_array(body->>'contact_name',' ');
 INSERT INTO public.organization_authorizations(id,organization_id,authority_first_name,authority_last_name,authority_role,authority_email,
 authorization_confirmed,authorized_scope,allowed_start_date,allowed_end_date,authorized_brand_names,notes)
 VALUES(rid,l.organization_id,n[1],array_to_string(n[2:],' '),body->>'contact_role',body->>'contact_email',false,
 'simulacion_controlada_de_phishing',public.hooklight_campaign_window_start((body->>'allowed_start_date')::date),
 public.hooklight_campaign_window_end((body->>'allowed_end_date')::date),
 (SELECT string_agg(x->>'name',', ') FROM jsonb_array_elements(body->'systems') x),body->>'campaign_goal');
 UPDATE public.authorization_renewal_links SET request_id=rid WHERE id=l.id;
 RETURN jsonb_build_object('id',rid,'replayed',false);
END $$;

CREATE OR REPLACE FUNCTION hooklight_review_renewal(actor UUID,rid UUID,expected INTEGER,decision_key UUID,digest TEXT,action TEXT,note TEXT)
RETURNS JSONB LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE l public.authorization_renewal_links%ROWTYPE; p JSONB; response JSONB; item JSONB; pid UUID; sid UUID; ids UUID[]:='{}'; sids UUID[]:='{}'; kind TEXT; prior JSONB;
BEGIN
 -- The original command enforces human authority, expected version and idempotency.
 SELECT result INTO prior FROM public.institutional_request_decisions WHERE request_id=rid AND idempotency_key=decision_key;
 response:=public.hooklight_review_institutional_request(actor,rid,expected,decision_key,digest,action,note);
 IF prior IS NOT NULL THEN RETURN response; END IF;
 SELECT * INTO l FROM public.authorization_renewal_links WHERE request_id=rid FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Renewal missing' USING ERRCODE='P0002'; END IF;
 IF action<>'approved' THEN RETURN response; END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('renewal:'||l.organization_id::text,0));
 IF public.hooklight_renewal_source(l.organization_id) IS DISTINCT FROM l.source THEN RAISE EXCEPTION 'Stale organization; review a fresh renewal' USING ERRCODE='40001'; END IF;
 SELECT payload INTO p FROM public.institutional_requests WHERE id=rid;
 IF public.hooklight_campaign_window_end((p->>'allowed_end_date')::date)<clock_timestamp() THEN RAISE EXCEPTION 'Renewal window expired' USING ERRCODE='40001'; END IF;
 UPDATE public.institutional_requests SET state='linked',version=version+1,organization_id=l.organization_id,
 resolution_actor=actor,resolution_key=decision_key,resolution_hash=digest WHERE id=rid;
 UPDATE public.organizations SET name=p->>'organization_name',industry=p->>'organization_sector',country=p->>'organization_country',
 province=p->>'organization_province',department=p->>'organization_department',corporate_domain=p->>'organization_domain',
 organization_domains=p->'organization_domains',email_setup_type=p->>'email_setup_type',logo_data_url=p->>'organization_logo' WHERE id=l.organization_id;
 INSERT INTO public.intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,processed_at,operator_review_status,operator_reviewed_by,operator_reviewed_at)
 VALUES(rid,l.organization_id,p->>'contact_name',p->>'contact_role',p->>'contact_email',p,'completed',NOW(),'approved',actor,NOW());
 FOR kind IN SELECT unnest(ARRAY['participants','shared_mailboxes']) LOOP
  FOR item IN SELECT value FROM jsonb_array_elements(p->kind) LOOP
   pid:=(item->>'participant_id')::uuid;
   IF pid IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public.participants WHERE id=pid AND organization_id=l.organization_id) THEN
    RAISE EXCEPTION 'Recipient outside organization' USING ERRCODE='42501'; END IF;
   IF pid IS NULL THEN
    pid:=gen_random_uuid();
    INSERT INTO public.participants(id,organization_id,intake_submission_id,name,email,consent) VALUES(pid,l.organization_id,rid,COALESCE(item->>'label',concat_ws(' ',item->>'first_name',item->>'last_name')),item->>'email',true);
   END IF;
   UPDATE public.participants SET name=COALESCE(item->>'label',concat_ws(' ',item->>'first_name',item->>'last_name')),email=lower(item->>'email'),
    first_name=COALESCE(item->>'first_name',item->>'label'),last_name=item->>'last_name',area=item->>'area',role=COALESCE(item->>'role','Casilla compartida'),
    age_range=item->>'age',province=p->>'organization_province',department=item->>'location',recipient_type=CASE WHEN kind='participants' THEN 'individual' ELSE 'shared_mailbox' END,
    shared_mailbox_label=item->>'label',shared_mailbox_usage_scope=item->>'usage_scope',shared_mailbox_estimated_users=(item->>'estimated_users')::int,consent=true,is_active=true WHERE id=pid;
   ids:=array_append(ids,pid);
   INSERT INTO public.institutional_recipient_authorizations(organization_id,authorization_id,participant_id,source_document) VALUES(l.organization_id,rid,pid,item);
  END LOOP;
 END LOOP;
 UPDATE public.participants SET is_active=false,consent=false WHERE organization_id=l.organization_id AND NOT(id=ANY(ids));
 FOR item IN SELECT value FROM jsonb_array_elements(p->'systems') LOOP
  sid:=(item->>'system_id')::uuid;
  IF sid IS NOT NULL AND NOT EXISTS(SELECT 1 FROM public.company_systems WHERE id=sid AND organization_id=l.organization_id) THEN RAISE EXCEPTION 'System outside organization' USING ERRCODE='42501'; END IF;
  IF sid IS NULL THEN
   -- Names are normalized by the same application matcher as initial intake.
   SELECT id INTO sid FROM public.company_systems WHERE organization_id=l.organization_id AND normalized_submitted_name=item->>'normalized_name';
   IF sid IS NULL THEN
    sid:=gen_random_uuid();
    INSERT INTO public.company_systems(id,organization_id,submitted_name,normalized_submitted_name,brand_id)
    VALUES(sid,l.organization_id,item->>'name',item->>'normalized_name',
     (SELECT CASE WHEN count(*)=1 THEN min(id::text)::uuid END FROM
      (SELECT id FROM public.brand_catalog WHERE normalized_name=item->>'normalized_name'
       UNION SELECT brand_id FROM public.brand_aliases WHERE normalized_alias=item->>'normalized_name') matches));
   END IF;
  END IF;
  UPDATE public.company_systems SET submitted_name=item->>'name',sector=item->>'sector',declared_usage=item->>'declared_usage',effective_context=item->>'declared_usage',
   system_visibility=item->>'visibility',approval_status='approved',approved_by=(SELECT email FROM public.app_users WHERE id=actor),approved_at=NOW(),is_active=true,updated_at=NOW() WHERE id=sid;
  sids:=array_append(sids,sid);
 END LOOP;
 UPDATE public.company_systems SET is_active=false,approval_status='rejected' WHERE organization_id=l.organization_id AND NOT(id=ANY(sids));
 UPDATE public.organization_authorizations SET authorization_confirmed=true WHERE id=rid;
 RETURN response;
END $$;

REVOKE ALL ON FUNCTION hooklight_renewal_source(UUID),hooklight_read_authority_for_renewal(UUID),
 hooklight_issue_renewal_link(UUID,UUID,TEXT),hooklight_load_renewal_link(TEXT),hooklight_receive_renewal(TEXT,UUID,TEXT,JSONB),
 hooklight_review_renewal(UUID,UUID,INTEGER,UUID,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_issue_renewal_link(UUID,UUID,TEXT),hooklight_load_renewal_link(TEXT),hooklight_receive_renewal(TEXT,UUID,TEXT,JSONB),
 hooklight_review_renewal(UUID,UUID,INTEGER,UUID,TEXT,TEXT,TEXT) TO hooklight_rls_runtime;
