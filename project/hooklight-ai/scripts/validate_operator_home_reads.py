"""Exercise pending SQL using SELECT-only synthetic CTEs, never real domain rows.

Run in the API environment with HOOKLIGHT_DATABASE_URL. No DDL, fixture inserts,
migrations, providers or business commands. Authorization regression is covered
separately by tests/test_canonical_reads.py.
"""
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row
from app.auth import AuthPrincipal
from app import canonical_reads as reads
from app.operator_repository import OperatorRepositoryError

ORG='11111111-1111-4111-8111-111111111111'
EMAIL='22222222-2222-4222-8222-222222222222'
REV='33333333-3333-4333-8333-333333333333'
INTAKE='44444444-4444-4444-8444-444444444444'
REQUEST='55555555-5555-4555-8555-555555555555'
ADMIN=AuthPrincipal('66666666-6666-4666-8666-666666666666',
    'synthetic@example.org',None,None,'platform_admin',False)


def run():
    schemas={
        'orgs':'id uuid,name text,classification text,archived boolean',
        'visible':'''kind text,id text,name text,organization_id uuid,organization_name text,
            campaign_id text,email_id uuid,revision_id uuid,state text,metadata jsonb,
            classification text,archived boolean,order_key text''',
        'campaigns':'id text,organization_id uuid,status text,is_active boolean,results_closed_at timestamptz,execution_mode text',
        'campaign_email_revisions':'id uuid,email_id uuid,number integer',
        'campaign_revision_reviews':'revision_id uuid,number integer,reviewed_at timestamptz',
        'live_test_runs':'organization_id uuid,campaign_id text,state text,armed_at timestamptz,reserved_at timestamptz,completed_at timestamptz',
        'intake_submissions':'id uuid,organization_id uuid,operator_review_status text,operator_reviewed_at timestamptz,created_at timestamptz',
        'institutional_requests':'id uuid,payload jsonb,organization_id uuid,state text,version integer,created_at timestamptz',
        'institutional_request_decisions':'request_id uuid,decision text,created_at timestamptz',
    }
    visible=lambda kind,id,name,campaign_id,**kw:dict(kind=kind,id=id,name=name,
        organization_id=ORG,organization_name='Synthetic',campaign_id=campaign_id,
        email_id=None,revision_id=None,state=None,metadata={},classification='operational',
        archived=False,order_key=name.lower(),**kw)
    revision=visible('revision',REV,'ZZZ revision','editorial')
    revision.update(email_id=EMAIL,revision_id=REV,metadata=dict(number=1,origin='offline',
        captured_at='2026-01-01T00:00:00Z',approval={'decision':'correction_requested'}))
    campaign=visible('campaign','attention','AAA campaign','attention')
    data={
        'orgs':[dict(id=ORG,name='Synthetic',classification='operational',archived=False)],
        'visible':[revision,campaign],
        'campaigns':[dict(id='editorial',organization_id=ORG,status='draft',is_active=False,execution_mode='local_safe')],
        'campaign_email_revisions':[dict(id=REV,email_id=EMAIL,number=1)],
        'campaign_revision_reviews':[dict(revision_id=REV,number=1,reviewed_at='2026-01-04T00:00:00Z')],
        'live_test_runs':[dict(organization_id=ORG,campaign_id='attention',state='failed_or_uncertain',
            armed_at='2026-01-01T00:00:00Z',reserved_at='2026-01-02T00:00:00Z',completed_at='2026-01-03T00:00:00Z')],
        'intake_submissions':[dict(id=INTAKE,organization_id=ORG,operator_review_status='pending',created_at='2026-01-02T00:00:00Z')],
        'institutional_requests':[dict(id=REQUEST,payload={'organization_name':'ZZZ incoming'},
            state='correction_requested',version=2,created_at='2026-01-01T00:00:00Z')],
        'institutional_request_decisions':[dict(request_id=REQUEST,decision='correction_requested',created_at='2026-01-02T00:00:00Z')],
    }
    catalog='WITH '+','.join(name+' AS (SELECT * FROM jsonb_to_recordset(%(fixture_'+name+')s::jsonb) AS t('+schema+'))' for name,schema in schemas.items())
    original_parameters=reads.parameters
    def parameters(*args,**kwargs):
        return dict(original_parameters(*args,**kwargs),**{'fixture_'+name:json.dumps(rows) for name,rows in data.items()})
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
        conn.read_only=True
        @contextmanager
        def cursor(*args,**kwargs):
            with conn.cursor() as cur:yield cur
        with patch.object(reads,'CATALOG',catalog),patch.object(reads,'parameters',parameters),patch.object(reads,'read_cursor',cursor):
            def pending(**kwargs):return reads.pending(ADMIN,scope='global',include_requests=True,**kwargs)
            result=pending(limit=100)
            assert [r['kind'] for r in result['items']]==['intake','request','campaign','revision']
            assert [r['waiting_since'][:10] for r in result['items']]==['2026-01-02','2026-01-02','2026-01-03','2026-01-04']
            assert result['items'][2]['state']=='failed_or_uncertain'
            assert result['items'][1]['organization_id'] is None
            checks=['mixed types ordered by actual pending-state date, independent of names/creation dates',
                'stable tie by kind/id; unlinked requests keep null tenant; attention keeps actual state']
            found=[];page=pending(limit=1)
            while True:
                found.extend(r['id'] for r in page['items'])
                if not page['next_cursor']:break
                page=pending(limit=1,cursor=page['next_cursor'])
            assert found==[r['id'] for r in result['items']]
            assert len(set(found))==4
            checks.append('keyset pagination preserves global age order without gaps or duplicates')
            assert pending(reason='editorial_review_pending')['total']==1
            assert pending(kind='intake')['total']==1
            scoped=reads.pending(replace(ADMIN,organization_id=ORG),scope='organization',include_requests=True)
            assert not any(r['kind']=='request' for r in scoped['items'])
            checks.append('existing reason/kind filters preserved; institutional union restricted to global admin')
            data['visible'][0]['metadata']['approval']=None
            assert pending()['items'][0]['waiting_since'][:10]=='2026-01-01'
            data['intake_submissions'][0].update(operator_review_status='correction_requested',operator_reviewed_at='2026-01-06T00:00:00Z')
            assert pending()['items'][-1]['kind']=='intake'
            for state,field,date in [('armed','armed_at','2026-01-01'),('reserved','reserved_at','2026-01-02')]:
                data['live_test_runs'][0]['state']=state
                assert pending(reason='live_test_attention')['items'][0]['waiting_since'][:10]==date
            checks.append('first review uses captured/received date; correction uses decision date; attention uses state-specific date')
            data['live_test_runs'][0]['reserved_at']=None
            try:pending()
            except OperatorRepositoryError as exc:assert exc.status_code==503
            else:raise AssertionError('missing historical date must not become a guessed order')
            checks.append('missing historical timestamp fails visibly instead of fabricating age')
    return {'status':'PASS','checks':checks,'domain_writes':0,'schema_changes':0}


if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False))
