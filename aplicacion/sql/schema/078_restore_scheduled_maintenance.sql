-- Daily privacy/administrative jobs. Migration itself performs no business work.
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS anonymized_at timestamptz;
ALTER TABLE participants ADD COLUMN IF NOT EXISTS anonymized_at timestamptz;
CREATE INDEX IF NOT EXISTS campaigns_retention_due ON campaigns(results_closed_at) WHERE anonymized_at IS NULL;

-- Extend the EXISTING durable authority queue and its Mailpit / signed n8n adapter.
ALTER TABLE campaign_authority_notifications ALTER COLUMN campaign_id DROP NOT NULL;
ALTER TABLE campaign_authority_notifications ALTER COLUMN authorization_id DROP NOT NULL;
ALTER TABLE campaign_authority_notifications ALTER COLUMN organization_id DROP NOT NULL;
ALTER TABLE campaign_authority_notifications ADD COLUMN IF NOT EXISTS deduplication_key text;
ALTER TABLE campaign_authority_notifications ADD COLUMN IF NOT EXISTS context jsonb;
ALTER TABLE campaign_authority_notifications ADD COLUMN IF NOT EXISTS recipient_user_id uuid REFERENCES app_users(id);
CREATE UNIQUE INDEX IF NOT EXISTS authority_maintenance_dedup ON campaign_authority_notifications(deduplication_key);
ALTER TABLE campaign_authority_notifications DROP CONSTRAINT IF EXISTS maintenance_authorization_scope;
ALTER TABLE campaign_authority_notifications ADD CONSTRAINT maintenance_authorization_scope
 FOREIGN KEY(organization_id,authorization_id) REFERENCES organization_authorizations(organization_id,id);
ALTER TABLE campaign_authority_notifications DROP CONSTRAINT IF EXISTS maintenance_notification_scope;
ALTER TABLE campaign_authority_notifications ADD CONSTRAINT maintenance_notification_scope CHECK(
 (kind IN ('before_start','before_end','results','started','completed') AND campaign_id IS NOT NULL AND authorization_id IS NOT NULL AND organization_id IS NOT NULL)
 OR (kind='authorization_expiry' AND campaign_id IS NULL AND authorization_id IS NOT NULL AND organization_id IS NOT NULL AND context IS NOT NULL AND jsonb_typeof(context)='object' AND deduplication_key IS NOT NULL)
 OR (kind='operator_digest' AND campaign_id IS NULL AND authorization_id IS NULL AND recipient_user_id IS NOT NULL AND context IS NOT NULL AND jsonb_typeof(context)='object' AND deduplication_key IS NOT NULL));

-- A private transaction witness, containing no identity or reverse map. Runtime
-- cannot create it, even by spoofing a custom GUC. Never disable table triggers.
CREATE TABLE IF NOT EXISTS retention_transactions (
 transaction_id bigint PRIMARY KEY,
 organization_id uuid NOT NULL REFERENCES organizations(id),
 campaign_ids text[] NOT NULL
);
REVOKE ALL ON retention_transactions FROM PUBLIC,hooklight_rls_runtime;
CREATE OR REPLACE FUNCTION hooklight_retention_write_allowed(old_row jsonb) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path=pg_catalog,public AS $$
BEGIN
 IF current_user<>session_user OR current_user='hooklight_rls_runtime' OR NOT pg_has_role(current_user,
  (SELECT relowner FROM pg_class WHERE oid='public.retention_transactions'::regclass),'USAGE') THEN RETURN false; END IF;
 RETURN EXISTS(SELECT 1 FROM public.retention_transactions r WHERE r.transaction_id=txid_current()
  AND r.organization_id::text=old_row->>'organization_id');
END $$;

CREATE FUNCTION hooklight_retention_update_allowed(relation text, old_row jsonb, new_row jsonb)
RETURNS boolean LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE campaign_id text;
BEGIN
 IF NOT public.hooklight_retention_write_allowed(old_row) THEN RETURN false; END IF;
 IF relation NOT IN ('campaigns','ai_campaign_drafts','campaign_emails','campaign_email_revisions',
  'campaign_email_artifacts','campaign_email_recipient_sets','campaign_email_recipient_members',
  'campaign_execution_selections','campaign_execution_items','campaign_manifest_schedules',
  'campaign_schedule_intentions','campaign_execution_units','campaign_revision_requests',
  'campaign_recipient_requests','campaign_review_requests','campaign_selection_requests',
  'campaign_schedule_requests','campaign_revision_reviews','campaign_execution_activations',
  'campaign_revision_reference_bindings','institutional_requests','institutional_recipient_authorizations')
 THEN RETURN false; END IF;
 campaign_id:=CASE WHEN relation='campaigns' THEN old_row->>'id' ELSE old_row->>'campaign_id' END;
 IF campaign_id IS NOT NULL AND NOT EXISTS(
   SELECT FROM public.retention_transactions WHERE transaction_id=txid_current()
     AND campaign_id=ANY(campaign_ids)) THEN RETURN false; END IF;
 IF campaign_id IS NULL AND relation NOT IN ('institutional_requests','institutional_recipient_authorizations') THEN
  RETURN false;
 END IF;
 RETURN NOT EXISTS(
  SELECT FROM jsonb_object_keys(old_row||new_row) AS key
  WHERE old_row->key IS DISTINCT FROM new_row->key
   AND key NOT IN ('name','anonymized_at','description','document','generation_info','subject','sender_name',
    'sender_email','html_body','landing_html','address','payload','source_document','response','result',
    'evidence','scenario','source','notes','detail','context','metadata','reason')
 );
END $$;
REVOKE ALL ON FUNCTION hooklight_retention_update_allowed(text,jsonb,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_retention_update_allowed(text,jsonb,jsonb) TO hooklight_rls_runtime;

-- Add only the scoped UPDATE exception to the installed guards. The 074
-- deletion witness and the evidence-detachment branches remain in place.
DO $merge$
DECLARE name text; definition text;
 guard constant text := ' IF TG_OP=''UPDATE'' AND public.hooklight_retention_update_allowed(TG_TABLE_NAME,to_jsonb(OLD),to_jsonb(NEW)) THEN RETURN NEW; END IF;';
BEGIN
 FOREACH name IN ARRAY ARRAY['hooklight_revision_immutable','hooklight_domain_draft_immutable',
  'hooklight_execution_scope','hooklight_protect_institutional_request','hooklight_campaign_edit_guard'] LOOP
  SELECT pg_get_functiondef(to_regprocedure('public.'||name||'()')) INTO STRICT definition;
  IF definition IS NULL OR strpos(definition,guard)<>0 OR strpos(definition,'hooklight_operational_delete')=0 THEN
   RAISE EXCEPTION 'Definición base inesperada para %',name;
  END IF;
  EXECUTE regexp_replace(definition,'\mBEGIN\M','BEGIN'||guard);
 END LOOP;
END
$merge$;

CREATE OR REPLACE FUNCTION hooklight_anonymized_campaign_guard() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
 IF OLD.anonymized_at IS NOT NULL AND (NEW.anonymized_at IS DISTINCT FROM OLD.anonymized_at
   OR NEW.status NOT IN ('completed','cancelled') OR NEW.is_active OR NEW.tracking_status<>'closed') THEN
  RAISE EXCEPTION 'Una campaña anonimizada no puede reabrirse.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS anonymized_campaign_guard ON campaigns;
CREATE TRIGGER anonymized_campaign_guard BEFORE UPDATE ON campaigns FOR EACH ROW EXECUTE FUNCTION hooklight_anonymized_campaign_guard();
CREATE OR REPLACE FUNCTION hooklight_anonymized_participant_guard() RETURNS trigger
LANGUAGE plpgsql AS $$ BEGIN
 IF OLD.anonymized_at IS NOT NULL AND
  (NEW.anonymized_at IS DISTINCT FROM OLD.anonymized_at OR
   ROW(NEW.name,NEW.first_name,NEW.last_name,NEW.email,NEW.shared_mailbox_label) IS DISTINCT FROM ROW(OLD.name,OLD.first_name,OLD.last_name,OLD.email,OLD.shared_mailbox_label)) THEN
  RAISE EXCEPTION 'Un destinatario anonimizado requiere una nueva ficha y autorización para volver a participar.' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS anonymized_participant_guard ON participants;
CREATE TRIGGER anonymized_participant_guard BEFORE UPDATE ON participants FOR EACH ROW EXECUTE FUNCTION hooklight_anonymized_participant_guard();
-- Eligibility uses accredited closure, never end_date or the scheduled end.
CREATE OR REPLACE FUNCTION hooklight_retention_due(cid text,at_time timestamptz) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,public AS $$
 SELECT COALESCE((SELECT c.status IN ('completed','cancelled') AND c.tracking_status='closed'
  AND c.is_active IS FALSE AND c.results_closed_at IS NOT NULL
  AND a.data_retention_days>=0
  AND c.id NOT LIKE 'defensa-%'
  AND NOT EXISTS(SELECT 1 FROM public.campaigns defense WHERE defense.organization_id=c.organization_id AND defense.id LIKE 'defensa-%')
  AND NOT EXISTS(SELECT 1 FROM public.organization_classifications lifecycle WHERE lifecycle.organization_id=c.organization_id
   AND (lifecycle.archived OR lifecycle.deleted_at IS NOT NULL OR lifecycle.purged_at IS NOT NULL))
  AND (at_time AT TIME ZONE 'America/Argentina/Buenos_Aires')::date
    -(c.results_closed_at AT TIME ZONE 'America/Argentina/Buenos_Aires')::date>=a.data_retention_days
  FROM public.campaigns c JOIN public.organization_authorizations a
   ON a.id=c.authorization_id AND a.organization_id=c.organization_id WHERE c.id=cid),false)
$$;

-- Transient replacement values live only inside this transaction's stack.
-- Preserve dimensions, ownership, UUIDs and evidence hashes. Historical hashes
-- identify the pre-redaction evidence; redacted campaigns cannot execute again.
CREATE OR REPLACE FUNCTION hooklight_retention_scrub(value jsonb,replacements jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,public AS $$
DECLARE result jsonb; item record; text_value text; pair jsonb;
BEGIN
 IF jsonb_typeof(value)='object' THEN
  SELECT COALESCE(jsonb_object_agg(key,CASE WHEN key IN
   ('area','role','age','age_range','age_band','participant_area','participant_role','participant_age_range',
    'organization','organization_name','organization_id','industry','country','province','department','location',
    'authority_first_name','authority_last_name','authority_email','authority_role','contact_name','contact_email','contact_role','contact_phone')
   OR key ~ '(^id$|_id$|_ids$|hash|sha256)' THEN val ELSE public.hooklight_retention_scrub(val,replacements) END),'{}'::jsonb)
   INTO result FROM jsonb_each(value) AS e(key,val);
  RETURN result;
 ELSIF jsonb_typeof(value)='array' THEN
  SELECT COALESCE(jsonb_agg(public.hooklight_retention_scrub(val,replacements) ORDER BY ord),'[]'::jsonb)
   INTO result FROM jsonb_array_elements(value) WITH ORDINALITY AS e(val,ord);
  RETURN result;
 ELSIF jsonb_typeof(value)='string' THEN
  text_value:=value#>>'{}';
  FOR pair IN SELECT val FROM jsonb_array_elements(replacements) AS e(val) LOOP
   text_value:=regexp_replace(text_value,'(?<![[:alnum:]_])'||regexp_replace(pair->>0,'([\\.\[\]{}()*+?^$|])','\\\1','g')||'(?![[:alnum:]_])',pair->>1,'gi');
  END LOOP;
  RETURN to_jsonb(text_value);
 END IF;
 RETURN value;
END $$;

-- Actual campaign participation plus the authorized roster while a campaign has
-- no materialized recipient scope yet. A future draft must protect its roster.
CREATE OR REPLACE VIEW hooklight_retention_participation WITH (security_invoker=true) AS
 SELECT p.organization_id,p.id AS participant_id,linked.campaign_id FROM participants p JOIN (
  SELECT user_id AS participant_id,campaign_id FROM events
  UNION SELECT participant_id,campaign_id FROM ai_campaign_drafts
  UNION SELECT participant_id,campaign_id FROM campaign_deliveries
  UNION SELECT participant_id,campaign_id FROM campaign_email_recipient_members
  UNION SELECT participant_id,campaign_id FROM campaign_email_artifacts
 ) linked ON linked.participant_id=p.id
 UNION
 SELECT p.organization_id,p.id,c.id FROM campaigns c JOIN participants p ON p.organization_id=c.organization_id
  AND (p.intake_submission_id=c.authorization_id OR EXISTS(SELECT 1 FROM institutional_recipient_authorizations a
   WHERE a.authorization_id=c.authorization_id AND a.participant_id=p.id))
 WHERE NOT EXISTS(SELECT 1 FROM campaign_email_recipient_members m WHERE m.campaign_id=c.id)
  AND NOT EXISTS(SELECT 1 FROM ai_campaign_drafts d WHERE d.campaign_id=c.id)
  AND NOT EXISTS(SELECT 1 FROM campaign_deliveries d WHERE d.campaign_id=c.id)
  AND NOT EXISTS(SELECT 1 FROM events e WHERE e.campaign_id=c.id);
REVOKE ALL ON hooklight_retention_participation FROM PUBLIC,hooklight_rls_runtime;

-- Shared signed sources can contain several people. Only enter an identity
-- object whose participant UUID or address belongs to this privacy operation.
-- This avoids redacting another active person's identical first/last name.
CREATE OR REPLACE FUNCTION hooklight_retention_scrub_source(value jsonb,replacements jsonb,people uuid[],addresses text[]) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,public AS $$
DECLARE result jsonb;
BEGIN
 IF jsonb_typeof(value)='object' THEN
  IF COALESCE(value->>'participant_id',value->>'id','')=ANY(people::text[])
   OR lower(COALESCE(value->>'email',value->>'address',''))=ANY(addresses) THEN
   RETURN public.hooklight_retention_scrub(value,replacements);
  END IF;
  SELECT COALESCE(jsonb_object_agg(key,public.hooklight_retention_scrub_source(val,replacements,people,addresses)),'{}'::jsonb)
   INTO result FROM jsonb_each(value) AS e(key,val); RETURN result;
 ELSIF jsonb_typeof(value)='array' THEN
  SELECT COALESCE(jsonb_agg(public.hooklight_retention_scrub_source(val,replacements,people,addresses) ORDER BY ord),'[]'::jsonb)
   INTO result FROM jsonb_array_elements(value) WITH ORDINALITY AS e(val,ord); RETURN result;
 END IF;
 RETURN value;
END $$;

CREATE OR REPLACE FUNCTION hooklight_anonymize_expired(at_time timestamptz DEFAULT now()) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE org record; col record; p record; replacements jsonb; tag text; anonymized integer:=0; deferred integer:=0; n integer;
 people uuid[]; addresses text[]; campaign_ids text[]; predicate text; expression text;
 tables text[]:=ARRAY['campaigns','participants','ai_campaign_drafts','campaign_emails','campaign_email_revisions',
 'campaign_email_artifacts','campaign_email_recipient_sets','campaign_email_recipient_members','campaign_execution_selections',
 'campaign_execution_items','campaign_manifest_schedules','campaign_schedule_intentions','campaign_execution_units',
 'campaign_revision_requests','campaign_recipient_requests','campaign_review_requests','campaign_selection_requests','campaign_schedule_requests',
 'campaign_revision_reviews','campaign_email_requests','campaign_execution_activations','brand_research_runs',
 'campaign_revision_reference_bindings','live_test_runs','live_test_authorizations','local_test_execution_runs',
 'adaptive_training_recommendations','intake_submissions','institutional_requests','institutional_recipient_authorizations',
 'authorization_renewal_links','simulation_workbook_sync']; t text;
BEGIN
 IF current_user='hooklight_rls_runtime' OR NOT pg_has_role(current_user,
  (SELECT relowner FROM pg_class WHERE oid='public.retention_transactions'::regclass),'USAGE') THEN
  RAISE EXCEPTION 'Maintenance owner required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(742395);
 -- Serialize the roster, renewals, creation and snapshot writers. Readers remain available.
 FOREACH t IN ARRAY tables LOOP EXECUTE format('LOCK TABLE public.%I IN SHARE ROW EXCLUSIVE MODE',t); END LOOP;
 LOCK TABLE public.organization_authorizations,public.intake_drafts IN SHARE ROW EXCLUSIVE MODE;
 FOR org IN SELECT DISTINCT c.organization_id FROM public.campaigns c
  WHERE c.anonymized_at IS NULL AND public.hooklight_retention_due(c.id,at_time) ORDER BY c.organization_id LOOP
  SELECT array_agg(c.id) INTO campaign_ids FROM public.campaigns c WHERE c.organization_id=org.organization_id
   AND public.hooklight_retention_due(c.id,at_time)
   AND NOT EXISTS(SELECT 1 FROM public.ai_campaign_drafts d WHERE d.campaign_id=c.id AND d.participant_id IS NULL)
   AND NOT EXISTS(SELECT 1 FROM public.events e WHERE e.campaign_id=c.id AND e.user_id IS NULL)
   AND NOT EXISTS(SELECT 1 FROM public.campaign_deliveries d WHERE d.campaign_id=c.id AND d.status IN ('planned','claimed'))
   AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_units u WHERE u.campaign_id=c.id AND u.state IN ('claimed','dispatching','uncertain'));
  CONTINUE WHEN COALESCE(cardinality(campaign_ids),0)=0;
  SELECT COALESCE(array_agg(person.id),'{}'::uuid[]),COALESCE(array_agg(lower(person.email)),'{}'::text[])
   INTO people,addresses FROM public.participants person WHERE person.organization_id=org.organization_id AND person.anonymized_at IS NULL
   AND EXISTS(SELECT 1 FROM public.hooklight_retention_participation link WHERE link.participant_id=person.id AND link.campaign_id=ANY(campaign_ids))
   AND NOT EXISTS(SELECT 1 FROM public.hooklight_retention_participation link LEFT JOIN public.campaigns c ON c.id=link.campaign_id
    WHERE link.participant_id=person.id AND (c.organization_id IS DISTINCT FROM org.organization_id OR NOT(link.campaign_id=ANY(campaign_ids))));
  replacements:='[]'::jsonb;
  FOR p IN SELECT * FROM public.participants WHERE id=ANY(people) ORDER BY id LOOP
   tag:=left(encode(sha256(convert_to(p.id::text,'UTF8')),'hex'),16);
   -- Longest first, so complete names are removed before individual components.
   FOR t IN SELECT DISTINCT v FROM unnest(ARRAY[p.email,p.name,concat_ws(' ',p.first_name,p.last_name),p.first_name,p.last_name,p.shared_mailbox_label]) v
    WHERE length(trim(v))>0 ORDER BY v LOOP
    replacements:=replacements||jsonb_build_array(jsonb_build_array(t,CASE WHEN lower(t)=lower(p.email)
     THEN 'anonymized.'||p.id::text||'@retention.invalid' ELSE 'Destinatario #'||tag END));
   END LOOP;
  END LOOP;
  -- Also redact HTML-escaped identity literals inside personalized content.
  SELECT COALESCE(jsonb_agg(jsonb_build_array(variant,v->>1)),'[]'::jsonb) INTO replacements
   FROM jsonb_array_elements(replacements) v CROSS JOIN LATERAL (
    SELECT DISTINCT x AS variant FROM unnest(ARRAY[v->>0,
     replace(replace(replace(replace(replace(v->>0,'&','&amp;'),'<','&lt;'),'>','&gt;'),'"','&quot;'),'''','&#x27;'),
     replace(replace(replace(replace(replace(v->>0,'&','&amp;'),'<','&lt;'),'>','&gt;'),'"','&quot;'),'''','&#39;')]) x
   ) variants;
  SELECT COALESCE(jsonb_agg(v ORDER BY length(v->>0) DESC),'[]'::jsonb) INTO replacements FROM jsonb_array_elements(replacements) v;
  INSERT INTO public.retention_transactions VALUES(txid_current(),org.organization_id,campaign_ids);
  -- Explicit table inventory: no events, deliveries, account identities, responsible
  -- authority, guard, metrics, consent flags or analytic dimensions are rewritten.
  FOR col IN SELECT c.table_name,c.column_name,c.data_type FROM information_schema.columns c
   WHERE c.table_schema='public' AND c.table_name=ANY(tables) AND c.data_type IN ('text','jsonb')
    AND c.column_name NOT IN ('name','email','first_name','last_name','shared_mailbox_label')
    AND c.column_name !~ '(^id$|_id$|_ids$|hash|sha256|^contact_|^authority_|^actor_|_snapshot$|^_live_)'
    AND c.column_name NOT IN ('area','role','age_range','participant_area','participant_role','participant_age_range',
     'country','province','department','status','state','approval_status','activation_status','tracking_status','execution_mode','recipient_type',
     'origin','model_kind','generation_mode','command','kind','basis','provenance','decision','provenance','schedule_timezone',
     'authorized_scope','difficulty','processing_status','operator_review_status','resolution','email_state') LOOP
   IF col.table_name IN ('intake_submissions','institutional_requests','institutional_recipient_authorizations','authorization_renewal_links','simulation_workbook_sync') THEN
    -- Shared sources: redact identity objects, not another person's equal name.
    IF col.data_type<>'jsonb' THEN CONTINUE; END IF;
    expression:=format('public.hooklight_retention_scrub_source(%I,$2,$4,$5)',col.column_name);
    predicate:='true';
   ELSIF col.table_name='participants' THEN
    expression:=CASE WHEN col.data_type='jsonb' THEN format('public.hooklight_retention_scrub(%I,$2)',col.column_name)
     ELSE format('(public.hooklight_retention_scrub(to_jsonb(%I),$2)#>>''{}'')',col.column_name) END;
    predicate:='id=ANY($4)';
   ELSE
    expression:=CASE WHEN col.data_type='jsonb' THEN format('public.hooklight_retention_scrub(%I,$2)',col.column_name)
     ELSE format('(public.hooklight_retention_scrub(to_jsonb(%I),$2)#>>''{}'')',col.column_name) END;
    predicate:=CASE WHEN col.table_name='campaigns' THEN 'id=ANY($3)' ELSE 'campaign_id=ANY($3)' END;
   END IF;
   EXECUTE format('UPDATE public.%I SET %I=%s WHERE organization_id=$1 AND %s AND %I IS DISTINCT FROM %s',
    col.table_name,col.column_name,expression,predicate,col.column_name,expression)
    USING org.organization_id,replacements,campaign_ids,people,addresses;
  END LOOP;
  -- Explicit identity columns, kept separate from resource names such as campaign titles.
  UPDATE public.campaign_email_recipient_members SET address=(public.hooklight_retention_scrub(to_jsonb(address),replacements)#>>'{}') WHERE campaign_id=ANY(campaign_ids);
  UPDATE public.campaigns SET name=(public.hooklight_retention_scrub(to_jsonb(name),replacements)#>>'{}') WHERE id=ANY(campaign_ids);
  UPDATE public.campaign_emails SET name=(public.hooklight_retention_scrub(to_jsonb(name),replacements)#>>'{}') WHERE campaign_id=ANY(campaign_ids);
  UPDATE public.intake_drafts d SET snapshot=public.hooklight_retention_scrub_source(d.snapshot,replacements,people,addresses)
   FROM public.organizations o WHERE o.id=org.organization_id AND d.organization_key=lower(regexp_replace(trim(o.name),'\s+',' ','g'))
   AND d.snapshot IS DISTINCT FROM public.hooklight_retention_scrub_source(d.snapshot,replacements,people,addresses);
  UPDATE public.participants SET name='Destinatario #'||left(encode(sha256(convert_to(id::text,'UTF8')),'hex'),16),
   first_name='Destinatario',last_name='#'||left(encode(sha256(convert_to(id::text,'UTF8')),'hex'),16),
   email='anonymized.'||id::text||'@retention.invalid',shared_mailbox_label=CASE WHEN shared_mailbox_label IS NULL THEN NULL ELSE 'Cuenta anonimizada' END,
   anonymized_at=at_time WHERE id=ANY(people);
  UPDATE public.campaigns c SET anonymized_at=at_time WHERE c.id=ANY(campaign_ids) AND c.anonymized_at IS NULL
   AND NOT EXISTS(SELECT 1 FROM public.hooklight_retention_participation link JOIN public.participants person ON person.id=link.participant_id
    WHERE link.campaign_id=c.id AND person.anonymized_at IS NULL);
  GET DIAGNOSTICS n=ROW_COUNT; anonymized:=anonymized+n;
  DELETE FROM public.retention_transactions WHERE transaction_id=txid_current();
 END LOOP;
 SELECT count(*) INTO deferred FROM public.campaigns c WHERE c.anonymized_at IS NULL AND public.hooklight_retention_due(c.id,at_time);
 RETURN jsonb_build_object('anonymized_campaigns',anonymized,'deferred_campaigns',deferred);
END $$;
REVOKE ALL ON FUNCTION hooklight_anonymize_expired(timestamptz) FROM PUBLIC,hooklight_rls_runtime;
