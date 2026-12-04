"""F3: seed content safety, diversity and declared measurement controls."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[3] / 'scripts' / 'defense_seed'))
from content_v2 import SCENARIOS, generate
from app.campaign_validator import validate_campaign
from app.educational_templates import validate_safe_email


ORG = dict(name='Empresa sintética de prueba',industry='Servicios',corporate_domain='empresa.example.com',known_brand_names=['Meta','Max'])
PERSON = dict(first_name='Ana',last_name='López',name='Ana López',email='ana@example.com',area='Operaciones',role='Analista')


@pytest.mark.parametrize('key',SCENARIOS)
def test_every_defense_scenario_passes_current_validation(key):
    content,meta,request=generate(dict(id='defensa-'+key,campaign_goal='Medición educativa'),ORG,PERSON)
    from app.models import GeneratedCampaign
    generated=GeneratedCampaign(**content.model_dump(exclude={'public_origin'}),scenario=meta['scenario'],
        risk_signals=meta['risk_signals'],ethical_notes=meta['ethical_notes'],generation_mode='offline_fallback')
    assert validate_campaign(generated,request).ok
    assert validate_safe_email(content.html_body)
    assert '{{TRACKING_LINK}}' in content.html_body
    assert '{{OPEN_PIXEL}}' in content.html_body
    assert 'Ana' in content.html_body
    assert content.sender_email=='no-reply@mg.hooklight.org'
    assert meta['research_generation']['basis']=='generic_educational'
    assert meta['synthetic'] is True
    assert meta['context_trace']['policy_version']=='hooklight.contextual-generation.v2'


def test_25_distinct_emails_and_comparable_clinic_difficulty():
    messages=[generate(dict(id='defensa-'+key,campaign_goal='Medición educativa'),ORG,PERSON)[0] for key in SCENARIOS]
    assert len(SCENARIOS)==25
    assert len({m.subject for m in messages})==25
    assert len({m.html_body for m in messages})==25
    assert SCENARIOS['clinica-baseline'][0]==SCENARIOS['clinica-mejora'][0]=='media'
    assert {v[0] for v in SCENARIOS.values()}=={'baja','media','alta'}


def test_seed_target_refuses_real_database_by_default():
    from upgrade_v2 import target_allowed
    assert target_allowed('postgresql:///hooklight_f3?user=f3&host=/var/run/postgresql')
    assert not target_allowed('postgresql://postgres/hooklight_app')
    assert not target_allowed('postgresql://localhost/hooklight_app')
    assert not target_allowed('postgresql:///hooklight_app?host=/var/run/postgresql')
    assert target_allowed('postgresql://f3@127.0.0.1:25483/hooklight_f3')
    assert not target_allowed('postgresql://f3@127.0.0.1:5432/hooklight_f3')
    assert not target_allowed('postgresql://f3@127.0.0.1:25483/hooklight_app')
    assert target_allowed('postgresql://postgres/hooklight_app',install=True)
