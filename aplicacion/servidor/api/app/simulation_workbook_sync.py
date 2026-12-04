"""Keep the local simulation workbook's company-systems sheet in sync with intake."""
from .admin_audit import system_connect as audited_connect

import asyncio
import logging
import os
import shutil
import tempfile
import threading
import re
from io import BytesIO
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from copy import copy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from .runtime_config import is_local_environment

_ACTIVE_ORGANIZATION = """NOT EXISTS (
    SELECT 1 FROM organization_classifications lifecycle
    WHERE lifecycle.organization_id = {organization_id}
      AND (lifecycle.archived OR lifecycle.deleted_at IS NOT NULL OR lifecycle.purged_at IS NOT NULL)
)"""


logger = logging.getLogger(__name__)
_sync_lock = threading.Lock()
_headers = (
    "ID sistema", "Empresa", "ID empresa", "Sistema o marca", "ID marca",
    "Rubro", "Tipo", "Uso declarado", "Contexto local", "Contexto efectivo",
    "Estado de aprobación", "Aprobado por", "Fecha de aprobación",
)
_visibility = {
    "public": "Público",
    "commercial_internal_use": "Producto comercial de uso interno",
    "custom_internal": "Sistema interno propio",
}
_status = {
    "pending_research": "Pendiente de investigación",
    "pending_review": "Pendiente de revisión",
    "approved": "Aprobado",
    "correction_requested": "Corrección solicitada",
    "rejected": "Rechazado",
}


def workbook_path() -> Path | None:
    configured = os.getenv("HOOKLIGHT_SIMULATION_WORKBOOK_PATH", "").strip()
    return Path(configured) if configured and is_local_environment() else None


def _database_rows() -> list[dict]:
    import psycopg
    from psycopg.rows import dict_row

    with audited_connect(os.environ["HOOKLIGHT_DATABASE_URL"], row_factory=dict_row) as connection:
        return list(connection.execute(
            f"""
            SELECT system.id::text, organization.name AS company_name,
                   organization.id::text AS organization_id,
                   system.submitted_name, system.brand_id::text, system.sector,
                   system.system_visibility, system.declared_usage,
                   system.local_context, system.effective_context,
                   system.approval_status, system.approved_by, system.approved_at
            FROM company_systems system
            JOIN organizations organization ON organization.id = system.organization_id
            WHERE {_ACTIVE_ORGANIZATION.format(organization_id='system.organization_id')}
            ORDER BY organization.name, system.submitted_name, system.id
            """
        ).fetchall())


def _text(value):
    if value is None:
        return None
    value = str(value)
    # Intake text must remain text even when it begins with an Excel formula marker.
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def _row_values(row: dict) -> tuple:
    approved_at = row["approved_at"]
    if isinstance(approved_at, datetime) and approved_at.tzinfo is not None:
        approved_at = approved_at.astimezone(ZoneInfo("America/Argentina/Buenos_Aires")).replace(tzinfo=None)
    if isinstance(approved_at, datetime):
        approved_at = approved_at.replace(microsecond=0)
    return (
        row["id"], _text(row["company_name"]), row["organization_id"],
        _text(row["submitted_name"]), row["brand_id"], _text(row["sector"]),
        _visibility[row["system_visibility"]], _text(row["declared_usage"]),
        _text(row["local_context"]), _text(row["effective_context"]),
        _status[row["approval_status"]], _text(row["approved_by"]), approved_at,
    )


def _values(values):
    return [value.isoformat() if isinstance(value, datetime) else value for value in values]


def _preserved_package(path, workbook, target, *, sheet_name='Sistemas por empresa', table_name='CompanySystemsTable'):
    """Replace only the selected worksheet data and its table range."""
    rendered = BytesIO()
    workbook.save(rendered)
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    rid = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
    def parts(archive):
        sheets = ET.fromstring(archive.read('xl/workbook.xml'))
        sheet = next(s for s in sheets.find('m:sheets', ns) if s.attrib['name'] == sheet_name)
        rels = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
        ref = next(r.attrib['Target'] for r in rels if r.attrib['Id'] == sheet.attrib[rid])
        name = ref.lstrip('/') if ref.startswith('/') else 'xl/' + ref
        table = next(n for n in archive.namelist() if n.startswith('xl/tables/') and n.endswith('.xml') and ET.fromstring(archive.read(n)).attrib.get('displayName') == table_name)
        return name, table
    with ZipFile(path) as original, ZipFile(rendered) as edited, ZipFile(target, 'w') as output:
        original_parts, edited_parts = parts(original), parts(edited)
        replacements = {}
        sheet_source = original.read(original_parts[0])
        sheet_edited = edited.read(edited_parts[0])
        # Preserve validations, extensions, drawing relationships, columns and all
        # sheet-level features byte-for-byte. Only the actual row data changes.
        for element in (b'sheetData', b'dimension'):
            pattern = rb'<' + element + rb'\b[^>]*(?:/>|>.*?</' + element + rb'>)'
            replacement = re.search(pattern, sheet_edited, re.DOTALL)
            if replacement is None or re.search(pattern, sheet_source, re.DOTALL) is None:
                raise ValueError('La estructura de la hoja requiere revisión; no se sobrescribió.')
            sheet_source = re.sub(pattern, lambda _: replacement.group(0), sheet_source, count=1, flags=re.DOTALL)
        replacements[original_parts[0]] = sheet_source
        table_source = original.read(original_parts[1])
        old_ref = ET.fromstring(table_source).attrib['ref'].encode()
        new_ref = ET.fromstring(edited.read(edited_parts[1])).attrib['ref'].encode()
        replacements[original_parts[1]] = table_source.replace(b'ref="' + old_ref + b'"', b'ref="' + new_ref + b'"')
        for info in original.infolist():
            output.writestr(info, replacements.get(info.filename, original.read(info.filename)))


def export_brand_catalog_rows(source: Path, target: Path, rows: list[dict]) -> None:
    """Write catalog rows into a separate workbook while preserving the source package."""
    from openpyxl.utils.cell import get_column_letter, range_boundaries
    from .brand_matching import normalize_brand_name
    from .simulation_workbook import REQUIRED_HEADERS, parse_brand_catalog

    if source.resolve() == target.resolve():
        raise ValueError('La exportación requiere una copia de destino distinta del original.')
    sheet_name = 'Catálogo de marcas'
    table_name = 'BrandCatalogTable'
    with _sync_lock, tempfile.TemporaryDirectory(dir=target.parent) as directory:
        workbook = load_workbook(source)
        temporary = Path(directory) / target.name
        try:
            sheet = workbook[sheet_name]
            headers = {cell.value: cell.column for cell in sheet[1] if cell.value is not None}
            if not set(REQUIRED_HEADERS).issubset(headers):
                raise ValueError('Faltan columnas del catálogo de marcas.')
            name_column = headers['Organización / marca']
            existing = {
                normalize_brand_name(sheet.cell(row, name_column).value): row
                for row in range(2, sheet.max_row + 1) if sheet.cell(row, name_column).value
            }
            table = sheet.tables[table_name]
            first_column, first_row, last_column, last_row = range_boundaries(table.ref)
            for values in rows:
                key = normalize_brand_name(values['Organización / marca'])
                row = existing.get(key)
                if row is None:
                    row = max(sheet.max_row, last_row) + 1
                    last_row = row
                    existing[key] = row
                    for column in range(first_column, last_column + 1):
                        sheet.cell(row, column)._style = copy(sheet.cell(row - 1, column)._style)
                for header, value in values.items():
                    cell = sheet.cell(row, headers[header])
                    cell.value = value
                    if isinstance(value, str):
                        cell.data_type = 's'
            table.ref = f'{get_column_letter(first_column)}{first_row}:{get_column_letter(last_column)}{last_row}'
            _preserved_package(source, workbook, temporary, sheet_name=sheet_name, table_name=table_name)
            parse_brand_catalog(temporary.read_bytes())
            os.replace(temporary, target)
        finally:
            workbook.close()


def merge_company_system_rows(path: Path, rows: list[dict], checkpoints=None) -> bool:
    """Merge by stable system ID, retaining unrelated sheets and manual rows."""
    with _sync_lock:
        before = path.stat()
        workbook = load_workbook(path)
        workbook.iso_dates = True
        try:
            sheet = workbook["Sistemas por empresa"]
            headers = tuple(sheet.cell(1, column).value for column in range(1, 14))
            if headers != _headers or "CompanySystemsTable" not in sheet.tables:
                raise ValueError("La hoja Sistemas por empresa cambió; no se sobrescribió la planilla.")

            by_id = {}
            placeholder = None
            for index in range(2, sheet.max_row + 1):
                system_id = sheet.cell(index, 1).value
                company = sheet.cell(index, 2).value
                name = sheet.cell(index, 4).value
                if not company and not name and placeholder is None:
                    placeholder = index
                if system_id:
                    if system_id in by_id:
                        raise ValueError("Hay ID de sistema duplicados en la planilla.")
                    by_id[str(system_id)] = index

            checkpoints = checkpoints if checkpoints is not None else {}
            changed = False
            for row in rows:
                index = by_id.get(row["id"])
                # Never adopt a row using a company name: different organizations may share it.
                desired = _values(_row_values(row))
                checkpoint = checkpoints.setdefault(row['id'], {})
                current = _values([sheet.cell(index, col).value for col in range(1, 14)]) if index else None
                baseline = checkpoint.get('excel_values')
                previous_db = checkpoint.get('database_values')
                resolution = checkpoint.get('resolution')
                conflict = checkpoint.get('conflict')
                valid_decision = conflict and conflict.get('excel') == current and conflict.get('database') == desired
                if resolution and valid_decision:
                    checkpoint.setdefault('history', []).append({**conflict, 'decision': resolution, 'at': datetime.now().isoformat()})
                    if resolution == 'excel':
                        checkpoint.update(database_values=desired, excel_values=current, conflict=None, resolution=None, status='updated', message='Edición de Excel conservada; PostgreSQL conserva su versión.')
                        continue
                elif (baseline is not None and current != baseline) or (baseline is None and current is not None and current != desired) or (previous_db is not None and index is None) or (previous_db is not None and baseline != previous_db and desired != previous_db):
                    checkpoint.update(conflict={'excel': current, 'database': desired}, resolution=None, status='conflict', message='Hay cambios manuales. Revisá ambas versiones antes de publicar.')
                    continue
                elif previous_db == desired and baseline == current and not conflict:
                    checkpoint.update(status='updated', message='Planilla actualizada.' if baseline == desired else 'Edición de Excel conservada; PostgreSQL conserva su versión.')
                    continue
                checkpoint.update(database_values=desired, excel_values=desired, conflict=None, resolution=None, status='updated', message='Planilla actualizada.')
                if index is None:
                    index = placeholder or sheet.max_row + 1
                    placeholder = None
                    for column in range(1, 14):
                        source = sheet.cell(2, column)
                        target = sheet.cell(index, column)
                        target._style = copy(source._style)
                        target.alignment = copy(source.alignment)
                        target.protection = copy(source.protection)
                    sheet.row_dimensions[index].height = sheet.row_dimensions[2].height
                    changed = True
                by_id[row["id"]] = index
                for column, value in enumerate(_row_values(row), start=1):
                    cell = sheet.cell(index, column)
                    if cell.value != value:
                        original_style = copy(cell._style)
                        cell.value = value
                        cell._style = original_style
                        changed = True
                # Retain existing styles and formats; no new shared style IDs.

            final_row = max(2, sheet.max_row)
            if final_row > 1001:
                raise ValueError("La hoja Sistemas por empresa supera las 1000 filas permitidas.")
            table = sheet.tables["CompanySystemsTable"]
            table_ref = f"A1:M{final_row}"
            if table.ref != table_ref:
                table.ref = table_ref
                changed = True
            if not changed:
                return False

            descriptor, temporary_name = tempfile.mkstemp(prefix=".hooklight-sync-", suffix=".xlsx", dir=path.parent)
            os.close(descriptor)
            temporary = Path(temporary_name)
            try:
                _preserved_package(path, workbook, temporary)
                current = path.stat()
                if (current.st_mtime_ns, current.st_size) != (before.st_mtime_ns, before.st_size):
                    raise OSError("La planilla cambió durante la sincronización; se reintentará.")
                backup = path.with_name(path.stem + ".hooklight-backup" + path.suffix)
                if not backup.exists():
                    shutil.copy2(path, backup)
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            return True
        finally:
            workbook.close()


def sync_simulation_workbook() -> bool:
    path = workbook_path()
    if path is None:
        return False
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
    with audited_connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as connection:
        # Serialize worker, intake and UI decisions across processes.
        connection.execute('SELECT pg_advisory_xact_lock(742392)')
        rows = _database_rows()
        for row in rows:
            connection.execute(f'INSERT INTO simulation_workbook_sync(system_id, organization_id) SELECT %s,%s WHERE {_ACTIVE_ORGANIZATION.format(organization_id='%s::uuid')} ON CONFLICT DO NOTHING', (row['id'], row['organization_id'], row['organization_id']))
        checkpoints = {str(item['system_id']): item for item in connection.execute(f'SELECT * FROM simulation_workbook_sync WHERE {_ACTIVE_ORGANIZATION.format(organization_id='simulation_workbook_sync.organization_id')}').fetchall()}
        try:
            changed = merge_company_system_rows(path, rows, checkpoints)
        except Exception as exc:
            message = ('Cerrá Excel y esperá el reintento automático (30 segundos).' if isinstance(exc, PermissionError) else
                       'No se encuentra la planilla. Restaurá el archivo en su ubicación original o pedí al administrador LOCAL que revise la configuración.' if isinstance(exc, FileNotFoundError) else
                       'No se pudo actualizar la planilla. Revisá sus columnas y permisos con el administrador LOCAL; se reintentará en 30 segundos.')
            connection.execute(f"UPDATE simulation_workbook_sync SET status=%s, message=%s, checked_at=NOW() WHERE {_ACTIVE_ORGANIZATION.format(organization_id='simulation_workbook_sync.organization_id')}", ('pending' if isinstance(exc, PermissionError) else 'error', message))
            logger.warning('Sincronización LOCAL pendiente: %s', type(exc).__name__)
            return False
        for row in rows:
            state = checkpoints[row['id']]
            connection.execute(f'''UPDATE simulation_workbook_sync SET database_values=%s, excel_values=%s, conflict=%s,
                resolution=%s, history=%s, status=%s, message=%s, checked_at=NOW(),
                synced_at=CASE WHEN %s='updated' THEN NOW() ELSE synced_at END WHERE system_id=%s AND {_ACTIVE_ORGANIZATION.format(organization_id='simulation_workbook_sync.organization_id')}''',
                (Jsonb(state.get('database_values')), Jsonb(state.get('excel_values')), Jsonb(state.get('conflict')),
                 state.get('resolution'), Jsonb(state.get('history') or []), state['status'], state.get('message'), state['status'], row['id']))
        return changed


def try_sync_simulation_workbook() -> None:
    if workbook_path() is None:
        return
    try:
        sync_simulation_workbook()
    except Exception:
        logger.exception("No se pudo sincronizar la planilla LOCAL; se reintentará.")


async def run_simulation_workbook_sync(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        await asyncio.to_thread(try_sync_simulation_workbook)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=30)
        except TimeoutError:
            continue
