-- Rollback 093 · B4 inscripción de partners.
-- No borra las organizaciones ni los usuarios creados por inscripciones aprobadas: son datos
-- operativos (se gestionan desde el directorio y el equipo del partner).
BEGIN;
DROP TABLE IF EXISTS public.partner_activation_tokens;
DROP TABLE IF EXISTS public.partner_enrollments;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM public.operator_notifications WHERE kind = 'partner_enrollment_submitted') THEN
    ALTER TABLE public.operator_notifications DROP CONSTRAINT operator_notifications_kind_check;
    ALTER TABLE public.operator_notifications ADD CONSTRAINT operator_notifications_kind_check
      CHECK (kind IN ('request_received', 'campaign_started', 'campaign_completed', 'partner_request_approved',
                      'partner_campaign_launched'));
  ELSE
    RAISE NOTICE 'Quedan avisos de inscripción (son inmutables): se conserva el tipo partner_enrollment_submitted.';
  END IF;
END $$;
COMMIT;
