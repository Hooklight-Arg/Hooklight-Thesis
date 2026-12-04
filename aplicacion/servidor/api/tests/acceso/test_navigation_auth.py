"""B13 entrance policy uses authenticated DB authority, never frontend role claims."""
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from fastapi import HTTPException
from app import auth, auth_repository as repo
from app.models import LocalLoginRequest, OIDCExchangeRequest

class Database:
    def __init__(self, role): self.role=role;self.query='';self.queries=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def cursor(self):return self
    def execute(self,query,params=()):self.query=query;self.queries.append(query);return self
    def fetchone(self):
        if 'local_password_hash' in self.query:return ('user','fixture@example.test','hash')
        if 'SELECT id::text,email FROM app_users' in self.query:return ('user','fixture@example.test')
        if 'hooklight_platform_role' in self.query:return (self.role if self.role in {'platform_admin','campaign_manager','approver','analyst'} else None,)
        if 'SELECT organization_id::text,organization_name FROM hooklight_operator_organizations' in self.query:return ('A','Org A')
        if 'SELECT organization_id FROM hooklight_operator_organizations' in self.query:return ('A',)
        if 'SELECT role FROM organization_memberships' in self.query:return (self.role,)
        if "role='platform_admin'" in self.query:return (1,) if self.role=='platform_admin' else None
        if 'SELECT name FROM organizations' in self.query:return ('Org A',)
        if 'email_analysis_enabled' in self.query:return (False,)
        return None
    def fetchall(self):
        if 'oidc_subject' in self.query:return [('user','fixture@example.test','A',self.role,False,'subject')]
        return [('A',self.role)]

@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_auto_local_scope_from_real_membership(role,monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL','fixture')
    db=Database(role)
    with patch.dict('sys.modules',{'psycopg':SimpleNamespace(connect=lambda *_,**__:db)}),patch.object(repo,'verify_password',return_value=True):
        result=repo.find_local_membership(email='fixture@example.test',password='fixture',context='auto')
    assert result.role==role
    assert result.organization_id==(None if role=='platform_admin' else 'A')
    if role=='platform_admin':assert not any('hooklight_operator_organizations' in q or 'set_config' in q for q in db.queries)

@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst'])
def test_auto_oidc_scope_from_real_membership(role,monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL','fixture');db=Database(role)
    with patch.dict('sys.modules',{'psycopg':SimpleNamespace(connect=lambda *_,**__:db)}):
        result=repo.find_active_membership(issuer='fixture',subject='subject',email='fixture@example.test',context='auto')
    assert result.organization_id==(None if role=='platform_admin' else 'A')
    if role=='platform_admin':assert not any('set_config' in q for q in db.queries)

def test_auto_local_is_forwarded_without_changing_legacy_default(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_LOCAL_LOGIN_ENABLED','true')
    membership=repo.Membership('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','fixture@example.com',None,None,'platform_admin',False)
    payload=LocalLoginRequest(email='fixture@example.com',password='SyntheticPassword123!',context='auto')
    with patch.object(auth,'find_local_membership',return_value=membership) as resolver:
        result=auth.authenticate_local_user(payload)
    assert resolver.call_args.kwargs['context']=='auto'
    assert result.user.organization_id is None
    assert LocalLoginRequest(email=payload.email,password=payload.password).context=='organization'

def test_auto_oidc_parent_is_rejected_before_any_provider():
    request=OIDCExchangeRequest(code='fixture-code',code_verifier='a'*43,redirect_uri='https://fixture.test/operator/',context='auto',organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb')
    with patch.object(auth,'_post_form_json',side_effect=AssertionError('provider forbidden')):
        with pytest.raises(HTTPException) as exc:auth.exchange_oidc_code(request)
    assert exc.value.status_code==422

def test_invalid_password_cannot_obtain_auto_authority(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL','fixture');db=Database('platform_admin')
    with patch.dict('sys.modules',{'psycopg':SimpleNamespace(connect=lambda *_,**__:db)}),patch.object(repo,'verify_password',return_value=False):
        assert repo.find_local_membership(email='fixture@example.test',password='bad',context='auto') is None
    assert not any('hooklight_platform_role' in q or 'hooklight_operator_organizations' in q for q in db.queries)

def test_every_operator_script_is_served_by_real_application():
    import re
    from fastapi.testclient import TestClient
    from app.main import app
    client=TestClient(app)
    html=client.get('/operator/').text
    for url in re.findall(r'<script src="([^"]+)"',html):
        response=client.get(url)
        assert response.status_code==200,url
        assert 'javascript' in response.headers['content-type']

def test_switching_organization_never_promotes_technical_token(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local');monkeypatch.setenv('HOOKLIGHT_TECHNICAL_TOKEN_ENABLED','true')
    original=auth.AuthPrincipal('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','fixture@example.com','bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','A','platform_admin',False,'technical')
    membership=repo.Membership(original.user_id,original.email,'cccccccc-cccc-4ccc-8ccc-cccccccccccc','B','platform_admin',False)
    from app.models import OperatorOrganizationSwitchRequest
    with patch.object(auth,'switch_active_organization',return_value=membership),patch.object(repo,'record_organization_entry') as audit:
        result=auth.switch_operator_organization(original,OperatorOrganizationSwitchRequest(organization_id=membership.organization_id))
    audit.assert_called_once_with(membership)
    switched=auth.verify_access_token(result.access_token)
    assert switched.organization_id==membership.organization_id and switched.token_kind=='technical'
    with pytest.raises(HTTPException) as exc:auth.global_operator_context(switched)
    assert exc.value.status_code==403
