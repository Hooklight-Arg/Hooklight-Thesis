from datetime import datetime, timezone
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.simulation_workbook_sync import merge_company_system_rows


HEADERS = (
    "ID sistema", "Empresa", "ID empresa", "Sistema o marca", "ID marca",
    "Rubro", "Tipo", "Uso declarado", "Contexto local", "Contexto efectivo",
    "Estado de aprobación", "Aprobado por", "Fecha de aprobación",
)


def sample_book(path: Path):
    workbook = Workbook()
    unrelated = workbook.active
    unrelated.title = "Panel"
    unrelated["A1"] = "=1+2"
    sheet = workbook.create_sheet("Sistemas por empresa")
    sheet.append(HEADERS)
    sheet.append([None] * 13)
    sheet["G2"] = "Producto comercial de uso interno"
    sheet["K2"] = "Pendiente de investigación"
    table = Table(displayName="CompanySystemsTable", ref="A1:M2")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    sheet.add_table(table)
    workbook.save(path)


def system(name="Banco Nación", system_id="system-1"):
    return {
        "id": system_id, "company_name": "Empresa de Prueba", "organization_id": "org-1",
        "submitted_name": name, "brand_id": "brand-1", "sector": "Bancario",
        "system_visibility": "commercial_internal_use", "declared_usage": "Portal de cobros",
        "local_context": "Portal", "effective_context": "Portal",
        "approval_status": "pending_review", "approved_by": None, "approved_at": None,
    }


def test_sync_preserves_other_sheets_and_is_idempotent(tmp_path):
    path = tmp_path / "Información de simulación.xlsx"
    sample_book(path)
    checkpoints = {}
    assert merge_company_system_rows(path, [system()], checkpoints)
    assert not merge_company_system_rows(path, [system()], checkpoints)
    checkpoints['system-1'].update(status='pending', message='Excel abierto')
    assert not merge_company_system_rows(path, [system()], checkpoints)
    assert checkpoints['system-1']['message'] == 'Planilla actualizada.'
    workbook = load_workbook(path)
    try:
        assert workbook["Panel"]["A1"].value == "=1+2"
        sheet = workbook["Sistemas por empresa"]
        assert sheet["D2"].value == "Banco Nación"
        assert sheet["E2"].value == "brand-1"
        assert sheet["K2"].value == "Pendiente de revisión"
        assert sheet.tables["CompanySystemsTable"].ref == "A1:M2"
    finally:
        workbook.close()
    assert path.with_name(path.stem + ".hooklight-backup" + path.suffix).exists()

    approved = system()
    approved.update(approval_status="approved", approved_by="reviewer", approved_at=datetime(2026, 9, 30, 0, 0, 0, 123456, tzinfo=timezone.utc))
    updated_rows = [approved, system("=HYPERLINK(1)", "system-2")]
    assert merge_company_system_rows(path, updated_rows, checkpoints)
    assert not merge_company_system_rows(path, updated_rows, checkpoints)
    workbook = load_workbook(path)
    try:
        sheet = workbook["Sistemas por empresa"]
        assert sheet.max_row == 3
        assert sheet["K2"].value == "Aprobado"
        assert sheet["M2"].value == datetime(2026, 9, 29, 21)
        assert sheet["D3"].data_type != "f"
        assert sheet.tables["CompanySystemsTable"].ref == "A1:M3"
    finally:
        workbook.close()


def test_locked_workbook_keeps_original_and_can_retry(tmp_path, monkeypatch):
    path = tmp_path / "Información de simulación.xlsx"
    sample_book(path)
    original = path.read_bytes()
    monkeypatch.setattr("app.simulation_workbook_sync.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("Excel abierto")))
    with pytest.raises(PermissionError, match="Excel abierto"):
        merge_company_system_rows(path, [system()])
    assert path.read_bytes() == original
    assert list(tmp_path.glob(".hooklight-sync-*.xlsx")) == []


def test_manual_edit_requires_current_decision_and_keeps_both_versions(tmp_path):
    path = tmp_path / 'book.xlsx'
    sample_book(path)
    checkpoints = {}
    merge_company_system_rows(path, [system()], checkpoints)
    book = load_workbook(path)
    book['Sistemas por empresa']['H2'] = 'Edición manual'
    book.save(path)
    book.close()
    merge_company_system_rows(path, [system()], checkpoints)
    state = checkpoints['system-1']
    assert state['status'] == 'conflict'
    assert state['conflict']['excel'][7] == 'Edición manual'
    assert state['conflict']['database'][7] == 'Portal de cobros'
    state['resolution'] = 'excel'
    merge_company_system_rows(path, [system()], checkpoints)
    assert state['status'] == 'updated'
    assert state['history'][0]['excel'][7] == 'Edición manual'
    assert not merge_company_system_rows(path, [system()], checkpoints)
    assert load_workbook(path)['Sistemas por empresa']['H2'].value == 'Edición manual'
    changed = system()
    changed['declared_usage'] = 'Nuevo dato PostgreSQL'
    merge_company_system_rows(path, [changed], checkpoints)
    assert state['status'] == 'conflict'
    assert load_workbook(path)['Sistemas por empresa']['H2'].value == 'Edición manual'


def test_database_resolution_and_stale_decision(tmp_path):
    path = tmp_path / 'book.xlsx'
    sample_book(path)
    checkpoints = {}
    merge_company_system_rows(path, [system()], checkpoints)
    for value in ['Manual 1', 'Manual 2']:
        book = load_workbook(path)
        book['Sistemas por empresa']['H2'] = value
        book.save(path)
        book.close()
        merge_company_system_rows(path, [system()], checkpoints)
        assert checkpoints['system-1']['status'] == 'conflict'
        checkpoints['system-1']['resolution'] = 'database'
    assert merge_company_system_rows(path, [system()], checkpoints)
    assert load_workbook(path)['Sistemas por empresa']['H2'].value == 'Portal de cobros'
    assert checkpoints['system-1']['history'][0]['excel'][7] == 'Manual 2'


def test_all_unrelated_zip_parts_preserved(tmp_path):
    from zipfile import ZipFile
    path = tmp_path / 'book.xlsx'
    sample_book(path)
    with ZipFile(path) as archive:
        before = {name: archive.read(name) for name in archive.namelist()}
    merge_company_system_rows(path, [system()])
    with ZipFile(path) as archive:
        changed = {name for name in before if before[name] != archive.read(name)}
    assert changed <= {'xl/worksheets/sheet2.xml', 'xl/tables/table1.xml'}


def test_existing_divergent_row_without_baseline_is_conflict(tmp_path):
    path = tmp_path / 'book.xlsx'
    sample_book(path)
    merge_company_system_rows(path, [system()])
    changed = system()
    changed['declared_usage'] = 'Otro'
    checkpoints = {}
    merge_company_system_rows(path, [changed], checkpoints)
    assert checkpoints['system-1']['status'] == 'conflict'
