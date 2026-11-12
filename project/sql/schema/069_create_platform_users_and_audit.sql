-- Candidate only. Additive, repeatable; do not run on habitual LOCAL before approval.
BEGIN;
CREATE TABLE IF NOT EXISTS platform_audit_installation (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 installed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO platform_audit_installation(singleton) VALUES(true) ON CONFLICT DO NOTHING;
REVOKE ALL ON platform_audit_installation FROM PUBLIC,hooklight_rls_runtime;
-- Removing operator access retains the identity referenced by immutable business history.
CREATE TABLE IF NOT EXISTS platform_operator_removals (
 user_id uuid PRIMARY KEY REFERENCES app_users(id) ON DELETE RESTRICT,
 removed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 removed_by uuid NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
 email text NOT NULL,
 reason text NOT NULL CHECK(length(trim(reason)) BETWEEN 5 AND 500)
);
REVOKE ALL ON platform_operator_removals FROM PUBLIC,hooklight_rls_runtime;
CREATE TABLE IF NOT EXISTS platform_operation_audit (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 actor_user_id uuid, actor_email text NOT NULL, actor_name text NOT NULL,
 actor_role text NOT NULL, actor_kind text NOT NULL,
 request_id text, action text NOT NULL, category text NOT NULL,
 resource_type text NOT NULL, resource_id text, organization_id uuid,
 details jsonb NOT NULL
);
ALTER TABLE platform_operation_audit ADD COLUMN IF NOT EXISTS source_key text;
CREATE UNIQUE INDEX IF NOT EXISTS platform_operation_audit_source ON platform_operation_audit(source_key);
CREATE INDEX IF NOT EXISTS platform_operation_audit_time ON platform_operation_audit(occurred_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS platform_operation_audit_actor ON platform_operation_audit(actor_user_id,occurred_at DESC);
CREATE INDEX IF NOT EXISTS platform_operation_audit_type ON platform_operation_audit(category,occurred_at DESC);
REVOKE ALL ON platform_operation_audit FROM PUBLIC,hooklight_rls_runtime;

CREATE OR REPLACE FUNCTION hooklight_audit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Audit history is append-only' USING ERRCODE='42501'; END $$;
DROP TRIGGER IF EXISTS immutable_operations ON platform_operation_audit;
CREATE TRIGGER immutable_operations BEFORE UPDATE OR DELETE OR TRUNCATE ON platform_operation_audit
FOR EACH STATEMENT EXECUTE FUNCTION hooklight_audit_immutable();
DROP TRIGGER IF EXISTS immutable_operator_removals ON platform_operator_removals;
CREATE TRIGGER immutable_operator_removals BEFORE UPDATE OR DELETE OR TRUNCATE ON platform_operator_removals
FOR EACH STATEMENT EXECUTE FUNCTION hooklight_audit_immutable();

CREATE OR REPLACE FUNCTION hooklight_capture_operation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=public,pg_temp AS $$
DECLARE
 old_row jsonb := CASE WHEN TG_OP='INSERT' THEN '{}'::jsonb ELSE to_jsonb(OLD) END;
 new_row jsonb := CASE WHEN TG_OP='DELETE' THEN '{}'::jsonb ELSE to_jsonb(NEW) END;
 row_data jsonb; aid uuid; actor_email text; actor_name text; fields jsonb;
 before_values jsonb; after_values jsonb; key text; category text; request_action text;
 allowed text[] := ARRAY['email','display_name','role','is_active','status','decision','plan','plan_code',
 'product','product_code','enabled','email_analysis_enabled','verification','commercial_reference',
 'valid_from','valid_until','approved_by','reviewed_by','review_number','number','name','canonical_name',
 'daily_limit','monthly_limit','quota','schedule_timezone','individual_detail_allowed','reason','removed_by','removed_at'];
BEGIN
 IF TG_OP='UPDATE' AND old_row=new_row THEN RETURN NEW; END IF;
 row_data:=CASE WHEN TG_OP='DELETE' THEN old_row ELSE new_row END;
 aid:=nullif(current_setting('hooklight.audit_actor_id',true),'')::uuid;
 IF aid IS NOT NULL THEN
  SELECT u.email,coalesce(nullif(u.display_name,''),u.email) INTO actor_email,actor_name FROM app_users u WHERE u.id=aid;
  IF actor_email IS NULL THEN RAISE EXCEPTION 'Audit actor does not exist' USING ERRCODE='42501'; END IF;
 ELSE actor_email:='Sistema';actor_name:='Proceso del sistema'; END IF;
 SELECT coalesce(jsonb_agg(k ORDER BY k),'[]'::jsonb) INTO fields FROM (
  SELECT k FROM jsonb_object_keys(old_row||new_row) k WHERE old_row->k IS DISTINCT FROM new_row->k
 ) changed;
 before_values:='{}';after_values:='{}';
 FOREACH key IN ARRAY allowed LOOP
  IF old_row->key IS DISTINCT FROM new_row->key THEN
   IF old_row ? key THEN before_values:=before_values||jsonb_build_object(key,old_row->key); END IF;
   IF new_row ? key THEN after_values:=after_values||jsonb_build_object(key,new_row->key); END IF;
  END IF;
 END LOOP;
 category:=CASE
  WHEN TG_TABLE_NAME IN ('app_users','organization_memberships','partner_team_members','platform_operator_removals') THEN 'users'
  WHEN TG_TABLE_NAME LIKE '%reference%' OR TG_TABLE_NAME='brand_catalog' THEN 'references'
  WHEN TG_TABLE_NAME LIKE '%plan%' OR TG_TABLE_NAME LIKE '%entitlement%' OR TG_TABLE_NAME LIKE '%product%' THEN 'plans'
  WHEN TG_TABLE_NAME LIKE '%config%' OR TG_TABLE_NAME LIKE '%setting%' THEN 'configuration'
  ELSE 'operations' END;
 request_action:=nullif(current_setting('hooklight.audit_action',true),'');
 IF request_action ~* 'config|setting|guard/authorization' THEN category:='configuration'; END IF;
 INSERT INTO platform_operation_audit(actor_user_id,actor_email,actor_name,actor_role,actor_kind,request_id,
  action,category,resource_type,resource_id,organization_id,details)
 VALUES(aid,actor_email,actor_name,coalesce(nullif(current_setting('hooklight.audit_role',true),''),'system'),
  coalesce(nullif(current_setting('hooklight.audit_kind',true),''),'system'),
  nullif(current_setting('hooklight.audit_request_id',true),''),coalesce(request_action,TG_OP),category,
  TG_TABLE_NAME,coalesce(row_data->>'id',row_data->>'user_id',row_data->>'organization_id'),
  coalesce(row_data->>'organization_id',row_data->>'partner_organization_id')::uuid,
  jsonb_build_object('operation',TG_OP,'changed_fields',fields,'before',before_values,'after',after_values));
 RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
END $$;

-- Preserve dated operational history held outside the original audit tables.
-- Idempotency caches without a date are not fabricated into dated events.
DO $$ DECLARE t record; actor_column text; date_column text; stmt text; BEGIN
 FOR t IN SELECT table_name FROM information_schema.columns WHERE table_schema='public'
   AND (column_name='actor_user_id' OR column_name='reviewed_by') AND data_type='uuid'
   AND table_name NOT IN ('platform_operation_audit','security_audit_logs','partner_audit_logs')
   GROUP BY table_name LOOP
  SELECT column_name INTO actor_column FROM information_schema.columns WHERE table_schema='public'
   AND table_name=t.table_name AND column_name IN ('actor_user_id','reviewed_by') AND data_type='uuid'
   ORDER BY CASE column_name WHEN 'actor_user_id' THEN 0 ELSE 1 END LIMIT 1;
  SELECT column_name INTO date_column FROM information_schema.columns WHERE table_schema='public'
   AND table_name=t.table_name AND column_name IN ('occurred_at','reviewed_at','created_at','recorded_at','requested_at')
   ORDER BY CASE column_name WHEN 'occurred_at' THEN 0 WHEN 'reviewed_at' THEN 1 WHEN 'created_at' THEN 2 ELSE 3 END LIMIT 1;
  IF date_column IS NULL THEN CONTINUE; END IF;
  stmt:=format($q$
   INSERT INTO platform_operation_audit(occurred_at,actor_user_id,actor_email,actor_name,actor_role,actor_kind,
    action,category,resource_type,resource_id,organization_id,details,source_key)
   SELECT s.%1$I,s.%2$I,coalesce(to_jsonb(s)->>'actor_email',u.email,'Identidad histórica no disponible'),
    coalesce(to_jsonb(s)->>'actor_name',u.display_name,u.email,'Identidad histórica no disponible'),
    coalesce(to_jsonb(s)->>'actor_role','historical'),'historical',coalesce(to_jsonb(s)->>'action','Registro histórico'),
    CASE WHEN %3$L LIKE '%%reference%%' THEN 'references' WHEN %3$L LIKE '%%plan%%' THEN 'plans' ELSE 'operations' END,
    %3$L,coalesce(to_jsonb(s)->>'id',to_jsonb(s)->>'idempotency_key',to_jsonb(s)->>'organization_id'),
    (to_jsonb(s)->>'organization_id')::uuid,
    jsonb_build_object('legacy',true,'identity_source',CASE WHEN to_jsonb(s) ? 'actor_email' THEN 'original_email' ELSE 'original_user_id' END,
     'decision',to_jsonb(s)->'decision','previous_plan',to_jsonb(s)->'previous_plan','new_plan',to_jsonb(s)->'new_plan',
     'previous_state',to_jsonb(s)->'previous_state','version',to_jsonb(s)->'version'),
    %3$L||':'||md5(to_jsonb(s)::text)
   FROM public.%4$I s LEFT JOIN app_users u ON u.id=s.%2$I WHERE s.%1$I IS NOT NULL
   AND s.%1$I < (SELECT installed_at FROM platform_audit_installation WHERE singleton)
   ON CONFLICT(source_key) DO NOTHING
  $q$,date_column,actor_column,t.table_name,t.table_name);
  EXECUTE stmt;
 END LOOP;
END $$;
REVOKE ALL ON FUNCTION hooklight_capture_operation() FROM PUBLIC;
DO $$ DECLARE t record; BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='public'
  AND tablename NOT IN ('platform_operation_audit','platform_audit_installation','security_audit_logs','partner_audit_logs') LOOP
  EXECUTE format('DROP TRIGGER IF EXISTS platform_capture_operation ON public.%I',t.tablename);
  EXECUTE format('CREATE TRIGGER platform_capture_operation AFTER INSERT OR UPDATE OR DELETE ON public.%I FOR EACH ROW EXECUTE FUNCTION hooklight_capture_operation()',t.tablename);
 END LOOP;
END $$;
COMMIT;
