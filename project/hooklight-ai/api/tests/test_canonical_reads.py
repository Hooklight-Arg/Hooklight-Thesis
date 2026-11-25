"""B12 HTTP/auth boundary failures; PostgreSQL acceptance is in scripts/."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.auth import AuthPrincipal, issue_access_token, verify_access_token, require_organization_context
from app.auth_repository import Membership
from app.main import app
from app.canonical_reads import read_cursor, decode_cursor
from app.operator_repository import OperatorRepositoryError

ADMIN = AuthPrincipal('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','admin@example.com',None,None,'platform_admin',False)


def test_activity_exposes_only_typed_presentation_facts():
    from app.canonical_reads import activity_context
    facts=activity_context({'recipient_count':12,'persisted':2,'draft_ids':['private-id'],
        'previous_name':'Antes','name':'Después','notes':'PRIVATE','recipient_email':'private@example.org',
        'content_hash':'PRIVATE','token':'PRIVATE','html_body':'PRIVATE','reason':'PRIVATE'})
    assert facts=={'recipient_count':12,'persisted':2,'draft_count':1,'previous_name':'Antes','name':'Después'}
    assert activity_context(None)=={} and activity_context(['bad'])=={}
    assert activity_context({'recipient_count':True,'persisted':-1,'intentions':'12','stopped_deliveries':1000001})=={}


def test_activity_response_discards_raw_facts_and_preserves_scope(monkeypatch):
    from contextlib import contextmanager
    from app import canonical_reads as reads
    @contextmanager
    def cursor(principal,scope):
        assert principal==ADMIN and scope=='global'
        yield object()
    monkeypatch.setattr(reads,'read_cursor',cursor)
    monkeypatch.setattr(reads,'_page',lambda *args,**kwargs:{'items':[{
        'order_key':'private','organization_id':ADMIN.user_id,'resource':None,
        'resource_type':'campaign_email','action':'replace_recipients',
        'event_facts':{'recipient_count':12,'token':'PRIVATE','recipient_email':'PRIVATE','notes':'PRIVATE'}}]})
    result=reads.activity(ADMIN,scope='global')
    assert result['items'][0]['event_context']=={'recipient_count':12}
    assert result['items'][0]['resource_type']=='campaign_email'
    assert 'PRIVATE' not in str(result) and 'event_facts' not in str(result)


def test_every_emitted_audit_action_has_a_human_presentation():
    import ast
    import re
    from pathlib import Path
    root=Path(__file__).parents[1]/'app'
    source=(root/'static/operator-navigation.js').read_text(encoding='utf-8')
    activity_types = source.split('const activityTypes={', 1)[1].split('\n  };', 1)[0]
    keys = re.findall(r"""^    ('[\w.]+'|"[\w.]+"|\w+)\s*:""", activity_types, re.M)
    catalog = {key.strip("'\"") for key in keys}
    emitted=set()
    partner_emitted=set()
    for path in root.glob('*.py'):
        if path.name=='partner_repository.py':
            continue  # Separate partner_audit_logs, outside this activity endpoint.
        tree=ast.parse(path.read_text(encoding='utf-8-sig'))
        calls_partner_audit=any(
            isinstance(node,ast.ImportFrom) and node.module=='partner_repository'
            and any(alias.name=='_audit' and not alias.asname for alias in node.names)
            for node in tree.body
        )
        labels=partner_emitted if calls_partner_audit else emitted
        for call in ast.walk(tree):
            if isinstance(call,ast.Call) and isinstance(call.func,ast.Name) and call.func.id=='_audit' and len(call.args)>2:
                action=call.args[2]
                if isinstance(action,ast.Constant) and isinstance(action.value,str):labels.add(action.value)
    # Dynamic commands/SQL writers: their business enums are explicitly bounded.
    emitted.update({'create_email','rename_email','rename_organization','rename_campaign','generate_revision','edit_revision',
        'approve_revision','reject_revision','request_correction','select_execution','deselect_execution',
        'organization_created','organization_archive','organization_restore','organization_trash','organization_purge',
        'guard_enabled','guard_disabled','local_admin_bootstrap'})
    for prefix in ['intake','system','campaign_drafts']:
        emitted.update(prefix+'_'+value for value in ['approved','rejected','correction_requested'])
    assert not emitted-catalog,sorted(emitted-catalog)
    from app.audit_presentation import ACTIONS
    assert not emitted-ACTIONS.keys(),sorted(emitted-ACTIONS.keys())
    partner_source=(root/'static/partner.js').read_text(encoding='utf-8')
    partner_catalog=set(re.findall(r"'(partner\.[\w.]+)'\s*:",partner_source))
    assert not partner_emitted-partner_catalog,sorted(partner_emitted-partner_catalog)


def token(principal=ADMIN):
    fields={k:getattr(principal,k) for k in Membership.__dataclass_fields__}
    return issue_access_token(Membership(**fields),token_kind=principal.token_kind)


def test_global_is_null_tenant_explicit_signed_authority():
    assert verify_access_token(token()) == ADMIN
    with pytest.raises(HTTPException) as exc:
        require_organization_context(ADMIN)
    assert exc.value.status_code==403


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_nonadmin_cannot_receive_global_token(role):
    if role=='member':
        # Personal subscribers now have a tenantless member token. Tenantless
        # does not grant the platform administrator's global read authority.
        from app.auth import global_operator_context
        principal=verify_access_token(token(replace(ADMIN,role=role)))
        assert principal.role=='member' and principal.organization_id is None
        with pytest.raises(HTTPException) as exc:
            global_operator_context(principal)
        assert exc.value.status_code==403
        return
    with pytest.raises(ValueError):
        token(replace(ADMIN,role=role))


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_global_scope_denied_before_database_connection(role):
    actor=replace(ADMIN,role=role,organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb')
    with patch.dict('sys.modules',{'psycopg': SimpleNamespace(connect=lambda *_: (_ for _ in ()).throw(AssertionError('must not connect')))}):
        with pytest.raises(OperatorRepositoryError) as exc:
            with read_cursor(actor,'global'):
                pass
    assert exc.value.status_code==403


def test_global_token_cannot_authorize_existing_write_or_generation():
    client=TestClient(app)
    headers={'Authorization':'Bearer '+token()}
    for path in ['/campaigns/generate','/v1/operator/organizations/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb/campaigns']:
        r=client.post(path,headers=headers,json={})
        assert r.status_code==403,r.text


def test_read_failure_is_503_never_empty_success(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL','postgresql://invalid')
    with patch.dict('sys.modules',{'psycopg': SimpleNamespace(connect=lambda *_: None)}):
        r=TestClient(app).get('/v1/operator/resources/summary?scope=global',headers={'Authorization':'Bearer '+token()})
    assert r.status_code==503 and 'counts' not in r.json()


@pytest.mark.parametrize('query',['limit=0','limit=101','scope=unknown','classification=unknown','organization_id=bad'])
def test_invalid_read_filters_are_422(query):
    r=TestClient(app).get('/v1/operator/resources/campaigns?'+query,headers={'Authorization':'Bearer '+token()})
    assert r.status_code==422


@pytest.mark.parametrize('value',['garbage','e30','WyJhIl0'])
def test_invalid_cursor_rejected(value):
    with pytest.raises(OperatorRepositoryError) as exc:
        decode_cursor(value,'scope')
    assert exc.value.status_code==422


def test_technical_token_cannot_enter_global():
    with pytest.raises(ValueError):
        token(replace(ADMIN,token_kind='technical'))


def test_scoped_technical_admin_cannot_acquire_global_user_authority(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    monkeypatch.setenv('HOOKLIGHT_TECHNICAL_TOKEN_ENABLED','true')
    actor=replace(ADMIN,organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
                  organization_name='Synthetic',token_kind='technical')
    client=TestClient(app)
    with patch('app.auth.resolve_global_membership',return_value=Membership(ADMIN.user_id,ADMIN.email,None,None,'platform_admin',False)):
        h={'Authorization':'Bearer '+token(actor)}
        assert client.post('/v1/auth/context/global',headers=h).status_code==403
        assert client.get('/v1/operator/resources/campaigns?scope=global',headers=h).status_code==403


def test_global_oidc_rejects_contradictory_tenant_before_provider():
    from app.auth import exchange_oidc_code
    from app.models import OIDCExchangeRequest
    payload=OIDCExchangeRequest(code='synthetic-code',code_verifier='a'*43,
        redirect_uri='https://operator.example.test/operator/',context='global',
        organization_id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb')
    with patch('app.auth._post_form_json',side_effect=AssertionError('no provider call')):
        with pytest.raises(HTTPException) as exc:
            exchange_oidc_code(payload)
    assert exc.value.status_code==422
