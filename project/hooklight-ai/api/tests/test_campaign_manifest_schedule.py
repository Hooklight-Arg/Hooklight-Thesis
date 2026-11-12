from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.campaign_manifest_schedule import ManifestScheduleInput, ManifestScheduleConfirmInput, confirm_manifest_schedule
from app.campaign_scheduler import build_manifest_schedule, LOCAL_TIMEZONE
from app.domain_contracts import ExecutionSelection
from app.main import app
from app.operator_repository import OperatorRepositoryError
from test_domain_contracts import selected_item


ORG, USER, SELECTION = map(str, (uuid4(),uuid4(),uuid4()))
ROOT='/v1/operator/campaigns/a/schedule'
client=TestClient(app)


def headers(role='campaign_manager'):
    return {'Authorization':'Bearer '+issue_access_token(Membership(USER,'qa@example.com',ORG,'A',role,False))}


def body(**changes):
    return {'selection_id':SELECTION,'selection_version':2,'selection_hash':'a'*64,'expected_version':1,
        'allowed_start_date':'2026-10-07','allowed_end_date':'2026-10-15','randomization_seed':'unit',
        'preview_hash':'b'*64,'idempotency_key':str(uuid4()),**changes}


@pytest.mark.parametrize('changes',[{'selection_version':True},{'selection_version':1},{'expected_version':0},
    {'expected_version':True},{'selection_hash':'bad'},{'preview_hash':'bad'},{'selection_id':'bad'},
    {'allowed_start_date':'2026-10-20'},{'randomization_seed':''},{'timezone':'UTC'},
    {'activate':True},{'send':True},{'recipients':[]},{'email_ids':[]},{'revision_id':str(uuid4())},
    {'emails_per_participant':1},{'local_quick_demo':True},{'organization_id':ORG}])
def test_confirm_rejects_client_authority_and_mixed_legacy_requests(changes):
    with pytest.raises(ValidationError):ManifestScheduleConfirmInput(**body(**changes))


@pytest.mark.parametrize('role',['platform_admin','campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_roles_read_does_not_schedule(monkeypatch,role):
    monkeypatch.setattr('app.main.load_manifest_schedule',lambda *a,**kw:{})
    monkeypatch.setattr('app.main.preview_manifest_schedule',lambda *a:{})
    monkeypatch.setattr('app.main.confirm_manifest_schedule',lambda *a:{})
    internal=role in {'platform_admin','campaign_manager','approver'}
    manager=role in {'platform_admin','campaign_manager'}
    assert client.get(ROOT,headers=headers(role)).status_code==(200 if internal else 403)
    preview={k:v for k,v in body().items() if k not in {'preview_hash','idempotency_key'}}
    assert client.post(ROOT+'/preview',json=preview,headers=headers(role)).status_code==(200 if manager else 403)
    assert client.post(ROOT+'/confirm',json=body(),headers=headers(role)).status_code==(200 if manager else 403)


def test_jwt_revocation_and_repository_role(monkeypatch):
    assert client.get(ROOT).status_code==401
    monkeypatch.setattr('app.auth.resolve_session_membership',lambda _:None)
    assert client.post(ROOT+'/confirm',json=body(),headers=headers()).status_code==401
    with pytest.raises(OperatorRepositoryError) as error:
        confirm_manifest_schedule(AuthPrincipal(USER,'qa@example.com',ORG,'A','approver',False),'a',ManifestScheduleConfirmInput(**body()))
    assert error.value.status_code==403


def test_rollback_keeps_reads(monkeypatch):
    monkeypatch.setenv('HOOKLIGHT_MANIFEST_SCHEDULE_WRITES_ENABLED','false')
    with pytest.raises(OperatorRepositoryError) as error:
        confirm_manifest_schedule(AuthPrincipal(USER,'qa@example.com',ORG,'A','campaign_manager',False),'a',ManifestScheduleConfirmInput(**body()))
    assert error.value.status_code==404


@pytest.mark.parametrize('count',[1,50,100])
def test_selected_A_C_variable_sets_and_daily_order_only(count):
    a=selected_item(1,count=count); c=selected_item(3,count=1)
    manifest=ExecutionSelection(organization_id=a.revision.organization_id,campaign_id=a.revision.campaign_id,
        selection_id=UUID(int=400),version=2,items=(a,c))
    start=date(2026,10,7);end=start+timedelta(days=7)
    first=build_manifest_schedule(manifest,start,end,'unit')
    assert first==build_manifest_schedule(manifest,start,end,'unit')
    assert len(first)==count+1
    assert set(r['email_id'] for r in first)=={str(a.revision.email_id),str(c.revision.email_id)}
    assert all(r['status']=='planned' for r in first)
    assert len({(r['local_date'],datetime.fromisoformat(r['scheduled_at']).hour,datetime.fromisoformat(r['scheduled_at']).minute) for r in first})==len(first)
    repeated=[r for r in first if r['participant_id']==str(a.recipients.recipients[0].participant_id)]
    assert [r['sequence_number'] for r in repeated]==[1,2]
    assert repeated[0]['local_date']<repeated[1]['local_date']
    assert all(7<=datetime.fromisoformat(r['scheduled_at']).hour<23 and datetime.fromisoformat(r['scheduled_at']).utcoffset()==timedelta(hours=-3) for r in first)
    with pytest.raises(ValueError):build_manifest_schedule(manifest,start,start,'unit')


def test_preview_schema_excludes_mutation_keys():
    preview={k:v for k,v in body().items() if k not in {'preview_hash','idempotency_key'}}
    assert ManifestScheduleInput(**preview)
    with pytest.raises(ValidationError):ManifestScheduleInput(**body())


def test_wrong_new_request_cannot_fall_through_union(monkeypatch):
    monkeypatch.setattr('app.main.commit_operator_schedule',lambda *a:pytest.fail('invalid new request must not use legacy'))
    invalid=body();invalid.pop('preview_hash')
    assert client.post(ROOT+'/confirm',json=invalid,headers=headers()).status_code==422
