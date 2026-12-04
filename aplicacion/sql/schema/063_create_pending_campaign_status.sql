-- Minimal queue facts only. Do not grant global access to manifests, recipients,
-- artifacts, deliveries or execution payloads to implement an operator badge.
CREATE OR REPLACE FUNCTION hooklight_pending_campaign_status(target_organization UUID,target_campaign TEXT)
RETURNS TABLE(schedule_review BOOLEAN,attention_state TEXT,attention_since TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 WITH permitted AS (
  SELECT c.* FROM public.campaigns c
  WHERE (c.organization_id,c.id)=(target_organization,target_campaign)
   AND ((current_setting('hooklight.token_kind',true)='user' AND public.hooklight_global_read_allowed())
    OR (public.hooklight_current_organization_id()=target_organization
      AND (public.hooklight_read_authority(target_organization,'platform_admin')
        OR public.hooklight_read_authority(target_organization,'campaign_manager')
        OR public.hooklight_read_authority(target_organization,'approver'))))
 ), chosen AS (
  SELECT s.* FROM public.campaign_execution_selections s JOIN permitted c
    ON (s.organization_id,s.campaign_id)=(c.organization_id,c.id) ORDER BY s.version DESC LIMIT 1
 ), agenda AS (
  SELECT s.* FROM public.campaign_manifest_schedules s JOIN permitted c
    ON (s.organization_id,s.campaign_id)=(c.organization_id,c.id) ORDER BY s.version DESC LIMIT 1
 ), errors AS (
  SELECT min(u.updated_at) AS since,bool_or(u.state='uncertain') AS uncertain
  FROM public.campaign_execution_units u JOIN permitted c
    ON (u.organization_id,u.campaign_id)=(c.organization_id,c.id) WHERE u.state IN ('failed','uncertain')
 )
 SELECT NOT EXISTS(
   SELECT 1 FROM agenda s JOIN chosen m
     ON (m.id,m.version)=(s.selection_id,s.selection_version)
   WHERE m.state='selected'
    AND EXISTS(SELECT 1 FROM public.campaign_execution_items x WHERE (x.selection_id,x.selection_version)=(m.id,m.version))
    AND NOT EXISTS(SELECT 1 FROM public.campaign_execution_items x
     WHERE (x.organization_id,x.campaign_id,x.selection_id,x.selection_version)=(m.organization_id,m.campaign_id,m.id,m.version)
      AND (x.revision_id IS DISTINCT FROM (SELECT v.id FROM public.campaign_email_revisions v WHERE v.email_id=x.email_id ORDER BY v.number DESC LIMIT 1)
       OR x.approval_id IS DISTINCT FROM (SELECT v.id FROM public.campaign_revision_reviews v WHERE v.revision_id=x.revision_id ORDER BY v.number DESC LIMIT 1)
       OR (SELECT v.decision FROM public.campaign_revision_reviews v WHERE v.revision_id=x.revision_id ORDER BY v.number DESC LIMIT 1) IS DISTINCT FROM 'approved'
       OR x.set_version IS DISTINCT FROM (SELECT max(v.version) FROM public.campaign_email_recipient_sets v WHERE v.email_id=x.email_id)))
    AND NOT EXISTS(SELECT 1 FROM public.campaign_schedule_intentions i JOIN permitted c ON c.id=i.campaign_id
      WHERE (i.schedule_id,i.schedule_version)=(s.id,s.version)
       AND (i.scheduled_for<c.start_date OR i.scheduled_for>c.end_date))
  ),
  CASE WHEN e.since IS NOT NULL THEN CASE WHEN e.uncertain THEN 'accepted_unconfirmed' ELSE 'failed_or_uncertain' END
    WHEN t.state IN ('accepted_unconfirmed','failed_or_uncertain') THEN t.state END,
  LEAST(e.since,CASE WHEN t.state IN ('accepted_unconfirmed','failed_or_uncertain') THEN t.completed_at END)
 FROM permitted c CROSS JOIN errors e LEFT JOIN public.live_test_runs t
   ON (t.organization_id,t.campaign_id)=(c.organization_id,c.id)
$$;
REVOKE ALL ON FUNCTION hooklight_pending_campaign_status(UUID,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_pending_campaign_status(UUID,TEXT) TO hooklight_rls_runtime;
