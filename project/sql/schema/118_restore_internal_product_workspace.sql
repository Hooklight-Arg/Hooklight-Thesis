BEGIN;

-- Repair deployments that restored application data without the platform
-- organization created by migration 082. Existing role checks remain in force.
INSERT INTO organizations(id, name, industry, country)
VALUES ('5241b34f-8cf7-5b66-8066-86ea741e0280', 'Hooklight', 'Ciberseguridad', 'Argentina')
ON CONFLICT (id) DO NOTHING;

COMMIT;
