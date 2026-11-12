import json
from uuid import uuid4
from app.research_reporting import public_learning,learning_section,checked_evidence
from app.research_contracts import RevisionResearchEvidence,evidence_hash
from test_research_contracts import reference
import pytest


def evidence():
    ref=reference()
    return RevisionResearchEvidence(organization_id=uuid4(),campaign_id='private-campaign',email_id=uuid4(),revision_id=uuid4(),artifact_id=uuid4(),
        generation_mode='online',basis='documented_case',brand_id=ref.brand_id,brand_name='Marca sintética',reference_id=ref.reference_id,
        reference_hash=evidence_hash(ref),reference_snapshot=ref,template_id='administrative',template_version=1,template_hash='b'*64,
        reason='Caso recreado',adaptations=[dict(feature_key='scenario',component='body',action='recreated',explanation='Adaptado',rendered_excerpt='private@example.org')])


def test_public_learning_excludes_tenant_recipient_and_personalized_fragment():
    item=evidence();learning=public_learning(item,{'risk_signals':['Comunicación inesperada'],'private':'secret'})
    text=json.dumps(learning)
    assert 'private@example.org' not in text and 'private-campaign' not in text and str(item.organization_id) not in text and 'secret' not in text
    assert learning['documented_brand']=='Marca sintética' and learning['features']


def test_owned_learning_renderer_escapes_source_data_and_never_executes_remote_content():
    learning=public_learning(evidence(),{'risk_signals':['<script>evil</script>']})
    learning['summary']='<img src="https://attacker.example">'
    html=learning_section(learning)
    assert '<script>' not in html and '<img' not in html and '<a ' not in html
    assert 'Fecha no publicada' in html and '&lt;script&gt;' in html


def test_changed_delivery_evidence_fails_closed():
    item=evidence();data=item.model_dump(mode='json');digest=evidence_hash(item)
    row={'document':data,'evidence_hash':digest,'metadata':{'research_evidence':data,'research_evidence_hash':digest}}
    assert checked_evidence(row)==item
    row['evidence_hash']='c'*64
    with pytest.raises(ValueError):checked_evidence(row)


def test_common_landing_uses_exact_delivery_context_and_discards_provider_html(monkeypatch):
    from app.local_tracking import safe_local_landing_html
    learning=public_learning(evidence(),{'risk_signals':['Comunicación inesperada']})
    seen=[]
    monkeypatch.setattr('app.research_reporting.load_delivery_learning',lambda did,cid:seen.append((did,cid)) or learning)
    did=uuid4();html=safe_local_landing_html('<script>UNTRUSTED_PROVIDER</script>','private-campaign',did)
    assert seen==[(did,'private-campaign')] and 'Basado en caso documentado' in html
    assert 'UNTRUSTED_PROVIDER' not in html and 'private-campaign' not in html and 'connect-src' in html
