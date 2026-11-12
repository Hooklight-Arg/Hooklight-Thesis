-- Durable LOCAL workbook checkpoints and conflict decisions, isolated by organization.
CREATE TABLE simulation_workbook_sync (
  system_id UUID PRIMARY KEY REFERENCES company_systems(id) ON DELETE CASCADE,
  organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  database_values JSONB,
  excel_values JSONB,
  conflict JSONB,
  resolution TEXT CHECK (resolution IN ('database', 'excel')),
  history JSONB NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('updated', 'pending', 'error', 'conflict')),
  message TEXT,
  checked_at TIMESTAMPTZ,
  synced_at TIMESTAMPTZ
);
ALTER TABLE simulation_workbook_sync ENABLE ROW LEVEL SECURITY;
ALTER TABLE simulation_workbook_sync FORCE ROW LEVEL SECURITY;
CREATE POLICY simulation_workbook_sync_isolation ON simulation_workbook_sync
USING (organization_id = hooklight_current_organization_id())
WITH CHECK (organization_id = hooklight_current_organization_id());
GRANT SELECT, UPDATE ON simulation_workbook_sync TO hooklight_rls_runtime;
