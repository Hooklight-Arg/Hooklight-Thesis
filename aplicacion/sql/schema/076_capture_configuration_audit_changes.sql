-- Extends the existing capture function. No changes to stored evidence or immutable triggers.
CREATE OR REPLACE FUNCTION public.hooklight_capture_operation()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
 old_row jsonb := CASE WHEN TG_OP='INSERT' THEN '{}'::jsonb ELSE to_jsonb(OLD) END;
 new_row jsonb := CASE WHEN TG_OP='DELETE' THEN '{}'::jsonb ELSE to_jsonb(NEW) END;
 row_data jsonb; aid uuid; actor_email text; actor_name text; fields jsonb;
 before_values jsonb; after_values jsonb; key text; category text; request_action text;
 allowed text[] := ARRAY['platform_role','platform_operator_active','operator_scope_restricted','organization_id','user_id','email','display_name','role','is_active','status','decision','plan','plan_code',
 'product','product_code','enabled','email_analysis_enabled','verification','commercial_reference',
 'valid_from','valid_until','approved_by','reviewed_by','review_number','number','name','canonical_name',
 'daily_limit','monthly_limit','quota','schedule_timezone','individual_detail_allowed','reason','removed_by','removed_at'];
BEGIN IF TG_OP='UPDATE' AND
 (to_jsonb(OLD) - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(to_jsonb(OLD)) k WHERE k ~ '^_live_')) =
 (to_jsonb(NEW) - ARRAY['organization_id_snapshot','organization_name_snapshot','organization_live_id'] - ARRAY(SELECT k FROM jsonb_object_keys(to_jsonb(NEW)) k WHERE k ~ '^_live_')) THEN RETURN NEW; END IF;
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
 -- Record only the known, non-secret configuration settings that actually changed.
 IF TG_TABLE_NAME='platform_configuration' AND TG_OP='UPDATE' THEN
  FOREACH key IN ARRAY ARRAY['email_transport','allowed_start','allowed_end','work_start','work_end',
   'daily_max','weekly_min','weekly_max','results_hours','timezone','holidays_mode','holiday_extras',
   'ai_provider','analysis_ai','search_provider','admin_notifications'] LOOP
   IF old_row->'document'->key IS DISTINCT FROM new_row->'document'->key THEN
    before_values:=before_values||jsonb_build_object(key,old_row->'document'->key);
    after_values:=after_values||jsonb_build_object(key,new_row->'document'->key);
   END IF;
  END LOOP;
 END IF;

 category:=CASE
  WHEN TG_TABLE_NAME IN ('app_users','organization_memberships','partner_team_members','platform_operator_removals','operator_scopes') THEN 'users'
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
END $function$
;
