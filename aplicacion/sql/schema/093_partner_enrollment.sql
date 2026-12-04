-- 093 · B4: inscripción de partners por invitación de Hooklight (decisión de Martina, 17/11).
--
-- Circuito LOCAL, igual que las invitaciones de empresas (087/089):
--   1. Hooklight (administración de plataforma) carga el correo de un interesado: enlace personal
--      de 7 días + correo de invitación.
--   2. El interesado completa la inscripción y acepta los Términos del Programa de Partners.
--   3. Hooklight aprueba o rechaza. Al aprobar se crean la organización partner (perfil, suscripción
--      «Clientes», revisión aprobada) y su administrador SIN contraseña.
--   4. El administrador recibe la bienvenida con un enlace de activación (7 días, un solo uso) y
--      elige su contraseña.
-- Los enlaces viajan en el fragmento (#) de la URL; acá solo se guarda su huella SHA-256.
-- Las dos tablas se usan solo desde el servidor (conexión privilegiada, como el recupero de
-- contraseña): el rol de ejecución con RLS no tiene acceso. organization_id es una referencia
-- histórica sin clave foránea, para no sumar dependencias al archivado/borrado de organizaciones.

BEGIN;

CREATE TABLE public.partner_enrollments (
    id uuid PRIMARY KEY,
    contact_email text NOT NULL CHECK (char_length(contact_email) BETWEEN 3 AND 254),
    contact_name text CHECK (char_length(contact_name) <= 160),
    message text CHECK (char_length(message) <= 2000),
    created_by uuid NOT NULL REFERENCES public.app_users(id) ON DELETE RESTRICT,
    created_by_name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    token_hash text UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz,
    sent_at timestamptz,
    emailed boolean NOT NULL DEFAULT false,
    revoked_at timestamptz,
    application jsonb CHECK (application IS NULL OR jsonb_typeof(application) = 'object'),
    terms_version text,
    submitted_at timestamptz,
    decision text CHECK (decision IN ('approved', 'rejected')),
    decided_by uuid REFERENCES public.app_users(id) ON DELETE SET NULL,
    decided_by_name text,
    decided_at timestamptz,
    decision_note text CHECK (char_length(decision_note) <= 1000),
    organization_id uuid,
    admin_user_id uuid REFERENCES public.app_users(id) ON DELETE SET NULL,
    activation_sent_at timestamptz,
    activated_at timestamptz,
    CHECK ((token_hash IS NULL) = (expires_at IS NULL)),
    CHECK ((submitted_at IS NULL) = (application IS NULL)),
    CHECK ((submitted_at IS NULL) = (terms_version IS NULL)),
    CHECK ((decision IS NULL) = (decided_at IS NULL)),
    CHECK (decision IS NULL OR submitted_at IS NOT NULL),
    CHECK (revoked_at IS NULL OR (submitted_at IS NULL AND decision IS NULL)),
    CHECK (activated_at IS NULL OR decision = 'approved')
);

CREATE INDEX partner_enrollments_created ON public.partner_enrollments (created_at DESC, id DESC);
-- Una sola invitación abierta por correo: para volver a mandarla se reenvía o se revoca.
CREATE UNIQUE INDEX partner_enrollments_open_email ON public.partner_enrollments (lower(contact_email))
    WHERE revoked_at IS NULL AND submitted_at IS NULL;

CREATE TABLE public.partner_activation_tokens (
    digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
    enrollment_id uuid NOT NULL REFERENCES public.partner_enrollments(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp() + interval '7 days'),
    used_at timestamptz
);
CREATE INDEX partner_activation_tokens_user ON public.partner_activation_tokens (user_id);

ALTER TABLE public.partner_enrollments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_enrollments FORCE ROW LEVEL SECURITY;
ALTER TABLE public.partner_activation_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_activation_tokens FORCE ROW LEVEL SECURITY;
REVOKE ALL ON public.partner_enrollments, public.partner_activation_tokens FROM PUBLIC;

-- Aviso en la campanita del operativo cuando llega una inscripción.
ALTER TABLE public.operator_notifications DROP CONSTRAINT operator_notifications_kind_check;
ALTER TABLE public.operator_notifications ADD CONSTRAINT operator_notifications_kind_check
  CHECK (kind IN ('request_received', 'campaign_started', 'campaign_completed', 'partner_request_approved',
                  'partner_campaign_launched', 'partner_enrollment_submitted'));

COMMIT;
