-- Candidate only. Additive, no plan tables and no rewrite of existing history.
BEGIN;
ALTER TABLE verify_consultations ADD COLUMN IF NOT EXISTS analysis_details jsonb;
ALTER TABLE verify_consultations ADD COLUMN IF NOT EXISTS learning_subject_hash text;
ALTER TABLE personal_guard_analyses ADD COLUMN IF NOT EXISTS analysis_details jsonb;
ALTER TABLE email_ai_analyses ADD COLUMN IF NOT EXISTS analysis_details jsonb;
ALTER TABLE academy_personal_progress ADD COLUMN IF NOT EXISTS last_correct boolean;
ALTER TABLE academy_organization_progress ADD COLUMN IF NOT EXISTS last_correct boolean;
CREATE INDEX IF NOT EXISTS idx_verify_learning_subject ON verify_consultations(learning_subject_hash,created_at);
COMMENT ON COLUMN verify_consultations.analysis_details IS 'Versioned score, reasons and technical evidence. No raw message, full URLs, mailbox or attachment names.';
COMMENT ON COLUMN verify_consultations.learning_subject_hash IS 'HMAC of authenticated learner identity for private Academy recommendations; NULL for old/anonymous consultations. Never inferred from a shared subscription.';
COMMENT ON COLUMN academy_personal_progress.last_correct IS 'Latest submitted answer correctness; NULL means legacy history with unknown latest outcome. Existing completion is preserved.';
COMMENT ON COLUMN academy_organization_progress.last_correct IS 'Latest submitted answer correctness, kept with the existing last_attempt_at; completion history remains unchanged.';
COMMIT;
