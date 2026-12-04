"""Documented phishing evidence. Public facts never grant brand/send authority."""
import hashlib
import json
from datetime import date
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AwareDatetime, Field, field_validator, model_validator
from .domain_contracts import Contract, Digest, EmailRef

POLICY = 'hooklight.documented-phishing.v1'


def evidence_hash(value):
    data = value.model_dump(mode='json') if isinstance(value, Contract) else value
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


class ResearchSource(Contract):
    title: str = Field(min_length=1, max_length=300)
    publisher: str = Field(min_length=1, max_length=160)
    url: str = Field(max_length=2000)
    final_url: str = Field(max_length=2000)
    published_on: date | None = None
    retrieved_at: AwareDatetime
    content_sha256: Digest
    excerpt: str = Field(min_length=1, max_length=4000)

    @field_validator('url', 'final_url')
    @classmethod
    def publication_url(cls, value):
        parsed = urlsplit(value)
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.port not in {None, 443} or any(c in value for c in '\r\n\\')):
            raise ValueError('La fuente requiere una URL HTTPS pública sin credenciales.')
        return value


class VerifiedFeature(Contract):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,63}$')
    kind: Literal['scenario', 'subject', 'tone', 'structure', 'visual', 'cta', 'technique', 'warning']
    description: str = Field(min_length=1, max_length=800)
    source_index: int = Field(ge=0, strict=True)
    evidence: str = Field(min_length=1, max_length=1000)


class PhishingReference(Contract):
    policy_version: Literal['hooklight.documented-phishing.v1'] = POLICY
    reference_id: UUID
    brand_id: UUID
    documented_brand: str = Field(min_length=1, max_length=240)
    country: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=2000)
    attack_date: date | None = None
    verification: Literal['insufficient', 'documented', 'human_reviewed']
    reviewed_by: UUID | None = None
    reviewed_at: AwareDatetime | None = None
    visual_evidence: Literal['unavailable', 'described', 'capture_verified'] = 'unavailable'
    discarded_features: int = Field(default=0,ge=0,le=40,strict=True)
    analysis_method: Literal['llm_supported_extraction','curated_literal_extraction'] = 'llm_supported_extraction'
    sources: tuple[ResearchSource, ...] = Field(min_length=1, max_length=5)
    features: tuple[VerifiedFeature, ...] = Field(default=(), max_length=40)

    @model_validator(mode='after')
    def supported_features(self):
        keys = [f.key for f in self.features]
        if len(keys) != len(set(keys)):
            raise ValueError('Características duplicadas.')
        for feature in self.features:
            if feature.source_index >= len(self.sources):
                raise ValueError('Fuente inexistente para la característica.')
            if feature.evidence not in self.sources[feature.source_index].excerpt:
                raise ValueError('La característica no conserva respaldo literal.')
        if self.verification != 'insufficient':
            kinds = {f.kind for f in self.features}
            if not {'scenario', 'technique', 'warning'} <= kinds:
                raise ValueError('Evidencia insuficiente del escenario, técnica y señales.')
        if self.verification == 'human_reviewed' and (not self.reviewed_by or not self.reviewed_at):
            raise ValueError('Falta autor/fecha de revisión humana.')
        return self


class FeatureAdaptation(Contract):
    feature_key: str
    component: Literal['subject', 'opening', 'body', 'cta', 'layout', 'awareness', 'sender']
    action: Literal['recreated', 'neutralized', 'omitted']
    explanation: str = Field(min_length=1, max_length=800)
    rendered_excerpt: str | None = Field(default=None,max_length=800)


class RevisionResearchEvidence(EmailRef):
    policy_version: Literal['hooklight.documented-phishing.v1'] = POLICY
    revision_id: UUID
    artifact_id: UUID
    generation_mode: Literal['online', 'offline']
    basis: Literal['documented_case', 'generic_educational']
    brand_id: UUID | None = None
    brand_name: str | None = Field(default=None,max_length=240)
    reference_id: UUID | None = None
    reference_hash: Digest | None = None
    reference_snapshot: PhishingReference | None = None
    template_id: str = Field(min_length=1, max_length=80)
    template_version: int = Field(ge=1, strict=True)
    template_hash: Digest
    adaptations: tuple[FeatureAdaptation, ...] = Field(default=(), max_length=40)
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode='after')
    def exact_reference(self):
        if self.basis == 'generic_educational':
            if any(x is not None for x in (self.reference_id, self.reference_hash, self.reference_snapshot)) or self.adaptations:
                raise ValueError('Un escenario genérico no atribuye un caso.')
            return self
        ref = self.reference_snapshot
        if (self.generation_mode != 'online' or ref is None or ref.verification == 'insufficient'
                or (self.brand_id, self.reference_id, self.reference_hash) !=
                    (ref.brand_id, ref.reference_id, evidence_hash(ref))):
            raise ValueError('La referencia exacta documentada no coincide.')
        features = {f.key for f in ref.features}
        if any(a.feature_key not in features for a in self.adaptations):
            raise ValueError('Se atribuyó una característica desconocida.')
        if not any(a.action == 'recreated' for a in self.adaptations):
            raise ValueError('Citar una fuente no demuestra recreación.')
        return self
