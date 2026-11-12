from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_recipients import RecipientSelectionInput, replace_email_recipients, selection_counts
from app.campaign_revisions import RevisionGenerateInput
from app.main import app
from app.operator_repository import OperatorRepositoryError

ORG, USER, EMAIL = map(str, (uuid4(), uuid4(), uuid4()))
PATH = '/v1/operator/campaigns/a/emails/'+EMAIL+'/recipients'
client = TestClient(app)


def headers(role='campaign_manager'):
    return {'Authorization':'Bearer '+issue_access_token(Membership(USER,'qa@example.com',ORG,'A',role,False))}


def body(**changes):
    return {'idempotency_key':str(uuid4()),'expected_version':1,'participant_ids':[str(uuid4())],**changes}


@pytest.mark.parametrize('changes',[
    {'participant_ids':[]}, {'participant_ids':['invalid']}, {'expected_version':True},
    {'expected_version':0}, {'basis':'group'}, {'basis':'all_authorized_snapshot'},
    {'organization_id':ORG}, {'role':'platform_admin'}, {'approved':True}, {'send':True},
])
def test_invalid_input(changes):
    with pytest.raises(ValidationError):
        RecipientSelectionInput(**body(**changes))


def test_duplicates_and_all_snapshot():
    pid = str(uuid4())
    with pytest.raises(ValidationError):
        RecipientSelectionInput(**body(participant_ids=[pid,pid]))
    assert RecipientSelectionInput(**body(basis='all_authorized_snapshot',participant_ids=[])).participant_ids == ()


@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_role_routes(monkeypatch,role):
    monkeypatch.setattr('app.main.load_email_recipients',lambda *args,**kw:{})
    monkeypatch.setattr('app.main.preview_email_recipients',lambda *args,**kw:{})
    monkeypatch.setattr('app.main.replace_email_recipients',lambda *args,**kw:{})
    internal = role in {'platform_admin','campaign_manager','approver'}
    assert client.get(PATH,headers=headers(role)).status_code == (200 if internal else 403)
    assert client.get(PATH+'/preview',headers=headers(role)).status_code == (200 if internal else 403)
    assert client.put(PATH,json=body(),headers=headers(role)).status_code == (200 if role in {'platform_admin','campaign_manager'} else 403)


def test_missing_revoked_auth_and_invalid_ids(monkeypatch):
    assert client.get(PATH).status_code == 401
    assert client.put(PATH,json=body(participant_ids=['invalid']),headers=headers()).status_code == 422
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda _:None)
    assert client.put(PATH,json=body(),headers=headers()).status_code == 401


def test_rollback_keeps_read_route(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_EMAIL_RECIPIENT_WRITES_ENABLED','false')
    actor = AuthPrincipal(USER,'qa@example.com',ORG,'A','campaign_manager',False)
    with pytest.raises(OperatorRepositoryError) as exc:
        replace_email_recipients(actor,'a',uuid4(),RecipientSelectionInput(**body()))
    assert exc.value.status_code == 404


def test_counts_do_not_infer_people_in_shared_mailbox():
    counts = selection_counts({'recipients':[
        {'address':'ana@example.com','recipient_type':'individual'},
        {'address':'mesa@example.com','recipient_type':'shared_mailbox'}]})
    assert counts == {'assigned_recipients':2,'unique_addresses':2,'shared_mailboxes':1,
                      'planned_deliveries_if_selected':2,'deliveries_created':0}


def test_generation_scope_reference_is_complete():
    with pytest.raises(ValidationError):
        RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,recipient_set_id=uuid4())
    value = RevisionGenerateInput(idempotency_key=uuid4(),expected_version=1,
        recipient_set_id=uuid4(),recipient_set_version=2,recipient_set_hash='a'*64)
    assert value.recipient_set_version == 2
