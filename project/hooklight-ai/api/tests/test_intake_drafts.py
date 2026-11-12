from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.intake_drafts import SaveDraft, Snapshot, code_for, authorized, draft_message, router


def draft_input():
    return {'organization':'Cooperativa Ejemplo','email':'ana@example.org',
            'snapshot':{'fields':{'organization_name':'Cooperativa Ejemplo','contact_email':'ana@example.org'},
                        'participants':[{'email':'eva@example.org','age':''}],
                        'customSystems':['Portal interno']}}


def test_partial_draft_accepts_incomplete_rows_but_never_consent():
    assert SaveDraft.model_validate(draft_input()).snapshot.participants[0]['age']==''
    body=draft_input();body['snapshot']['fields']['authorization_confirmed']='true'
    with pytest.raises(ValidationError,match='firmas ni consentimiento'):SaveDraft.model_validate(body)


@pytest.mark.parametrize('change',[
    lambda p:p.update(email='otra@example.org'),
    lambda p:p['snapshot']['fields'].update(organization_name='Otra'),
    lambda p:p['snapshot']['participants'][0].update(token='secret'),
    lambda p:p['snapshot'].update(participants=[{}]*1001),
    lambda p:p['snapshot'].update(organizationLogo='data:text/html;base64,PHNjcmlwdD4='),
])
def test_rejects_mismatched_identity_unbounded_rows_and_unsafe_logo(change):
    body=deepcopy(draft_input());change(body)
    with pytest.raises(ValidationError):SaveDraft.model_validate(body)


def test_code_cannot_be_forged_from_draft_id():
    class Result:
        def fetchone(self):return {'secret':b'a'*32}
    class Conn:
        def execute(self,*args):return Result()
    conn=Conn();identity=uuid4();code=code_for(conn,identity)
    assert len(code)==76
    assert authorized(conn,code[:-1]+('A' if code[-1]!='A' else 'B')) is None
    assert authorized(conn,str(identity)) is None
    assert authorized(conn,'invalid') is None


def test_resume_mail_has_private_code_and_retention_but_no_roster():
    msg=draft_message({'responsible_email':'ana@example.org','snapshot':{'participants':[{'email':'private@example.org'}]}},'private-code')
    content=msg.get_content()
    assert '#draft=private-code' in content and '14 días' in content
    assert 'private@example.org' not in content
    assert 'no es una autorización válida' in content


def test_cross_origin_write_and_nonlocal_routes_fail_before_database(monkeypatch):
    app=FastAPI();app.include_router(router);client=TestClient(app)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    assert client.post('/intake/drafts',json=draft_input(),headers={'Origin':'https://other.example.org'}).status_code==403
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','production')
    assert client.get('/intake/drafts').status_code==404


def test_reference_token_is_authoritative_and_initial_check_never_exposes_snapshot(monkeypatch):
    from app import intake_drafts as drafts
    app=FastAPI();app.include_router(router);client=TestClient(app)
    monkeypatch.setenv('HOOKLIGHT_ENVIRONMENT','local')
    now=datetime.now(timezone.utc)
    row=dict(updated_at=now,expires_at=now+timedelta(days=14),version=1,snapshot={'participants':[{'email':'private@example.org'}]})
    seen=[]
    @contextmanager
    def connection():yield object()
    monkeypatch.setattr(drafts,'connection',connection)
    monkeypatch.setattr(drafts,'purge',lambda conn:0)
    def authorized(conn,code,**kwargs):
        seen.append(code);return row if code=='valid-signed-code' else None
    monkeypatch.setattr(drafts,'authorized',authorized)
    client.cookies.set(drafts.COOKIE,'other-cookie-code')
    checked=client.post('/intake/drafts/resume',json={'code':'valid-signed-code-1234'})
    assert checked.status_code==404 and 'snapshot' not in checked.json()
    # A forged UUID cannot accidentally authorize the unrelated cookie's draft.
    rejected=client.get('/intake/drafts?load=true',headers={'X-Hooklight-Draft-Code':str(uuid4())})
    assert rejected.json()=={'exists':False}
    metadata=client.get('/intake/drafts',headers={'X-Hooklight-Draft-Code':'valid-signed-code'})
    assert metadata.json()['exists'] is True and 'snapshot' not in metadata.json()
    loaded=client.get('/intake/drafts?load=true',headers={'X-Hooklight-Draft-Code':'valid-signed-code'})
    assert loaded.json()['snapshot']==row['snapshot']
    assert seen[-1]=='valid-signed-code'
