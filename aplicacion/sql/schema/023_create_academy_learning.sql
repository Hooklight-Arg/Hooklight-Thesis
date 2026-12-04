-- Hooklight Academy - aprendizaje breve, progreso privado y métricas agregadas.

CREATE TABLE IF NOT EXISTS academy_personal_progress (
  learner_hash TEXT NOT NULL CHECK (learner_hash ~ '^[a-f0-9]{64}$'),
  lesson_slug TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  completed BOOLEAN NOT NULL DEFAULT FALSE,
  first_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  completed_at TIMESTAMPTZ,
  PRIMARY KEY (learner_hash, lesson_slug, exercise_id),
  CHECK ((completed = TRUE AND completed_at IS NOT NULL) OR completed = FALSE)
);

COMMENT ON COLUMN academy_personal_progress.learner_hash IS
  'Identificador irreversible; Academy no conserva nombre, correo ni contenido de Verify.';

CREATE TABLE IF NOT EXISTS academy_organization_progress (
  id UUID PRIMARY KEY,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  learning_subject_hash TEXT NOT NULL CHECK (learning_subject_hash ~ '^[a-f0-9]{64}$'),
  subject_type TEXT NOT NULL CHECK (subject_type IN ('member', 'shared_mailbox')),
  lesson_slug TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  completed BOOLEAN NOT NULL DEFAULT FALSE,
  first_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  last_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  completed_at TIMESTAMPTZ,
  UNIQUE (organization_id, learning_subject_hash, lesson_slug, exercise_id),
  CHECK ((completed = TRUE AND completed_at IS NOT NULL) OR completed = FALSE)
);

CREATE INDEX IF NOT EXISTS idx_academy_org_progress_summary
ON academy_organization_progress (organization_id, lesson_slug, completed);

ALTER TABLE academy_organization_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE academy_organization_progress FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS academy_organization_progress_isolation ON academy_organization_progress;
CREATE POLICY academy_organization_progress_isolation ON academy_organization_progress
  USING (organization_id = hooklight_current_organization_id())
  WITH CHECK (organization_id = hooklight_current_organization_id());

GRANT SELECT, INSERT, UPDATE ON academy_organization_progress TO hooklight_rls_runtime;
