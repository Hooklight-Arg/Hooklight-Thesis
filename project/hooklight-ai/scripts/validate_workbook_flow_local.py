"""Bounded QA for the disposable organization created through the LOCAL form.

Run inside the LOCAL API container. No email/provider calls. Cleanup is explicit.
"""
import os
import sys
import json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch

sys.path.insert(0, '/app')
sys.path.insert(0, '/app/scripts')
import psycopg
from psycopg.rows import dict_row
from app.auth import AuthPrincipal
from app.workbook_sync_repository import sync_status, resolve_conflict
from app.simulation_workbook_sync import sync_simulation_workbook, workbook_path, _preserved_package
from openpyxl import load_workbook

NAME = 'QA Flujo Planilla 20260930'


def main(action):
    assert os.environ['HOOKLIGHT_ENVIRONMENT'] == 'local'
    assert os.environ['HOOKLIGHT_MODE'] == 'local_safe'
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as connection:
        if action == 'audit':
            import hashlib
            counts = connection.execute('''SELECT (SELECT count(*) FROM brand_catalog) AS brands,
                (SELECT count(*) FROM company_systems) AS systems,
                (SELECT count(*) FROM simulation_workbook_sync) AS checkpoints,
                (SELECT count(*) FROM organizations WHERE name=%s) AS qa_organizations,
                (SELECT count(*) FROM campaigns WHERE id=%s) AS qa_campaigns''', (NAME, 'intake-b3a0cb6b-c9b1-4830-9751-fd88756dd1f7')).fetchone()
            assert counts == {'brands':114, 'systems':3, 'checkpoints':3, 'qa_organizations':0, 'qa_campaigns':0}, counts
            assert hashlib.sha256(workbook_path().read_bytes()).hexdigest() == '04b8de213f489d70cc6d6e5293371ab813a30046fe5f90ee2a101cf9bee95e45'
            print(json.dumps(counts), 'original_workbook_hash=ok')
            return
        org = connection.execute('SELECT id::text, name FROM organizations WHERE name=%s', (NAME,)).fetchone()
        assert org, 'Submit the isolated QA form first'
        user = connection.execute("SELECT id::text,email FROM app_users WHERE is_active=TRUE ORDER BY created_at LIMIT 1").fetchone()
        principal = AuthPrincipal(user_id=user['id'], email=user['email'], organization_id=org['id'], organization_name=NAME, role='platform_admin', analysis_enabled=False)
        if action == 'status':
            result = sync_status(principal)
            print(json.dumps(result, default=str, ensure_ascii=False))
        elif action == 'missing':
            with patch.dict(os.environ, {'HOOKLIGHT_SIMULATION_WORKBOOK_PATH':'/tmp/qa-file-not-present.xlsx'}):
                sync_simulation_workbook()
            assert all(item['status']=='error' for item in sync_status(principal)['items'])
            assert all('/tmp/' not in item['message'] for item in sync_status(principal)['items'])
            print('missing_file=error_no_path_leak')
        elif action == 'matching':
            from app.local_intake_repository import match_catalog_id
            from app.brand_matching import normalize_brand_name
            from psycopg.rows import tuple_row
            with connection.cursor(row_factory=tuple_row) as cursor:
                cursor.execute("SELECT id FROM brand_catalog WHERE canonical_name='Banco Nación'")
                brand = cursor.fetchone()[0]
                assert match_catalog_id(cursor, normalize_brand_name('Banco Nación')) == brand
                cursor.execute('INSERT INTO brand_aliases(id,brand_id,alias,normalized_alias) VALUES (%s,%s,%s,%s)', (uuid4(),brand,'Alias QA planilla','alias qa planilla'))
                assert match_catalog_id(cursor, 'alias qa planilla') == brand
                assert match_catalog_id(cursor, 'banco nacione') is None
                assert match_catalog_id(cursor, 'sistema inexistente qa') is None
                cursor.execute("SELECT id FROM brand_catalog WHERE canonical_name='ARCA'")
                other = cursor.fetchone()[0]
                cursor.execute('INSERT INTO brand_aliases(id,brand_id,alias,normalized_alias) VALUES (%s,%s,%s,%s)', (uuid4(),other,'Banco Nación','banco nacion'))
                assert match_catalog_id(cursor, 'banco nacion') is None
            connection.rollback()
            print('exact_alias=ok fuzzy_new_ambiguous_unlinked=ok alias_rollback=ok')
        elif action == 'conflict':
            path = workbook_path()
            book = load_workbook(path)
            sheet = book['Sistemas por empresa']
            index = next(i for i in range(2, sheet.max_row+1) if sheet.cell(i,3).value == org['id'] and sheet.cell(i,4).value == 'Banco Nación')
            sheet.cell(index,8).value = 'Edición manual QA para conservar'
            temporary = Path('/tmp/qa-edited.xlsx')
            _preserved_package(path, book, temporary)
            path.write_bytes(temporary.read_bytes())
            temporary.unlink()
            book.close()
            sync_simulation_workbook()
            assert any(item['status']=='conflict' for item in sync_status(principal)['items'])
            print('manual_conflict=detected')
        elif action == 'verify':
            from app.brand_catalog_repository import load_brand_context
            result = sync_status(principal)
            assert len(result['items']) == 2
            linked = next(i for i in result['items'] if i['submitted_name']=='Banco Nación')
            new = next(i for i in result['items'] if i['submitted_name']!='Banco Nación')
            assert linked['brand_id'] and not new['brand_id']
            assert all(i['status']=='updated' for i in result['items']), result
            with connection.transaction():
                connection.execute('SET LOCAL ROLE hooklight_rls_runtime')
                connection.execute("SELECT set_config('hooklight.organization_id', %s, TRUE)", (str(uuid4()),))
                assert connection.execute('SELECT COUNT(*) AS n FROM simulation_workbook_sync').fetchone()['n']==0
                assert connection.execute('UPDATE simulation_workbook_sync SET resolution=%s WHERE system_id=%s', ('database',linked['id'])).rowcount==0
            connection.rollback()
            from app.operator_repository import review_intake, review_company_system
            from app.models import OperatorIntakeReviewRequest, OperatorSystemReviewRequest
            submission = connection.execute('SELECT id::text FROM intake_submissions WHERE organization_id=%s', (org['id'],)).fetchone()['id']
            review_intake(principal, submission, OperatorIntakeReviewRequest(action='approved', notes='QA sin envío'))
            review_company_system(principal, linked['id'], OperatorSystemReviewRequest(action='approved', effective_context='Portal QA aprobado', notes='QA sin envío'))
            brands, approved = load_brand_context(principal)
            assert 'Banco Nación' in approved and new['submitted_name'] not in approved
            review_company_system(principal, new['id'], OperatorSystemReviewRequest(action='approved', effective_context='Sistema propio QA sin marca vinculada', notes='Revisión humana QA sin inventar una marca'))
            from app.operator_service import generate_operator_campaign_drafts
            with patch.dict(os.environ, {'HOOKLIGHT_AI_PROVIDER':'none'}):
                generated = generate_operator_campaign_drafts(principal, 'intake-'+submission)
            assert generated['fallback_used'] and generated['persisted'] > 0
            print('exact_match=ok unmatched_pending=ok cross_org_read_update_denied=ok generation_offline=ok')
        elif action == 'cleanup':
            from validate_local_demo_circuit import _cleanup_qa_organization
            from zipfile import ZipFile
            # Hold the worker lock while removing only QA records and restoring original bytes.
            connection.execute('SELECT pg_advisory_xact_lock(742392)')
            original = Path('/tmp/workbook-before-qa.xlsx')
            assert original.exists()
            with ZipFile(original) as before, ZipFile(workbook_path()) as after:
                assert before.namelist() == after.namelist()
                for name in before.namelist():
                    if name != 'xl/worksheets/sheet5.xml':
                        # Table numbering is discovered below; compare all other parts.
                        if name.startswith('xl/tables/'):
                            from xml.etree import ElementTree as ET
                            if ET.fromstring(before.read(name)).attrib.get('displayName') == 'CompanySystemsTable':
                                continue
                        assert before.read(name) == after.read(name), f'Non-QA part changed: {name}'
            baseline = load_workbook(original)
            current = load_workbook(workbook_path())
            before_rows = list(baseline['Sistemas por empresa'].values)
            after_rows = [r for r in current['Sistemas por empresa'].values if r[2] != org['id']]
            assert before_rows == after_rows, 'Non-QA rows changed; refuse full restoration'
            baseline.close()
            current.close()
            _cleanup_qa_organization(org['id'], [])
            workbook_path().write_bytes(original.read_bytes())
            assert workbook_path().read_bytes() == original.read_bytes()
            original.unlink()
            assert connection.execute('SELECT COUNT(*) AS n FROM company_systems').fetchone()['n'] == 3
            assert connection.execute('SELECT COUNT(*) AS n FROM brand_catalog').fetchone()['n'] == 114
            print('qa_cleanup=ok workbook_bytes_restored=ok')


if __name__ == '__main__':
    main(sys.argv[1])
