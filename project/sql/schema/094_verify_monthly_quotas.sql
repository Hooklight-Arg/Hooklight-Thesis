-- Rolling 30-day commercial quota per subscriber. Companies share one subject.
-- A partner's client companies keep their own Pro subscriber (no pooled quota).
ALTER TABLE entitlement_plans ADD COLUMN verify_daily_limit integer NOT NULL DEFAULT 120
 CHECK (verify_daily_limit BETWEEN 1 AND 10000);
UPDATE entitlement_plans SET verify_limit=CASE code
 WHEN 'free' THEN 4 WHEN 'plus' THEN 150 WHEN 'pro' THEN 1000 WHEN 'clients' THEN 1000 END,
 verify_window_hours=720, revision=revision+1
 WHERE code IN ('free','plus','pro','clients');
