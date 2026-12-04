import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import re
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
import pytest

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_creation import OrganizationCreateInput, _LegacyOrganizationInput
from app.domain_contracts import document_hash
from app.main import app
from app.organization_form import organization_form_options

ADMIN=AuthPrincipal(str(uuid4()),'synthetic@example.org',None,None,'platform_admin',False)


def profile(**changes):
    return {'name':'Empresa sintética','industry':'Educación','country':'Argentina','province':'Mendoza','department':'Godoy Cruz','idempotency_key':str(uuid4()),**changes}


def headers(actor=ADMIN):
    return {'Authorization':'Bearer '+issue_access_token(Membership(actor.user_id,actor.email,actor.organization_id,actor.organization_name,actor.role,False),token_kind=actor.token_kind)}


def test_choices_match_the_institutional_form():
    source=Path(__file__).parents[1].joinpath('app/static/intake.js').read_text(encoding='utf-8')
    assert organization_form_options()=={'sectors':json.loads(re.search(r'const sectors = (\[[^\n]+\]);',source)[1]),'locations':json.loads(re.search(r'const locations = (\{[\s\S]*?\n\});',source)[1])}


@pytest.mark.parametrize('changes',[{'country':''},{'province':None},{'department':None},{'industry':'Sin informar'},{'province':'Buenos Aires'},{'department':'Inventada'},{'country':'Chile'},{'logo_data_url':'data:image/svg+xml;base64,PHN2Zy8+'}])
def test_incomplete_or_inconsistent_profiles_fail_before_repository(monkeypatch,changes):
    monkeypatch.setattr('app.main.create_manual_organization',lambda *_:pytest.fail('invalid profile reached repository'))
    assert TestClient(app).post('/v1/operator/organizations',json=profile(**changes),headers=headers()).status_code==422


def test_profile_and_logo_are_normalized_and_all_fields_reach_command(monkeypatch):
    output=BytesIO();Image.new('RGB',(240,120),'orange').save(output,format='PNG')
    logo='data:image/png;base64,'+base64.b64encode(output.getvalue()).decode()
    captured=[]
    monkeypatch.setattr('app.main.create_manual_organization',lambda principal,payload:captured.append(payload) or {'organization':{'name':payload.name}})
    assert TestClient(app).post('/v1/operator/organizations',json=profile(logo_data_url=logo),headers=headers()).status_code==201
    saved=captured[0]
    assert (saved.country,saved.province,saved.department)==('Argentina','Mendoza','Godoy Cruz')
    image=Image.open(BytesIO(base64.b64decode(saved.logo_data_url.split(',')[1])))
    assert image.size==(128,64) and not image.info


def test_options_are_authenticated_and_creation_roles_remain_unchanged():
    client=TestClient(app)
    assert client.get('/v1/operator/organization-directory/form-options').status_code==401
    assert client.get('/v1/operator/organization-directory/form-options',headers=headers()).json()==organization_form_options()
    for role in ['campaign_manager','approver','analyst']:
        assert client.get('/v1/operator/organization-directory/form-options',headers=headers(replace(ADMIN,role=role,organization_id=str(uuid4()),organization_name='Empresa sintética'))).status_code==403


def test_old_creation_receipt_digest_is_unchanged():
    old=_LegacyOrganizationInput(name='Empresa',industry='Sin informar',idempotency_key=uuid4())
    expanded=OrganizationCreateInput(**old.model_dump())
    stripped=_LegacyOrganizationInput(**expanded.model_dump(exclude={'country','province','department','logo_data_url'}))
    assert document_hash('create_organization',old)==document_hash('create_organization',stripped)
