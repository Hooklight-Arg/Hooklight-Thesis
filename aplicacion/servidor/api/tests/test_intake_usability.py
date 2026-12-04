from copy import deepcopy
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from openpyxl import load_workbook
from pydantic import ValidationError
import pytest

from app.demographics import AGE_BANDS, historical_age_band
from app.models import IntakeSubmissionRequest
from app.participant_import import parse_participants_workbook
from test_api import intake_request

TEMPLATE = Path(__file__).resolve().parents[1] / 'app/static/plantilla_participantes_hooklight.xlsx'


def workbook_content(age, duplicate=False):
    workbook = load_workbook(TEMPLATE)
    sheet = workbook['Participantes']
    for col, value in enumerate(['Ana', 'Prueba', 'Ana@example.org', 'Soporte', 'Analista', age, None], 1):
        sheet.cell(6, col, value)
        if duplicate:
            sheet.cell(7, col, value.lower() if isinstance(value, str) else value)
    stream = BytesIO(); workbook.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize('band', AGE_BANDS)
def test_band_contract_matches_manual_and_workbook(band):
    payload = intake_request(); payload['participants'][0]['age'] = band
    assert IntakeSubmissionRequest.model_validate(payload).participants[0].age == band
    assert parse_participants_workbook(workbook_content(band))[0]['age'] == band


@pytest.mark.parametrize('value', [None, '', '   ', 30, '30', '17-25', '65+'])
def test_exact_age_and_missing_or_unknown_band_are_rejected(value):
    payload = intake_request(); payload['participants'][0]['age'] = value
    with pytest.raises(ValidationError): IntakeSubmissionRequest.model_validate(payload)
    with pytest.raises(HTTPException, match='rango de edad'):
        parse_participants_workbook(workbook_content(value))


def test_workbook_duplicates_block_with_email_and_actual_rows():
    with pytest.raises(HTTPException) as error:
        parse_participants_workbook(workbook_content('26-35', True))
    assert error.value.status_code == 400
    assert 'ana@example.org' in error.value.detail
    assert 'filas 6 y 7' in error.value.detail


def test_api_blocks_case_insensitive_duplicate_without_changing_roster():
    payload = intake_request()
    payload['participants'].append({**deepcopy(payload['participants'][0]), 'email':'ANA@empresa.com'})
    original = deepcopy(payload)
    with pytest.raises(ValidationError) as error:
        IntakeSubmissionRequest.model_validate(payload)
    message = str(error.value)
    assert 'ana@empresa.com' in message
    assert 'persona 1, persona 2' in message
    assert payload == original


def test_api_blocks_shared_duplicate_with_both_positions():
    payload = intake_request()
    mailbox = {'label':'Mesa de ayuda','email':'mesa@empresa.com','area':'Soporte','estimated_users':2}
    payload.update(recipient_mode='shared',participants=[],shared_mailboxes=[mailbox,{**mailbox,'email':'MESA@empresa.com'}])
    with pytest.raises(ValidationError) as error:
        IntakeSubmissionRequest.model_validate(payload)
    assert 'mesa@empresa.com' in str(error.value)
    assert 'casilla compartida 1, casilla compartida 2' in str(error.value)


def test_excel_source_rows_survive_empty_rows():
    workbook=load_workbook(BytesIO(workbook_content('26-35')))
    sheet=workbook['Participantes']
    for column in range(1,8):sheet.cell(10,column,sheet.cell(6,column).value)
    sheet['C10']='otra@example.org'
    stream=BytesIO();workbook.save(stream)
    assert [p['source_row'] for p in parse_participants_workbook(stream.getvalue())] == [6,10]
    sheet['C10']='ANA@example.org';stream=BytesIO();workbook.save(stream)
    with pytest.raises(HTTPException, match='filas 6 y 10'):
        parse_participants_workbook(stream.getvalue())


@pytest.mark.parametrize('days,accepted', [(-1,False),(0,False),(1,False),(2,True),(3,True)])
def test_start_date_margin_in_argentina(days,accepted):
    payload = intake_request()
    start = datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date() + timedelta(days=days)
    payload.update(allowed_start_date=start, allowed_end_date=start)
    if accepted: IntakeSubmissionRequest.model_validate(payload)
    else:
        with pytest.raises(ValidationError, match='dos días'): IntakeSubmissionRequest.model_validate(payload)


def test_excel_validation_is_a_text_list_for_every_allowed_row():
    sheet = load_workbook(TEMPLATE)['Participantes']
    assert sheet['F5'].value == 'Rango de edad *'
    validations = [v for v in sheet.data_validations.dataValidation if 'F6' in v]
    assert len(validations) == 1
    assert validations[0].type == 'list'
    assert validations[0].formula1 == '"' + ','.join(AGE_BANDS) + '"'
    assert 'F1005' in validations[0]
    assert sheet['F6'].number_format == '@'


@pytest.mark.parametrize('value,band', [(18,'18-25'),(25,'18-25'),(26,'26-35'),(35,'26-35'),(36,'36-45'),(45,'36-45'),(46,'46-55'),(55,'46-55'),(56,'56+'),(100,'56+'),(17,None),('unknown',None),('56+','56+')])
def test_historical_read_compatibility(value,band):
    assert historical_age_band(value) == band
