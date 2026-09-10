-- Distingue personas autorizadas de casillas compartidas sin cambiar las
-- claves historicas usadas por tracking, borradores y agenda.

ALTER TABLE participants
ADD COLUMN IF NOT EXISTS recipient_type TEXT NOT NULL DEFAULT 'individual',
ADD COLUMN IF NOT EXISTS shared_mailbox_label TEXT,
ADD COLUMN IF NOT EXISTS shared_mailbox_usage_scope TEXT,
ADD COLUMN IF NOT EXISTS shared_mailbox_estimated_users INTEGER,
ADD COLUMN IF NOT EXISTS intake_submission_id UUID REFERENCES intake_submissions(id) ON DELETE SET NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'participants_recipient_type_valid'
      AND conrelid = 'participants'::regclass
  ) THEN
    ALTER TABLE participants
      ADD CONSTRAINT participants_recipient_type_valid
      CHECK (recipient_type IN ('individual', 'shared_mailbox'));
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'participants_shared_mailbox_metadata_valid'
      AND conrelid = 'participants'::regclass
  ) THEN
    ALTER TABLE participants
      ADD CONSTRAINT participants_shared_mailbox_metadata_valid
      CHECK (
        (
          recipient_type = 'individual'
          AND shared_mailbox_label IS NULL
          AND shared_mailbox_usage_scope IS NULL
          AND shared_mailbox_estimated_users IS NULL
        )
        OR
        (
          recipient_type = 'shared_mailbox'
          AND NULLIF(BTRIM(shared_mailbox_label), '') IS NOT NULL
          AND shared_mailbox_usage_scope IN ('single_area', 'multiple_areas', 'organization')
          AND shared_mailbox_estimated_users BETWEEN 2 AND 1000
        )
      );
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_participants_organization_recipient_type
ON participants (organization_id, recipient_type);

CREATE INDEX IF NOT EXISTS idx_participants_intake_submission
ON participants (intake_submission_id)
WHERE intake_submission_id IS NOT NULL;

COMMENT ON COLUMN participants.recipient_type IS
  'individual identifica una persona; shared_mailbox identifica una casilla medida por direccion y proceso';
COMMENT ON COLUMN participants.shared_mailbox_label IS
  'Nombre funcional de la casilla; no representa ni identifica a una persona';

CREATE OR REPLACE FUNCTION hooklight_sync_intake_recipients()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
  INSERT INTO participants (
    id, name, email, consent, organization_id, first_name, last_name, area, role,
    age_range, province, department, recipient_type, shared_mailbox_label,
    shared_mailbox_usage_scope, shared_mailbox_estimated_users, intake_submission_id
  )
  SELECT
    md5(NEW.id::text || ':' || LOWER(recipient.email))::uuid,
    recipient.display_name,
    LOWER(recipient.email),
    TRUE,
    NEW.organization_id,
    recipient.first_name,
    recipient.last_name,
    recipient.area,
    recipient.role,
    recipient.age_range,
    NULLIF(NEW.payload->>'organization_province', ''),
    recipient.location,
    recipient.recipient_type,
    recipient.shared_mailbox_label,
    recipient.shared_mailbox_usage_scope,
    recipient.shared_mailbox_estimated_users,
    NEW.id
  FROM (
    SELECT
      BTRIM(CONCAT_WS(' ', item->>'first_name', item->>'last_name')) AS display_name,
      item->>'email' AS email,
      item->>'first_name' AS first_name,
      NULLIF(item->>'last_name', '') AS last_name,
      NULLIF(item->>'area', '') AS area,
      NULLIF(item->>'role', '') AS role,
      NULLIF(item->>'age', '') AS age_range,
      NULLIF(item->>'location', '') AS location,
      'individual'::TEXT AS recipient_type,
      NULL::TEXT AS shared_mailbox_label,
      NULL::TEXT AS shared_mailbox_usage_scope,
      NULL::INTEGER AS shared_mailbox_estimated_users
    FROM jsonb_array_elements(COALESCE(NEW.payload->'participants', '[]'::jsonb)) item

    UNION ALL

    SELECT
      item->>'label' AS display_name,
      item->>'email' AS email,
      item->>'label' AS first_name,
      NULL::TEXT AS last_name,
      NULLIF(item->>'area', '') AS area,
      'Casilla compartida'::TEXT AS role,
      NULL::TEXT AS age_range,
      NULLIF(item->>'location', '') AS location,
      'shared_mailbox'::TEXT AS recipient_type,
      item->>'label' AS shared_mailbox_label,
      COALESCE(NULLIF(item->>'usage_scope', ''), 'single_area') AS shared_mailbox_usage_scope,
      (item->>'estimated_users')::INTEGER AS shared_mailbox_estimated_users
    FROM jsonb_array_elements(COALESCE(NEW.payload->'shared_mailboxes', '[]'::jsonb)) item
  ) recipient
  WHERE NULLIF(BTRIM(recipient.email), '') IS NOT NULL
  ON CONFLICT (email) DO UPDATE SET
    name = EXCLUDED.name,
    consent = TRUE,
    organization_id = EXCLUDED.organization_id,
    first_name = EXCLUDED.first_name,
    last_name = EXCLUDED.last_name,
    area = EXCLUDED.area,
    role = EXCLUDED.role,
    age_range = EXCLUDED.age_range,
    province = EXCLUDED.province,
    department = EXCLUDED.department,
    recipient_type = EXCLUDED.recipient_type,
    shared_mailbox_label = EXCLUDED.shared_mailbox_label,
    shared_mailbox_usage_scope = EXCLUDED.shared_mailbox_usage_scope,
    shared_mailbox_estimated_users = EXCLUDED.shared_mailbox_estimated_users,
    intake_submission_id = EXCLUDED.intake_submission_id;

  RETURN NEW;
END
$$;

DROP TRIGGER IF EXISTS intake_submissions_sync_recipients ON intake_submissions;
CREATE TRIGGER intake_submissions_sync_recipients
AFTER INSERT OR UPDATE OF payload, organization_id
ON intake_submissions
FOR EACH ROW EXECUTE FUNCTION hooklight_sync_intake_recipients();
