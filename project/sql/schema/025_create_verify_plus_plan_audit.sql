-- Hooklight Plus - activacion mensual y trazabilidad sin guardar el identificador publico.

CREATE TABLE IF NOT EXISTS verify_plan_changes (
  id UUID PRIMARY KEY,
  visitor_hash TEXT NOT NULL REFERENCES verify_accounts(visitor_hash) ON DELETE CASCADE,
  actor_user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
  actor_email TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('activate_plus', 'revoke_plus')),
  previous_plan TEXT NOT NULL CHECK (previous_plan IN ('free', 'plus')),
  new_plan TEXT NOT NULL CHECK (new_plan IN ('free', 'plus')),
  plus_expires_at TIMESTAMPTZ,
  commercial_reference TEXT NOT NULL,
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK ((new_plan = 'plus' AND plus_expires_at IS NOT NULL) OR new_plan = 'free')
);

CREATE INDEX IF NOT EXISTS idx_verify_plan_changes_visitor_time
ON verify_plan_changes (visitor_hash, occurred_at DESC);

REVOKE ALL ON verify_plan_changes FROM PUBLIC;
