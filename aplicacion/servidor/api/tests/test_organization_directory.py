from dataclasses import replace
from uuid import uuid4
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import organization_directory as d
from app.auth import AuthPrincipal, issue_access_token
from app.auth_repository import Membership
from app.main import app
from app.operator_repository import OperatorRepositoryError

ADMIN=AuthPrincipal(str(uuid4()),'qa@example.org',None,None,'platform_admin',False)


@pytest.mark.parametrize('role',['campaign_manager','approver','analyst','member','partner_admin','partner_manager','partner_analyst'])
def test_nonadmin_commands_denied_before_database(role):
    with pytest.raises(OperatorRepositoryError) as error:
        d.admin(replace(ADMIN,role=role,organization_id=str(uuid4())))
    assert error.value.status_code==403


@pytest.mark.parametrize('changes',[{'token_kind':'technical'},{'organization_id':str(uuid4())}])
def test_bulk_needs_explicit_global_human(changes):
    with pytest.raises(OperatorRepositoryError):d.admin(replace(ADMIN,**changes))


@pytest.mark.parametrize('changes',[{'sort':'name; DROP TABLE organizations'},{'status':'purged'},{'classification':'admin'},{'active_campaigns':'maybe'},{'completed_campaigns':'maybe'},{'search':'x'*161}])
def test_invalid_filters_rejected(changes):
    with pytest.raises(ValidationError):d.Filters(**changes)


def test_explicit_selection_and_server_frozen_targets():
    identity=uuid4()
    for data in ({},{'ids':[identity,identity]},{'mode':'all','ids':[identity]},{'ids':[identity],'actor':'other'},
                 {'ids':[identity],'excluded_ids':[identity]},{'mode':'all','excluded_ids':[identity,identity]}):
        with pytest.raises(ValidationError):d.Selection(**data)
    assert d.Selection(mode='all',filters={'search':'Synthetic'}).filters.search=='Synthetic'
    assert d.Selection(mode='all',excluded_ids=[identity]).excluded_ids==[identity]


def test_preview_signature_is_bound_to_actor_and_cannot_be_edited():
    payload={'version':1,'actor':ADMIN.user_id,'action':'archive','expires':0,'targets':[]}
    token=d._sign(payload)
    assert d._verify(token,ADMIN)==payload
    for value,actor in [(token+'x',ADMIN),(token,replace(ADMIN,user_id=str(uuid4()))),('bad',ADMIN)]:
        with pytest.raises(OperatorRepositoryError):d._verify(value,actor)


def test_preview_blocks_archive_with_attention_but_allows_restoring_an_archived_organization():
    row={'archived':False,'deleted_at':None}
    assert d.blockers(row,'archive',{'attention':True,'dependencies':{}})
    assert not d.blockers({'archived':True,'deleted_at':None},'restore',{'attention':True,'dependencies':{'campaigns':1}})


def test_missing_auth_and_invalid_payload_never_reach_repository(monkeypatch):
    client=TestClient(app)
    assert client.get('/v1/operator/organization-directory').status_code==401
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)}
    monkeypatch.setattr(d,'directory',lambda *_:pytest.fail('invalid query reached DB'))
    for query in ['limit=0','limit=101','offset=-1','sort=unknown','status=purged','status=trash','active_campaigns=maybe','completed_campaigns=maybe']:
        assert client.get('/v1/operator/organization-directory?'+query,headers=headers).status_code==422
    assert client.post('/v1/operator/organization-directory/preview',headers=headers,json={'action':'archive','selection':{'ids':[]}}).status_code==422
    for action in ('trash','purge'):
        retired=client.post('/v1/operator/organization-directory/preview',headers=headers,json={'action':action,'selection':{'ids':[str(uuid4())]}})
        assert retired.status_code==422 and 'Esta acción se retiró' in retired.json()['detail'][0]['msg']
    assert client.post('/v1/operator/organization-directory/execute',headers=headers,json={'preview_token':'x'*30,'idempotency_key':str(uuid4()),'reason':'Synthetic reason','confirmation':'SEND'}).status_code==422


def test_read_response_preserves_server_counts(monkeypatch):
    expected={'total':73,'matched_total':38,'items':[],'limit':25,'offset':0}
    monkeypatch.setattr(d,'directory',lambda *args:expected)
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    response=TestClient(app).get('/v1/operator/organization-directory?search=Synthetic',headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)})
    assert response.status_code==200 and response.json()==expected


@pytest.mark.parametrize('sort',['name_desc','campaigns_desc','campaigns_asc','recipients_asc','recipients_desc'])
@pytest.mark.parametrize('completed',['all','yes','no'])
def test_new_orders_and_completed_filter_reach_scoped_directory(monkeypatch,sort,completed):
    captured=[]
    def read(principal,options,limit,offset):
        captured.append((principal,options,limit,offset))
        return {'items':[],'matched_total':0,'total':0}
    monkeypatch.setattr(d,'directory',read)
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    response=TestClient(app).get('/v1/operator/organization-directory',params={'sort':sort,'completed_campaigns':completed,'limit':6,'offset':6},headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)})
    assert response.status_code==200
    principal,options,limit,offset=captured[0]
    assert principal.user_id==ADMIN.user_id and options.sort==sort and options.completed_campaigns==completed
    assert (limit,offset)==(6,6)
    assert d.Selection(mode='all',filters=options).filters.completed_campaigns==completed


def test_multiselect_query_and_selection_keep_every_value(monkeypatch):
    seen=[]
    monkeypatch.setattr(d,'directory',lambda principal,options,*args: seen.append(options) or {'items':[]})
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    query=[('campaign_states','running'),('campaign_states','scheduled'),('campaign_states','none'),('industries','Educación'),('industries','Salud'),('statuses','current'),('statuses','archived'),('needs_attention','true')]
    response=TestClient(app).get('/v1/operator/organization-directory',params=query,headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)})
    assert response.status_code==200
    assert seen[0].campaign_states==['running','scheduled','none'] and seen[0].industries==['Educación','Salud']
    assert seen[0].statuses==['current','archived'] and seen[0].needs_attention
    assert d.Selection(mode='all',filters=seen[0]).filters==seen[0]


def test_attention_uses_all_authorized_pending_pages_not_campaign_status(monkeypatch):
    a,b=str(uuid4()),str(uuid4())
    calls=[]
    def queue(principal,**kwargs):
        calls.append((principal,kwargs))
        return {'items':[{'organization_id':a},{'organization_id':None}], 'next_cursor':'page2'} if not kwargs['cursor'] else {'items':[{'organization_id':a},{'organization_id':b}],'next_cursor':None}
    monkeypatch.setattr(d,'read_pending',queue)
    assert d.filter_parameters(ADMIN,d.Filters())['attention_ids']==[] and not calls
    params=d.filter_parameters(ADMIN,d.Filters(needs_attention=True))
    assert params['attention_ids']==sorted([a,b]) and len(calls)==2
    assert all(actor==ADMIN and args['scope']=='global' and args['include_tests'] for actor,args in calls)
    manager=replace(ADMIN,role='campaign_manager',organization_id=a)
    calls.clear();d.filter_parameters(manager,d.Filters(needs_attention=True))
    assert all(args['scope']=='organization' for _,args in calls)


@pytest.mark.parametrize('query',['campaign_states=unknown','statuses=unknown','classifications=unknown','needs_attention=maybe','industries='+('x'*241),'statuses=current&statuses=current&statuses=current&statuses=current'])
def test_multiselect_validation_fails_before_reads(monkeypatch,query):
    monkeypatch.setattr(d,'directory',lambda *_:pytest.fail('invalid selection reached DB'))
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    assert TestClient(app).get('/v1/operator/organization-directory?'+query,headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)}).status_code==422


def test_default_state_lists_available_organizations(monkeypatch):
    seen=[]
    monkeypatch.setattr(d,'directory',lambda principal,options,*args:seen.append(options) or {'items':[]})
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    response=TestClient(app).get('/v1/operator/organization-directory',headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)})
    assert response.status_code==200 and seen[0].status=='current' and seen[0].statuses==[]


@pytest.mark.parametrize('stage',list(d.CAMPAIGN_STAGES))
def test_campaign_stage_endpoint_preserves_authorized_scope_and_pagination(monkeypatch,stage):
    identity=uuid4();seen=[]
    monkeypatch.setattr(d,'organization_campaigns',lambda *args:seen.append(args) or {'items':[],'total':0})
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    response=TestClient(app).get(f'/v1/operator/organization-directory/{identity}/campaigns',params={'stage':stage,'limit':5,'offset':10},headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)})
    assert response.status_code==200
    assert seen[0][0].user_id==ADMIN.user_id and seen[0][1:]==(identity,stage,5,10)


@pytest.mark.parametrize('query',['stage=unknown','stage=running&limit=51','stage=running&offset=-1','limit=5'])
def test_campaign_stage_invalid_query_denied_before_read(monkeypatch,query):
    monkeypatch.setattr(d,'organization_campaigns',lambda *_:pytest.fail('invalid query reached database'))
    member=Membership(ADMIN.user_id,ADMIN.email,None,None,ADMIN.role,False)
    headers={'Authorization':'Bearer '+issue_access_token(member,lifetime=300)}
    path=f'/v1/operator/organization-directory/{uuid4()}/campaigns?{query}'
    assert TestClient(app).get(path).status_code==401
    assert TestClient(app).get(path,headers=headers).status_code==422


def test_campaign_popup_cannot_cross_organization_context(monkeypatch):
    manager=replace(ADMIN,role='campaign_manager',organization_id=str(uuid4()))
    monkeypatch.setattr(d,'read_cursor',lambda *_:pytest.fail('cross-organization read reached database'))
    with pytest.raises(OperatorRepositoryError) as error:
        d.organization_campaigns(manager,uuid4(),'running')
    assert error.value.status_code==404
