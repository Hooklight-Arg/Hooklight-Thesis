-- B02: sidecar metadata only. Never rewrite organizations or historical evidence.
CREATE TABLE IF NOT EXISTS organization_classifications (
  organization_id UUID PRIMARY KEY REFERENCES organizations(id) ON DELETE RESTRICT,
  classification TEXT NOT NULL DEFAULT 'unclassified'
    CHECK (classification IN ('operational','demo','qa','live_test','unclassified')),
  source TEXT NOT NULL DEFAULT 'legacy_unclassified'
    CHECK (source IN ('legacy_unclassified','live_test_runs','admin_review')),
  reason TEXT NOT NULL DEFAULT 'Sin evidencia suficiente para clasificar.',
  archived BOOLEAN NOT NULL DEFAULT FALSE,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
  updated_by UUID REFERENCES app_users(id) ON DELETE RESTRICT,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS organization_classification_history (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  actor_user_id UUID REFERENCES app_users(id) ON DELETE RESTRICT,
  previous_value JSONB,
  new_value JSONB NOT NULL,
  reason TEXT NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE organization_classifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_classifications FORCE ROW LEVEL SECURITY;
ALTER TABLE organization_classification_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_classification_history FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS organization_classifications_read ON organization_classifications;
CREATE POLICY organization_classifications_read ON organization_classifications FOR SELECT
USING (organization_id = hooklight_current_organization_id());
DROP POLICY IF EXISTS organization_classification_history_read ON organization_classification_history;
CREATE POLICY organization_classification_history_read ON organization_classification_history FOR SELECT
USING (organization_id = hooklight_current_organization_id());
REVOKE ALL ON organization_classifications, organization_classification_history FROM PUBLIC;
REVOKE ALL ON organization_classifications, organization_classification_history FROM hooklight_rls_runtime;
GRANT SELECT ON organization_classifications, organization_classification_history TO hooklight_rls_runtime;

-- A run is evidence only with matching tenant/campaign and no ordinary campaign
-- in the same organization. Names (including 'QA') are deliberately irrelevant.
WITH inserted AS (
  INSERT INTO organization_classifications (organization_id,classification,source,reason)
  SELECT o.id,
    CASE WHEN proof.is_live THEN 'live_test' ELSE 'unclassified' END,
    CASE WHEN proof.is_live THEN 'live_test_runs' ELSE 'legacy_unclassified' END,
    CASE WHEN proof.is_live THEN 'Vínculo exclusivo acreditado con live_test_runs.'
         ELSE 'Sin evidencia suficiente para clasificar.' END
  FROM organizations o
  CROSS JOIN LATERAL (
    SELECT EXISTS (SELECT 1 FROM live_test_runs r JOIN campaigns c ON c.id=r.campaign_id
                   AND c.organization_id=r.organization_id WHERE r.organization_id=o.id)
      AND NOT EXISTS (SELECT 1 FROM campaigns c WHERE c.organization_id=o.id
        AND NOT EXISTS (SELECT 1 FROM live_test_runs r WHERE r.campaign_id=c.id AND r.organization_id=o.id)) AS is_live
  ) proof
  ON CONFLICT (organization_id) DO NOTHING
  RETURNING *
)
INSERT INTO organization_classification_history (organization_id,new_value,reason)
SELECT organization_id,to_jsonb(inserted),reason FROM inserted;

CREATE OR REPLACE FUNCTION hooklight_initialize_organization_classification() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
BEGIN
  WITH inserted AS (
    INSERT INTO public.organization_classifications(organization_id) VALUES(NEW.id)
    ON CONFLICT DO NOTHING RETURNING *
  ) INSERT INTO public.organization_classification_history(organization_id,new_value,reason)
    SELECT organization_id,to_jsonb(inserted),reason FROM inserted;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS initialize_organization_classification ON organizations;
CREATE TRIGGER initialize_organization_classification AFTER INSERT ON organizations
FOR EACH ROW EXECUTE FUNCTION hooklight_initialize_organization_classification();

CREATE OR REPLACE FUNCTION hooklight_classify_new_live_organization() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE previous public.organization_classifications%ROWTYPE;
DECLARE current_value public.organization_classifications%ROWTYPE;
BEGIN
  SELECT * INTO previous FROM public.organization_classifications
    WHERE organization_id=NEW.organization_id FOR UPDATE;
  IF previous.source='legacy_unclassified'
     AND EXISTS (SELECT 1 FROM public.campaigns WHERE id=NEW.campaign_id AND organization_id=NEW.organization_id)
     AND NOT EXISTS (SELECT 1 FROM public.campaigns c WHERE c.organization_id=NEW.organization_id
       AND NOT EXISTS (SELECT 1 FROM public.live_test_runs r WHERE r.campaign_id=c.id AND r.organization_id=c.organization_id)) THEN
    UPDATE public.organization_classifications SET classification='live_test',source='live_test_runs',
      reason='Vínculo exclusivo acreditado con live_test_runs.',version=version+1,updated_at=NOW()
      WHERE organization_id=NEW.organization_id RETURNING * INTO current_value;
    INSERT INTO public.organization_classification_history(organization_id,previous_value,new_value,reason)
      VALUES(NEW.organization_id,to_jsonb(previous),to_jsonb(current_value),current_value.reason);
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS classify_new_live_organization ON live_test_runs;
CREATE TRIGGER classify_new_live_organization AFTER INSERT ON live_test_runs
FOR EACH ROW EXECUTE FUNCTION hooklight_classify_new_live_organization();

-- Read projection uses the existing membership enumeration; it never grants a
-- membership. Callable by the trusted backend connection, not the runtime role.
CREATE OR REPLACE FUNCTION hooklight_organization_directory(requesting_user_id UUID)
RETURNS TABLE(organization_id UUID,organization_name TEXT,classification TEXT,source TEXT,
             archived BOOLEAN,version INTEGER,alerts JSONB)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
 SELECT o.organization_id,o.organization_name,COALESCE(m.classification,'unclassified'),
   COALESCE(m.source,'legacy_unclassified'),COALESCE(m.archived,FALSE),COALESCE(m.version,1),
   COALESCE((SELECT jsonb_agg(jsonb_build_object('campaign_id',r.campaign_id,
      'state',r.state,'campaign_status',c.status) ORDER BY r.campaign_id)
     FROM public.live_test_runs r JOIN public.campaigns c ON c.id=r.campaign_id AND c.organization_id=r.organization_id
     WHERE r.organization_id=o.organization_id AND (
       r.state IN ('armed','reserved','accepted_unconfirmed','failed_or_uncertain') OR c.is_active OR c.status='running')),'[]'::jsonb)
 FROM public.hooklight_operator_organizations(requesting_user_id) o
 LEFT JOIN public.organization_classifications m ON m.organization_id=o.organization_id
 WHERE EXISTS(SELECT 1 FROM public.app_users WHERE id=requesting_user_id AND is_active)
$$;

CREATE OR REPLACE FUNCTION hooklight_update_organization_classification(
  requesting_user_id UUID, target_organization UUID, expected_version INTEGER,
  target_classification TEXT, target_archived BOOLEAN, review_reason TEXT
) RETURNS JSONB
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
DECLARE previous public.organization_classifications%ROWTYPE;
DECLARE current_value public.organization_classifications%ROWTYPE;
BEGIN
  IF target_organization IS DISTINCT FROM public.hooklight_current_organization_id()
     OR requesting_user_id::text IS DISTINCT FROM current_setting('hooklight.actor_user_id',TRUE)
     OR NOT EXISTS(SELECT 1 FROM public.organization_memberships m JOIN public.app_users u ON u.id=m.user_id
         WHERE m.user_id=requesting_user_id AND m.role='platform_admin' AND m.is_active AND u.is_active) THEN
    RAISE EXCEPTION 'Classification authority denied' USING ERRCODE='42501';
  END IF;
  IF review_reason IS NULL OR length(trim(review_reason)) < 10 OR length(review_reason)>1000
     OR target_classification IS NULL OR target_classification NOT IN ('operational','demo','qa','live_test','unclassified')
     OR target_archived IS NULL OR expected_version IS NULL THEN
    RAISE EXCEPTION 'Invalid classification request' USING ERRCODE='22023';
  END IF;
  SELECT * INTO previous FROM public.organization_classifications WHERE organization_id=target_organization FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'Organization unavailable' USING ERRCODE='P0002'; END IF;
  IF previous.version<>expected_version THEN RAISE EXCEPTION 'Classification changed; reload' USING ERRCODE='40001'; END IF;
  UPDATE public.organization_classifications SET classification=target_classification,archived=target_archived,
    source='admin_review',reason=trim(review_reason),updated_by=requesting_user_id,updated_at=NOW(),version=version+1
    WHERE organization_id=target_organization RETURNING * INTO current_value;
  INSERT INTO public.organization_classification_history(organization_id,actor_user_id,previous_value,new_value,reason)
    VALUES(target_organization,requesting_user_id,to_jsonb(previous),to_jsonb(current_value),current_value.reason);
  RETURN to_jsonb(current_value);
END $$;
REVOKE ALL ON FUNCTION hooklight_initialize_organization_classification() FROM PUBLIC;
REVOKE ALL ON FUNCTION hooklight_classify_new_live_organization() FROM PUBLIC;
REVOKE ALL ON FUNCTION hooklight_organization_directory(UUID) FROM PUBLIC,hooklight_rls_runtime;
REVOKE ALL ON FUNCTION hooklight_update_organization_classification(UUID,UUID,INTEGER,TEXT,BOOLEAN,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hooklight_update_organization_classification(UUID,UUID,INTEGER,TEXT,BOOLEAN,TEXT) TO hooklight_rls_runtime;
