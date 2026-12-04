-- Rolling seven-day quota, shared by anonymous and authenticated Free users.
UPDATE entitlement_plans SET verify_limit=3,verify_window_hours=168,revision=revision+1
 WHERE code='free';
