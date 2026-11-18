"""HTTP/validation tests use doubles; real RLS/evidence checks live in scripts/."""
from dataclasses import replace
from uuid import uuid4
from unittest.mock import patch
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_creation import OrganizationCreateInput, create_manual_organization
from app.resource_names import ResourceRenameInput, rename_resource
from app.operator_repository import OperatorRepositoryError
from app.main import app

ADMIN=AuthPrincipal(str(uuid4()),'admin@example.test',str(uuid4()),'Empresa','platform_admin',False)


@pytest.fixture(autouse=True)
def local_credential_stamp(monkeypatch):
    monkeypatch.setattr('app.auth._credential_stamp', lambda _user_id: '')


def headers(actor):
    fields={k:getattr(actor,k) for k in Membership.__dataclass_fields__}
    return {'Authorization':'Bearer '+issue_access_token(Membership(**fields),token_kind=actor.token_kind)}


@pytest.mark.parametrize('name',['',' ','\u200b','Nombre\nmal','x'*241,None,12])
def test_visible_names_keep_existing_domain_validation(name):
    for contract,body in [(OrganizationCreateInput,{'name':name,'idempotency_key':uuid4()}),
            (ResourceRenameInput,{'name':name,'expected_name':'Anterior','idempotency_key':uuid4()})]:
        with pytest.raises(ValidationError):contract(**body)


def test_trim_and_server_owned_fields():
    assert OrganizationCreateInput(name=' Empresa ',idempotency_key=uuid4()).name=='Empresa'
    for field in ['organization_id','campaign_id','classification','approved','role']:
        with pytest.raises(ValidationError):OrganizationCreateInput(name='Empresa',idempotency_key=uuid4(),**{field:'injected'})


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_manual_create_requires_human_platform_admin_before_db(role):
    with patch.dict('sys.modules',{'psycopg':SimpleNamespace(connect=lambda *_: (_ for _ in ()).throw(AssertionError('no DB connection')))}):
        with pytest.raises(OperatorRepositoryError) as exc:create_manual_organization(replace(ADMIN,role=role),OrganizationCreateInput(name='Empresa',idempotency_key=uuid4()))
        assert exc.value.status_code==403


def test_manual_create_is_rejected_in_production_even_for_an_admin(monkeypatch):
    monkeypatch.setattr('app.campaign_creation.is_local_environment', lambda: False)
    r = TestClient(app).post(
        '/v1/operator/organizations',
        json={'name': 'Empresa de prueba', 'idempotency_key': str(uuid4())},
        headers=headers(replace(ADMIN, organization_id=None, organization_name=None)),
    )
    assert r.status_code == 403
    assert r.json()['detail'] == 'En el servidor las empresas llegan por el formulario.'


@pytest.mark.parametrize('kind,role',[('organization','campaign_manager'),('organization','approver'),('campaign','approver'),('campaign','analyst')])
def test_rename_is_not_review_authority(kind,role):
    with patch.dict('sys.modules',{'psycopg':SimpleNamespace(connect=lambda *_: (_ for _ in ()).throw(AssertionError('no DB connection')))}):
        with pytest.raises(OperatorRepositoryError) as exc:rename_resource(replace(ADMIN,role=role),kind,ADMIN.organization_id,ResourceRenameInput(name='Nuevo',expected_name='Anterior',idempotency_key=uuid4()))
        assert exc.value.status_code==403


def test_global_read_token_cannot_rename_and_technical_admin_cannot_create():
    actor=replace(ADMIN,organization_id=None,organization_name=None)
    r=TestClient(app).patch(f'/v1/operator/organizations/{ADMIN.organization_id}',json={'name':'Nuevo','expected_name':'Anterior','idempotency_key':str(uuid4())},headers=headers(actor))
    assert r.status_code==403
    with pytest.raises(OperatorRepositoryError):create_manual_organization(replace(ADMIN,token_kind='technical'),OrganizationCreateInput(name='Empresa',idempotency_key=uuid4()))


def test_manual_create_api_uses_explicit_b03_command(monkeypatch):
    captured=[]
    monkeypatch.setattr('app.main.create_manual_organization',lambda p,b:captured.append((p,b)) or {'organization':{'name':b.name}})
    r=TestClient(app).post('/v1/operator/organizations',json={'name':'  Empresa elegida  ','idempotency_key':str(uuid4())},headers=headers(replace(ADMIN,organization_id=None,organization_name=None)))
    assert r.status_code==201 and captured[0][1].name=='Empresa elegida'
