from datetime import datetime, timezone
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.research_contracts import PhishingReference, ResearchSource, VerifiedFeature, RevisionResearchEvidence, evidence_hash


def reference():
    source = ResearchSource(title='Campaña documentada', publisher='Investigador',
        url='https://example.org/research', final_url='https://example.org/research',
        retrieved_at=datetime.now(timezone.utc), content_sha256='a'*64,
        excerpt='Un correo tributario usa autoridad e invita a consultar un aviso. Verificar el remitente.')
    return PhishingReference(reference_id=uuid4(), brand_id=uuid4(), documented_brand='Marca sintética',
        country='Argentina', title='Aviso tributario', summary='Suplantación documentada.', verification='documented', sources=(source,),
        features=tuple(VerifiedFeature(key=kind,kind=kind,description=kind,source_index=0,evidence=evidence)
            for kind,evidence in [('scenario','correo tributario'),('technique','usa autoridad'),('warning','Verificar el remitente')]))


def test_dates_unknown_remain_null_and_hash_is_stable():
    ref=reference()
    assert ref.attack_date is None and ref.sources[0].published_on is None
    assert evidence_hash(ref)==evidence_hash(ref.model_dump(mode='json'))


@pytest.mark.parametrize('mutation', [
    lambda d: d.update(features=[]),
    lambda d: d['features'][0].update(source_index=4),
    lambda d: d['features'][0].update(evidence='Inventado'),
    lambda d: d.update(verification='human_reviewed'),
    lambda d: d['sources'][0].update(url='file:///etc/passwd'),
])
def test_unsupported_or_unreviewed_evidence_rejected(mutation):
    data=reference().model_dump(mode='json'); mutation(data)
    with pytest.raises(ValidationError):PhishingReference.model_validate(data)


def test_generic_cannot_attribute_a_case_and_offline_cannot_claim_recreation():
    ref=reference()
    values=dict(organization_id=uuid4(),campaign_id='synthetic',email_id=uuid4(),revision_id=uuid4(),artifact_id=uuid4(),
        generation_mode='offline',basis='generic_educational',template_id='local',template_version=1,template_hash='b'*64,reason='Sin investigación.')
    assert RevisionResearchEvidence(**values).reference_id is None
    with pytest.raises(ValidationError):RevisionResearchEvidence(**values,reference_id=ref.reference_id)
    with pytest.raises(ValidationError):RevisionResearchEvidence(**{**values,'basis':'documented_case'},brand_id=ref.brand_id,
        reference_id=ref.reference_id,reference_hash=evidence_hash(ref),reference_snapshot=ref,
        adaptations=[dict(feature_key='scenario',component='body',action='recreated',explanation='Adaptado')])


def test_citation_without_recreation_cannot_claim_documented_basis():
    ref=reference()
    with pytest.raises(ValidationError):RevisionResearchEvidence(organization_id=uuid4(),campaign_id='synthetic',email_id=uuid4(),
        revision_id=uuid4(),artifact_id=uuid4(),generation_mode='online',basis='documented_case',brand_id=ref.brand_id,
        reference_id=ref.reference_id,reference_hash=evidence_hash(ref),reference_snapshot=ref,
        template_id='notice',template_version=1,template_hash='b'*64,reason='Caso citado')


def test_generation_propagates_existing_catalog_fk_and_refuses_ambiguity():
    from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
    from app.research_repository import selected_catalog_brand
    brand=uuid4()
    request=CampaignGenerationRequest(organization=OrganizationContext(company_name='Institución sintética',industry='Educación',
        authorized_brand_names=['Marca sintética'],system_names=['Marca sintética'],preferred_brand_name='Marca sintética',
        declared_system_contexts=[{'name':'Marca sintética','brand_id':str(brand)}]),
        participant=ParticipantContext(first_name='Ana',email='ana@example.org'),campaign=CampaignContext())
    assert selected_catalog_brand(request)==brand
    request.organization.declared_system_contexts.append({'name':'Marca sintética','brand_id':str(uuid4())})
    assert selected_catalog_brand(request) is None
