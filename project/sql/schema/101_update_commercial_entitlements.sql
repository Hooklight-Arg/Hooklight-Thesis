-- Serialize with plan edits and Verify consultations in the migration transaction.
SELECT pg_advisory_xact_lock(681102);

-- Verify windows roll by subscriber: one personal account or one organization.
-- Client companies use Pro. Clients also grants access to the Partner panel.
WITH model(code, verify_limit, verify_window_hours, products) AS (
    VALUES
        ('free', 3, 168, ARRAY['verify', 'guard']),
        ('plus', 30, 720, ARRAY['verify', 'guard']),
        ('pro', 300, 720, ARRAY['verify', 'guard', 'simulation', 'academy', 'metrics']),
        ('clients', 300, 720, ARRAY['verify', 'guard', 'simulation', 'academy', 'metrics', 'partners'])
), added AS (
    INSERT INTO entitlement_plan_products (plan_code, product_code)
    SELECT model.code, product.code
    FROM model CROSS JOIN LATERAL unnest(model.products) AS product(code)
    ON CONFLICT (plan_code, product_code) DO NOTHING
    RETURNING plan_code
), removed AS (
    DELETE FROM entitlement_plan_products AS pp USING model
    WHERE pp.plan_code = model.code AND NOT (pp.product_code = ANY(model.products))
    RETURNING pp.plan_code
)
UPDATE entitlement_plans AS plan
SET verify_limit = model.verify_limit,
    verify_window_hours = model.verify_window_hours,
    revision = plan.revision + 1
FROM model
WHERE plan.code = model.code
  AND ((plan.verify_limit, plan.verify_window_hours)
       IS DISTINCT FROM (model.verify_limit, model.verify_window_hours)
       OR plan.code IN (SELECT plan_code FROM added UNION ALL SELECT plan_code FROM removed));

-- Keep the legacy Guard projection in sync for active and inactive subscribers.
INSERT INTO organization_entitlements (organization_id, subscription_id, email_analysis_enabled)
SELECT organization_id, id, hooklight_subscription_guard(id)
FROM entitlement_subscribers
WHERE plan_code IN ('pro', 'clients') AND organization_id IS NOT NULL
  AND hooklight_client_visible(organization_id)
ON CONFLICT (organization_id) DO UPDATE
SET subscription_id = EXCLUDED.subscription_id,
    email_analysis_enabled = EXCLUDED.email_analysis_enabled,
    updated_at = now()
WHERE (organization_entitlements.subscription_id, organization_entitlements.email_analysis_enabled)
      IS DISTINCT FROM (EXCLUDED.subscription_id, EXCLUDED.email_analysis_enabled);
