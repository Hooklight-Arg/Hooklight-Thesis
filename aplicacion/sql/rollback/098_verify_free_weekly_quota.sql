-- Restore the previous Free commercial quota; safety limits remain untouched.
UPDATE entitlement_plans SET verify_limit=4,verify_window_hours=720,revision=revision+1
 WHERE code='free';
