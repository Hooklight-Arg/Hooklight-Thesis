BEGIN;
DO $$BEGIN
 IF EXISTS (SELECT FROM internal_verify_consultations) OR EXISTS (SELECT FROM team_support_activity) THEN
  RAISE EXCEPTION 'Preservá la actividad interna y de soporte antes de revertir 082';
 END IF;
END$$;
DROP TABLE internal_verify_consultations;
DROP TABLE team_support_activity;
DROP POLICY internal_guard_authority ON email_ai_analyses;
DROP POLICY internal_academy_authority ON academy_organization_progress;
DROP FUNCTION public.hooklight_internal_product_organization(uuid);
ALTER TABLE participants DROP CONSTRAINT participants_exclude_internal_workspace;
ALTER TABLE campaigns DROP CONSTRAINT campaigns_exclude_internal_workspace;
-- Preserve the platform identity and immutable audit records.
COMMIT;
