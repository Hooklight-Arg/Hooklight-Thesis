from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from app import campaign_directory as d
from app.auth import AuthPrincipal, require_operator_read_access
from app.main import app

ADMIN = AuthPrincipal('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','qa@example.org',None,None,'platform_admin',False)


def test_endpoint_validates_filters_and_requires_auth():
    client=TestClient(app)
    assert client.get('/v1/operator/campaign-directory').status_code==401
    app.dependency_overrides[require_operator_read_access]=lambda:ADMIN
    try:
        with patch.object(d,'directory',side_effect=AssertionError('invalid query reached database')):
            for query in ['sort=invalid','states=unknown','states=running&states=draft&states=approved&states=scheduled&states=completed&states=cancelled&states=running','organization_id=invalid','offset=-1','limit=101','search='+'x'*161]:
                assert client.get('/v1/operator/campaign-directory?'+query).status_code==422
    finally: app.dependency_overrides.clear()


def fixture_rows():
    at=datetime(2026,10,15,tzinfo=timezone.utc)
    rows=[]
    for i,state in enumerate(['running','draft','approved','scheduled','completed','cancelled','running']):
        rows.append(dict(id=str(i),name='Campaña '+str(i),state=state,organization_id='owner-'+str(i%2),organization_name='Org '+str(i%2),industry='Salud',created_at=at,start_date=at,started_at=None,completed_at=at,results_closed_at=None,deactivated_at=None))
    facts=[dict(id=str(i),participants=i+1,click_rate=25-i if state in ('running','completed') and i!=6 else None,open_rate=50 if state in ('running','completed') and i!=6 else None,first_sent=at if i==0 else None) for i,state in enumerate([r['state'] for r in rows])]
    return rows,facts


def run_directory(**options):
    rows,facts=fixture_rows()
    class Cursor:
        owner=None
        def execute(self,sql,params=None):
            if 'set_config' in sql: self.owner=params[0]
            elif sql==d.EVIDENCE:
                assert self.owner==params[0]
                self.value=[r for r in facts if rows[int(r['id'])]['organization_id']==self.owner]
            else: self.value=rows
        def fetchall(self):return self.value
    @contextmanager
    def cursor(principal,scope):
        assert principal==ADMIN and scope=='global'
        yield Cursor()
    with patch.object(d,'read_cursor',cursor):return d.directory(ADMIN,scope='global',**options)


def test_groups_filter_before_paging_and_nulls_last():
    result=run_directory(sort='clicks_asc',limit=2)
    assert [r['id'] for r in result['items']]==['0','6']
    assert result['stage_counts']=={'running':2,'preparation':3,'closed':2}
    assert run_directory(organization_id='owner-1')['matched_total']==3
    assert run_directory(search='salud',states=['scheduled'])['items'][0]['state']=='scheduled'
    assert not run_directory(search='absent')['items']
    assert [r['participants'] for r in run_directory(states=['draft','approved','scheduled'],sort='participants_desc')['items']]==[4,3,2]


def test_context_dates_unknown_results_and_aggregate_only_response():
    result=run_directory()
    by_id={r['id']:r for r in result['items']}
    assert by_id['0']['date_label']=='enviada'
    assert by_id['6']['date'] is None and by_id['6']['date_label']=='iniciada'
    assert by_id['3']['date_label']=='programada' and by_id['4']['date_label']=='finalizó'
    assert by_id['5']['date_label']=='creada'
    assert by_id['1']['click_rate'] is None and by_id['5']['click_rate'] is None
    assert not {'participant_id','recipient_key','email','first_sent','authorization_id'} & set(by_id['0'])
