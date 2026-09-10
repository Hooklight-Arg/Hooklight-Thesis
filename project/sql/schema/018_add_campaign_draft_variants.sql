-- Hooklight - cuatro variantes idempotentes por participante.
-- No activa workflows ni envia correos.

ALTER TABLE ai_campaign_drafts
  ADD COLUMN IF NOT EXISTS variant_number SMALLINT;

WITH ranked AS (
  SELECT
    id,
    ROW_NUMBER() OVER (
      PARTITION BY campaign_id, participant_id
      ORDER BY created_at, id
    )::smallint AS assigned_variant
  FROM ai_campaign_drafts
  WHERE variant_number IS NULL
)
UPDATE ai_campaign_drafts draft
SET variant_number = ranked.assigned_variant
FROM ranked
WHERE draft.id = ranked.id;

ALTER TABLE ai_campaign_drafts
  ALTER COLUMN variant_number SET DEFAULT 1,
  ALTER COLUMN variant_number SET NOT NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conname = 'ai_campaign_drafts_variant_number_valid'
      AND conrelid = 'ai_campaign_drafts'::regclass
  ) THEN
    ALTER TABLE ai_campaign_drafts
      ADD CONSTRAINT ai_campaign_drafts_variant_number_valid
      CHECK (variant_number BETWEEN 1 AND 32);
  END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_campaign_drafts_unique_variant
ON ai_campaign_drafts (campaign_id, participant_id, variant_number)
WHERE campaign_id IS NOT NULL AND participant_id IS NOT NULL;
