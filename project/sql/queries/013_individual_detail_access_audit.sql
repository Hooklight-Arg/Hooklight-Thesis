-- Auditoria de accesos al detalle individual.
-- Usar para demostrar quien solicito ver nombres, cuando y con que motivo.

SELECT
  l.accessed_at,
  o.name AS organization_name,
  l.requested_by,
  l.requester_role,
  l.access_reason,
  l.accessed_scope,
  l.approved_by,
  l.notes
FROM individual_detail_access_logs l
LEFT JOIN organizations o ON o.id = l.organization_id
ORDER BY l.accessed_at DESC;
