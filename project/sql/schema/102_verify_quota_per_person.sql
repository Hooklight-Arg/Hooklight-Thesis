SELECT pg_advisory_xact_lock(681102);

UPDATE entitlement_plans
SET verify_limit = 30, verify_window_hours = 720, revision = revision + 1
WHERE code IN ('pro', 'clients')
  AND (verify_limit, verify_window_hours) IS DISTINCT FROM (30, 720);

CREATE INDEX verify_consultations_subscriber_person_created
ON verify_consultations (visitor_hash, learning_subject_hash, created_at DESC)
WHERE learning_subject_hash IS NOT NULL;
