from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from uuid import UUID, uuid4
from zipfile import ZipFile

from fastapi import HTTPException
from pypdf import PdfReader
from pydantic import ValidationError
import pytest

from app.auth import AuthPrincipal
from app import individual_reports as reports
from app.institutional_terms import TERMS_VERSION, acknowledged_version

NOW = datetime(2026, 10, 24, 17, tzinfo=timezone.utc)
ORG = str(uuid4())
CLIENT = uuid4()
PERSON = uuid4()
OTHER = uuid4()


def actor(role, *, kind='user'):
    return AuthPrincipal(str(uuid4()), 'equipo@example.org', ORG, 'Organización', role, False, kind)


def options(principal, partner=False, include_people=False):
    if partner:
        return reports.partner_options(CLIENT, 'ejemplo', include_people=include_people, principal=principal)
    return reports.operator_options('ejemplo', include_people=include_people, principal=principal)


def generate(principal, partner=False, **changes):
    payload = reports.IndividualReportInput(**form(**changes))
    if partner:
        return reports.partner_download(CLIENT, 'ejemplo', payload, principal=principal)
    return reports.operator_download('ejemplo', payload, principal=principal)


def campaign(**changes):
    return dict(id='ejemplo', name='Medición de octubre', organization='Clínica de prueba',
                start_date=NOW-timedelta(days=5), end_date=NOW, results_closed_at=NOW+timedelta(days=3),
                status='completed', tracking_status='closed', anonymized_at=None, difficulty='media',
                accepted_terms=True) | changes


def form(**changes):
    return dict(reason='Capacitación puntual del área', reference='Pedido institucional 26',
                people=[str(PERSON)]) | changes


@pytest.mark.parametrize('partner,role', [
    (False, 'analyst'), (False, 'member'), (False, 'campaign_manager'),
    (False, 'partner_admin'), (False, 'partner_manager'), (False, 'partner_analyst'),
    (True, 'analyst'), (True, 'member'), (True, 'campaign_manager'),
    (True, 'platform_admin'), (True, 'approver'), (True, 'partner_manager'), (True, 'partner_analyst'),
])
def test_role_cannot_read_people_or_generate(partner, role):
    with pytest.raises(HTTPException) as error:
        options(actor(role), partner, include_people=True)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        generate(actor(role), partner)
    assert error.value.status_code == 403


def test_technical_identity_cannot_generate():
    with pytest.raises(HTTPException) as error:
        generate(actor('platform_admin', kind='technical'))
    assert error.value.status_code == 403


@pytest.mark.parametrize('opened,expected', [(None, None), ('2026-11-18', None), (TERMS_VERSION, TERMS_VERSION)])
def test_intake_and_renewal_stamp_version_served_with_the_terms(monkeypatch, opened, expected):
    from app import authorization_renewals, main
    from app.models import IntakeSubmissionRequest

    monkeypatch.setattr(main, 'submit_intake', lambda payload, *_: payload.institutional_terms_version)
    monkeypatch.setattr(authorization_renewals, 'submit_renewal', lambda _, payload: payload.institutional_terms_version)
    intake = IntakeSubmissionRequest.model_construct(institutional_terms_version=TERMS_VERSION)
    renewal = authorization_renewals.RenewalInput.model_construct(institutional_terms_version=TERMS_VERSION)
    assert main.intake_submissions(intake, terms_version=opened) == expected
    assert authorization_renewals.submit(renewal, terms_version=opened) == expected


class Cursor:
    def __init__(self):
        self.commands = []

    def execute(self, sql, values=None):
        self.commands.append((sql, values))
        return self

    def fetchall(self):
        return [{'name': 'Lucía Ferreyra', 'email': 'lucia@example.invalid'},
                {'name': 'Otra Persona', 'email': 'otra@example.invalid'}]


def fake_report(monkeypatch, data):
    cursor = Cursor()
    audits = []

    @contextmanager
    def scope(principal, organization_id, client_id, *, read_only):
        reports._check_role(principal, client_id is not None)
        yield cursor, ORG, {'name': 'Partner Ejemplo'} if client_id else None

    monkeypatch.setattr(reports, '_report_cursor', scope)
    monkeypatch.setattr(reports, '_campaign', lambda *_: data)
    monkeypatch.setattr(reports, '_audit', lambda *args: audits.append(args[1:]))
    monkeypatch.setattr(reports, 'audit_partner', lambda *args: audits.append(args[1:]))
    return audits


@pytest.mark.parametrize('partner,role', [(False, 'platform_admin'), (False, 'approver'), (True, 'partner_admin')])
def test_availability_requires_closed_results_and_version(monkeypatch, partner, role):
    data = campaign(accepted_terms=False)
    audits = fake_report(monkeypatch, data)
    principal = actor(role)
    assert json.loads(options(principal, partner, include_people=True).body) == {
        'visible': True, 'enabled': False, 'message': reports.RENEWAL_NOTICE}
    with pytest.raises(HTTPException) as error:
        generate(principal, partner)
    assert error.value.status_code == 403
    data.update(accepted_terms=True, status='running', tracking_status='open')
    assert json.loads(options(principal, partner).body) == {'visible': False, 'enabled': False}
    with pytest.raises(HTTPException) as error:
        generate(principal, partner)
    assert error.value.status_code == 409
    assert not audits
    assert acknowledged_version(TERMS_VERSION) == TERMS_VERSION
    assert acknowledged_version('2026-11-18') is None
    assert acknowledged_version(None) is None


@pytest.mark.parametrize('invalid', [
    {'reason': '   aaa   '}, {'reference': '   '}, {'people': []}, {'people': [str(PERSON)] * 2},
])
def test_validation(invalid):
    with pytest.raises(ValidationError):
        generate(actor('approver'), **invalid)


def test_partner_outside_the_portfolio_is_forbidden(monkeypatch):
    cursor = Cursor()
    cursor.fetchone = lambda: None

    class Connection:
        @contextmanager
        def cursor(self):
            yield cursor

    @contextmanager
    def connect(*args, **kwargs):
        yield Connection()

    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', 'stub')
    monkeypatch.setattr(reports, 'connect', connect)
    with pytest.raises(HTTPException) as error:
        options(actor('partner_admin'), partner=True)
    assert error.value.status_code == 403
    assert any('hooklight_partner_client_scope' in sql and values == (CLIENT,) for sql, values in cursor.commands)


def people_and_deliveries():
    p = dict(id=str(PERSON), name='Lucía Ferreyra', email='lucia@example.invalid', area='Compras',
             role='Compradora', site='Sede Centro', clicked=True)
    other = dict(p, id=str(OTHER), name='Otra Persona', email='otra@example.invalid', clicked=False)
    first = dict(participant_id=str(PERSON), area='Compras', sent_at=NOW, opened_at=NOW+timedelta(minutes=2),
                 clicked_at=NOW+timedelta(minutes=6), subject='Aviso urgente de compras',
                 metadata={'risk_signals': ['Enlace inesperado', 'Urgencia'], 'brand_name': 'Portal Interno',
                           'brand_origin': 'declared', 'trap_type': 'Aviso con plazo'}, scenario_data=None)
    second = dict(first, sent_at=NOW+timedelta(hours=1), opened_at=NOW+timedelta(hours=1, minutes=5),
                  clicked_at=None, subject='Consulta de Otra Persona, otra@example.invalid',
                  metadata={'risk_signals': ['Remitente desconocido'], 'brand_origin': 'deduced'})
    return [p, other], [first, second, dict(first, participant_id=str(OTHER), subject='ASUNTO DE OTRA PERSONA')]


@pytest.mark.parametrize('partner,role', [(False, 'platform_admin'), (False, 'approver'), (True, 'partner_admin')])
def test_zip_audit_pdf_and_person_isolation(monkeypatch, partner, role):
    audits = fake_report(monkeypatch, campaign())
    people, deliveries = people_and_deliveries()
    monkeypatch.setattr(reports, '_eligible_people', lambda *_: people)
    monkeypatch.setattr(reports, '_deliveries', lambda *_: deliveries)
    monkeypatch.setattr(reports, '_history', lambda *_: [
        dict(participant_id=str(PERSON), end_date=NOW-timedelta(days=30), received=2, clicks=2)])
    principal = actor(role)
    assert json.loads(options(principal, partner).body) == {'visible': True, 'enabled': True}
    assert len(json.loads(options(principal, partner, include_people=True).body)['people']) == 2
    with pytest.raises(HTTPException) as error:
        generate(principal, partner, people=[str(uuid4())])
    assert error.value.status_code == 422
    response = generate(principal, partner)
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'private, no-store'
    assert len(audits) == 1 and audits[0][0].user_id == principal.user_id
    assert audits[0][1] == 'individual_report.generated'
    assert audits[0][-1] == dict(campaign_id='ejemplo', reason=form()['reason'], reference=form()['reference'],
                                 person_ids=[str(PERSON)])
    with ZipFile(BytesIO(response.body)) as archive:
        assert archive.namelist() == ['informe-individual-001.pdf']
        pdf = PdfReader(BytesIO(archive.read(archive.namelist()[0])))
    assert 1 <= len(pdf.pages) <= 2
    text = '\n'.join(page.extract_text() for page in pdf.pages)
    for expected in ('Lucía Ferreyra', 'Evolución', 'Línea de tiempo', 'Qué le conviene practicar',
                     '24/10/2026 14:06', 'Portal Interno', 'Declarada', 'No se capturó ningún dato'):
        assert expected in text
    for hidden in ('Otra Persona', 'otra@example.invalid', 'ASUNTO DE OTRA PERSONA', 'Su área', 'Sugerencia para quien acompaña'):
        assert hidden not in text
    assert ('Partner Ejemplo' in text) == (role == 'partner_admin')


@pytest.mark.parametrize('people,expected', [(4, None), (5, 100)])
def test_small_area_gate_by_distinct_people(people, expected):
    _, deliveries = people_and_deliveries()
    rows = [dict(deliveries[0], participant_id=str(UUID(int=index + 1))) for index in range(people)]
    rows.append(rows[0])
    assert reports._comparison(rows, {'area': 'Compras'}) == (100, expected, 360 if expected is not None else None)


def test_compact_report_keeps_all_32_emails_in_two_pages():
    from app.individual_report_pdf import render

    people, _ = people_and_deliveries()
    emails = [dict(sent_at=NOW, opened_at=NOW+timedelta(minutes=2), clicked_at=None,
                   subject=f'Correo de práctica {index:02}', brand='Portal interno',
                   origin='declared', kind='Enlace inesperado', signals=['Enlace fuera del portal habitual'],
                   categories={'link'}, delay=None) for index in range(1, 33)]
    document = render(campaign(), people[0], emails, [], total_rate=10, area_rate=12, area_median=None,
                      reason=form()['reason'], reference=form()['reference'], actor='operador@example.org',
                      generated_at=NOW)
    pdf = PdfReader(BytesIO(document))
    assert 1 <= len(pdf.pages) <= 2
    text = ' '.join(page.extract_text() for page in pdf.pages)
    assert all(f'Correo de práctica {index:02}' in text for index in range(1, 33))
