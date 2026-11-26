SELECT pg_advisory_xact_lock(681102);

ALTER TABLE entitlement_plans
    ADD COLUMN guard_limit integer,
    ADD COLUMN guard_window_hours integer,
    ADD CONSTRAINT entitlement_guard_quota CHECK (
        (guard_limit IS NULL AND guard_window_hours IS NULL)
        OR (guard_limit IS NOT NULL AND guard_window_hours IS NOT NULL
            AND guard_limit BETWEEN 1 AND 10000 AND guard_window_hours BETWEEN 1 AND 8760)
    );

UPDATE entitlement_plans
SET guard_limit = 3, guard_window_hours = 168, revision = revision + 1
WHERE code = 'free';

CREATE INDEX personal_guard_analyses_subscriber_created
ON personal_guard_analyses (subscriber_id, created_at DESC);
