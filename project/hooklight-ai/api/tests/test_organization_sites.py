"""Workplace ownership/SQL tested in validate_organization_sites.py; wire regressions here."""
from copy import deepcopy
import hashlib
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain_contracts import CONTRACT_VERSION,Recipient,SiteSnapshot,document_hash
from app.intake_drafts import Snapshot
from app.models import IntakeSubmissionRequest,IntakeSharedMailboxInput,InstitutionalParticipantRow
from app.campaign_generator import _request_from_row
from test_api import intake_request


def site(**changes):
    return dict(id=str(uuid4()),name='Casa central',country='Argentina',province='Mendoza',department='Capital',locality='Ciudad de Mendoza',**changes)


def test_single_site_defaults_every_kind_of_recipient():
    body=intake_request();body['sites']=[site()]
    del body['organization_province'];del body['organization_department']
    p=IntakeSubmissionRequest(**body)
    assert all(str(r.site_id)==body['sites'][0]['id'] for r in p.participants)
    assert p.organization_locality=='Ciudad de Mendoza'


def test_legacy_intake_retry_does_not_gain_new_wire_keys():
    wire=IntakeSubmissionRequest(**intake_request()).model_dump(mode='json')
    assert 'sites' not in wire and 'organization_locality' not in wire
    assert all('site_id' not in row for row in wire['participants'])


def test_multiple_sites_require_an_explicit_valid_reference():
    body=intake_request();other=site();other['name']='Sede sur';body['sites']=[site(),other]
    with pytest.raises(ValidationError,match='Elegí una sede'):IntakeSubmissionRequest(**body)
    body['participants'][0]['site_id']=str(uuid4())
    with pytest.raises(ValidationError,match='Elegí una sede'):IntakeSubmissionRequest(**body)
    for row in body['participants']:row['site_id']=other['id']
    assert IntakeSubmissionRequest(**body).participants[0].site_id


def test_sites_need_locality_and_distinct_names():
    body=intake_request();body['sites']=[site()];body['sites'][0]['locality']=' '
    with pytest.raises(ValidationError):IntakeSubmissionRequest(**body)
    body['sites']=[site(),site()]
    with pytest.raises(ValidationError,match='distintos'):IntakeSubmissionRequest(**body)


@pytest.mark.parametrize('count',[1,1000])
def test_mailbox_accepts_one_through_one_thousand(count):
    assert IntakeSharedMailboxInput(label='Equipo',email='shared@example.org',area='Soporte',estimated_users=count).estimated_users==count


@pytest.mark.parametrize('count',[0,1001])
def test_mailbox_rejects_outside_bounds(count):
    with pytest.raises(ValidationError):IntakeSharedMailboxInput(label='Equipo',email='shared@example.org',area='Soporte',estimated_users=count)


def test_historical_recipient_wire_and_hash_do_not_gain_new_keys():
    old={'participant_id':str(uuid4()),'address':'person@example.org','recipient_type':'individual','shared_mailbox_label':None}
    recipient=Recipient.model_validate(old)
    assert recipient.model_dump(mode='json')==old
    encoded=json.dumps({'contract':CONTRACT_VERSION,'kind':'recipient','value':old},sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
    assert document_hash('recipient',recipient)==hashlib.sha256(encoded).hexdigest()
    frozen=SiteSnapshot(**site());recipient=recipient.model_copy(update={'site':frozen})
    assert recipient.model_dump(mode='json')['site']['locality']=='Ciudad de Mendoza'


def test_partial_site_draft_survives_without_signing():
    original=Snapshot(version=2,fields={'multiple_sites':'yes'},sites=[{'id':str(uuid4()),'name':'Sede incompleta'}],multipleSites=True,
                      participants=[{'email':'person@example.org','site_id':str(uuid4())}])
    assert Snapshot.model_validate_json(original.model_dump_json())==original
    assert Snapshot(version=1,fields={},participants=[]).sites==[]


def test_generation_uses_workplace_country_and_locality_not_consent_address():
    row=InstitutionalParticipantRow(organization_name='Empresa',organization_industry='Servicios',email='person@example.org',first_name='Ana',
        province='DOMICILIO PERSONAL',department='DOMICILIO PERSONAL',site_country='Uruguay',site_province='Montevideo',
        site_department='Montevideo',site_locality='Pocitos',site_name='Oficina')
    request=_request_from_row(row)
    assert request.organization.country=='Uruguay'
    assert 'Pocitos' in request.participant.location
    assert 'DOMICILIO' not in request.participant.location


def test_grafana_visibility_and_workplace_only_geomap():
    from test_grafana_dashboard import builder
    single,multi=builder.build_organization_detail(False),builder.build_organization_detail(True)
    assert next(v for v in single['templating']['list'] if v['name']=='site')['hide']==2
    assert next(v for v in multi['templating']['list'] if v['name']=='site')['hide']==0
    assert not any(p['id']==200 for p in single['panels'])
    assert any(p['id']==200 for p in multi['panels'])
    for d in (single,multi):
        panels={p['id']:p for p in d['panels']}
        assert panels[201]['type']=='geomap'
        assert 'lat IS NULL' in panels[202]['targets'][0]['rawSql']
        assert 'events.country' not in panels[201]['targets'][0]['rawSql']
        assert 'p.department' not in panels[201]['targets'][0]['rawSql']
        assert {'site_country','site_province','department','locality'} <= {v['name'] for v in d['templating']['list']}
