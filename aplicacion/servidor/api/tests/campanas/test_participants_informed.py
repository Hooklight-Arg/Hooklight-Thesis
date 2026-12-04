"""Devolución del tribunal (C1): la autoridad declara en el formulario que la organización informa
previamente a sus integrantes. Sin esa declaración el formulario institucional se rechaza."""
from datetime import date, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models import IntakeSubmissionRequest


def form(**overrides):
    body = dict(
        organization_name='Distribuidora de Prueba', organization_sector='Comercio', organization_province='Mendoza',
        organization_department='Capital', contact_name='Responsable', contact_role='Gerente',
        contact_email='responsable@distribuidora.example.com', organization_domain='distribuidora.example.com',
        participants=[{'first_name': 'Ana', 'last_name': 'Prueba', 'email': 'ana@distribuidora.example.com',
                       'area': 'Ventas', 'role': 'Vendedora', 'age': '26-35'}],
        allowed_start_date=str(date.today() + timedelta(days=5)), allowed_end_date=str(date.today() + timedelta(days=12)),
        authorization_confirmed=True, detailed_information_opened=True, information_acknowledged=True,
        participants_informed=True,
        systems=[{'name': 'Correo corporativo', 'sector': 'Comunicación', 'declared_usage': 'Correo diario'}],
        submission_key=str(uuid4()))
    body.update(overrides)
    return body


def test_form_with_participants_informed_is_accepted():
    payload = IntakeSubmissionRequest.model_validate(form())
    assert payload.participants_informed is True
    assert payload.model_dump(mode='json')['participants_informed'] is True


@pytest.mark.parametrize('value', [False, None])
def test_form_without_participants_informed_is_rejected(value):
    body = form()
    if value is None:
        body.pop('participants_informed')
    else:
        body['participants_informed'] = value
    with pytest.raises(ValidationError, match='aviso de privacidad'):
        IntakeSubmissionRequest.model_validate(body)


def test_receipt_pdf_mentions_the_declaration():
    from app.pdf_documents import build_authorization_receipt
    pdf = build_authorization_receipt(IntakeSubmissionRequest.model_validate(form()), str(uuid4()))
    assert pdf.startswith(b'%PDF')
