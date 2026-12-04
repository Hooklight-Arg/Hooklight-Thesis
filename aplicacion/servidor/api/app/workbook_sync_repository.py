"""Organization-scoped status and explicit LOCAL conflict decisions."""
from .admin_audit import system_connect as audited_connect
from .operator_repository import _organization_cursor, _audit, OperatorRepositoryError
from .runtime_config import is_local_environment


def require_local():
    if not is_local_environment():
        raise OperatorRepositoryError('Disponible únicamente en LOCAL.', status_code=403)


def sync_status(principal):
    require_local()
    from .simulation_workbook_sync import workbook_path, _headers
    with _organization_cursor(principal) as cursor:
        cursor.execute('''SELECT s.id::text, s.submitted_name, s.brand_id::text,
            CASE WHEN s.updated_at > w.checked_at THEN 'pending' ELSE COALESCE(w.status, 'pending') END AS status,
            CASE WHEN s.updated_at > w.checked_at THEN 'Cambios guardados en PostgreSQL; pendientes de sincronizar.' ELSE w.message END AS message,
            w.checked_at, w.synced_at,
            w.conflict, w.resolution, w.history
            FROM company_systems s LEFT JOIN simulation_workbook_sync w ON w.system_id=s.id
            ORDER BY s.submitted_name, s.id''')
        items = list(cursor.fetchall())
    return {'configured': workbook_path() is not None, 'items': items, 'columns': _headers,
            'retry_seconds': 30}


def resolve_conflict(principal, system_id, payload):
    require_local()
    choice = payload.get('choice')
    expected = payload.get('conflict')
    if choice not in ('database', 'excel') or not isinstance(expected, dict):
        raise OperatorRepositoryError('Elegí una versión del conflicto visible.', status_code=400)
    with _organization_cursor(principal) as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(742392)')
        cursor.execute('SELECT conflict FROM simulation_workbook_sync WHERE system_id=%s::uuid FOR UPDATE', (system_id,))
        row = cursor.fetchone()
        if not row:
            raise OperatorRepositoryError('Sistema no disponible en esta organización.', status_code=404)
        if row['conflict'] != expected:
            raise OperatorRepositoryError('El conflicto cambió. Actualizá el panel y revisalo de nuevo.')
        if choice == 'excel' and expected.get('excel') is None:
            raise OperatorRepositoryError('Restaurá la fila eliminada o publicá PostgreSQL.')
        cursor.execute("UPDATE simulation_workbook_sync SET resolution=%s, status='pending', message='Resolución registrada; pendiente de sincronización.' WHERE system_id=%s::uuid", (choice, system_id))
        _audit(cursor, principal, 'workbook_conflict_resolved', 'company_system', system_id, {'choice': choice})
    from .simulation_workbook_sync import try_sync_simulation_workbook
    try_sync_simulation_workbook()
    return sync_status(principal)


def public_catalog():
    """Only public catalog labels; no organization or local filesystem data."""
    import os
    import psycopg
    from psycopg.rows import dict_row
    from .brand_catalog_sectors import catalog_group
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as connection:
        rows = connection.execute('''SELECT b.id, b.canonical_name AS name, COALESCE(b.sector, 'Otros') AS category,
            COALESCE(array_agg(a.alias ORDER BY a.alias) FILTER (WHERE a.alias IS NOT NULL), ARRAY[]::text[]) AS aliases
            FROM brand_catalog b LEFT JOIN brand_aliases a ON a.brand_id=b.id
            GROUP BY b.id ORDER BY b.canonical_name''').fetchall()
    return {'items': [
        {'name': row['name'], 'category': row['category'], 'aliases': row['aliases'],
         'group': catalog_group(row['category'], row['id'])}
        for row in rows
    ]}
