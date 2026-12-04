"""Paraphrased public evidence, Argentina eligibility and copy detection.

V1 documents remain readable and byte-for-byte unchanged. New references never
retain source quotations, HTML or assets. Approval is an explicit human command.
"""
import hashlib
import re
import unicodedata
from datetime import date
from typing import Literal
from uuid import UUID
from pydantic import AwareDatetime, Field, model_validator, model_serializer
from .domain_contracts import Contract, Digest
from .research_contracts import ResearchSource, FeatureAdaptation, evidence_hash

POLICY = 'hooklight.documented-phishing.v2'
ARGENTINE = {'arca','afip','banco galicia','galicia','bbva','bbva argentina','mercado pago','edemsa','personal','movistar','movistar argentina'}
INTERNATIONAL = {'microsoft','microsoft 365','office 365','microsoft outlook','whatsapp','google','google workspace'}


def normalized(value):
    return ' '.join(re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKD', value.lower()).encode('ascii','ignore').decode()))


def fingerprints(text, size=8):
    words=normalized(text).split()
    return tuple(sorted({hashlib.sha256(' '.join(words[i:i+size]).encode()).hexdigest()
                         for i in range(max(0,len(words)-size+1))}))[:8192]


class PublicSource(Contract):
    title: str = Field(min_length=1,max_length=300)
    publisher: str = Field(min_length=1,max_length=160)
    url: str = Field(max_length=2000)
    final_url: str = Field(max_length=2000)
    published_on: date | None = None
    date_status: Literal['published','not_stated']
    retrieved_at: AwareDatetime | None = None
    content_sha256: Digest
    hash_basis: Literal['http_body_sha256','selected_publication_text_sha256','human_attestation_sha256'] = 'http_body_sha256'
    manual_verification: bool = False
    verified_by: UUID | None = None
    verified_at: AwareDatetime | None = None
    manual_reason: str | None = Field(default=None,max_length=2000)
    text_sha256: Digest | None = None
    paraphrase: str = Field(min_length=1,max_length=2000)
    locator: str = Field(min_length=1,max_length=300)
    text_fingerprints: tuple[Digest,...] = Field(default=(),max_length=8192)

    @model_serializer(mode='wrap')
    def stable_existing_evidence(self,handler):
        data=handler(self)
        if not self.manual_verification:
            for key in ('manual_verification','verified_by','verified_at','manual_reason'):
                data.pop(key,None)
        return data

    @model_validator(mode='after')
    def urls_and_date(self):
        ResearchSource.publication_url(self.url);ResearchSource.publication_url(self.final_url)
        if (self.published_on is None)!=(self.date_status=='not_stated'):
            raise ValueError('Estado de fecha incoherente.')
        if self.manual_verification:
            if not self.verified_by or not self.verified_at or len((self.manual_reason or '').strip())<10 or self.hash_basis!='human_attestation_sha256' or self.retrieved_at is not None:
                raise ValueError('La verificación manual requiere identidad, fecha y motivo; no declara una recuperación HTTP.')
        elif self.retrieved_at is None or self.hash_basis=='human_attestation_sha256':
            raise ValueError('La fuente recuperada requiere fecha de recuperación.')
        return self


class PatternFeature(Contract):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,63}$')
    kind: Literal['scenario','subject','pretext','urgency','sender','tone','structure','visual','cta','technique','warning']
    description: str = Field(min_length=1,max_length=800)
    source_index: int = Field(ge=0,strict=True)
    locator: str = Field(min_length=1,max_length=300)
    witness_sha256: Digest
    observation: Literal['observed','unknown','not_applicable'] = 'observed'


class CuratedReference(Contract):
    policy_version: Literal['hooklight.documented-phishing.v2'] = POLICY
    reference_id: UUID
    brand_id: UUID
    documented_brand: str = Field(min_length=1,max_length=240)
    country: str = Field(min_length=2,max_length=80)
    country_code: str = Field(pattern=r'^[A-Z]{2}$')
    channel: Literal['email','sms','whatsapp','web','mixed','unknown']
    case_type: Literal['documented_case','general_alert']
    title: str = Field(min_length=1,max_length=300)
    summary: str = Field(min_length=1,max_length=2000)
    attack_date: date | None = None
    verification: Literal['insufficient','documented','human_reviewed'] = 'documented'
    reviewed_by: UUID | None = None
    reviewed_at: AwareDatetime | None = None
    review_notes: str | None = Field(default=None,max_length=2000)
    supersedes: UUID | None = None
    case_fingerprint: Digest | None = None
    visual_evidence: Literal['unavailable','described','capture_verified'] = 'unavailable'
    analysis_method: Literal['curated_paraphrase','llm_supported_extraction']
    discarded_features: int = Field(default=0,ge=0,le=40)
    sources: tuple[PublicSource,...] = Field(min_length=1,max_length=5)
    features: tuple[PatternFeature,...] = Field(default=(),max_length=40)

    @model_validator(mode='after')
    def supported(self):
        stable=evidence_hash({'brand_id':str(self.brand_id),'brand':self.documented_brand,'country':self.country_code,'channel':self.channel,
            'sources':[{'url':s.final_url,'text_sha256':s.text_sha256 or s.content_sha256} for s in self.sources],
            'features':[f.model_dump(mode='json') for f in self.features]})
        if self.case_fingerprint is not None and self.case_fingerprint!=stable:raise ValueError('Huella estable incoherente.')
        object.__setattr__(self,'case_fingerprint',stable)
        if len({f.key for f in self.features})!=len(self.features):raise ValueError('Rasgos duplicados.')
        if any(f.source_index>=len(self.sources) for f in self.features):raise ValueError('Fuente inexistente.')
        if self.case_type=='documented_case' and self.verification!='insufficient':
            if not {'scenario','technique','warning'}<={f.kind for f in self.features if f.observation=='observed'}:
                raise ValueError('Falta respaldo de escenario, técnica o señal.')
        if self.verification=='human_reviewed' and not (self.reviewed_by and self.reviewed_at and self.review_notes is not None):
            raise ValueError('La revisión requiere persona, fecha y campo de observaciones (puede estar vacío).')
        if self.verification!='human_reviewed' and (self.reviewed_by or self.reviewed_at):
            raise ValueError('Una referencia pendiente no tiene aprobación.')
        for value in [self.summary,*[f.description for f in self.features],*[s.paraphrase for s in self.sources]]:
            if re.search(r'<[^>]+>|data:image|https?://|\b[^\s@]+@[^\s@]+\.[^\s@]+\b',value,re.I):
                raise ValueError('El almacén admite paráfrasis, no HTML, activos ni enlaces del ataque.')
        return self


def parse_reference(value):
    from .research_contracts import PhishingReference
    if isinstance(value,(CuratedReference,PhishingReference)):return value
    return (CuratedReference if value.get('policy_version')==POLICY else PhishingReference).model_validate(value)


def paraphrase_reference(reference,documents):
    """Literal witnesses exist only in memory; persistence receives their hashes."""
    sources=[]
    for source,document in zip(reference.sources,documents):
        sources.append(PublicSource(**source.model_dump(exclude={'excerpt'}),
            date_status='published' if source.published_on else 'not_stated',
            paraphrase=reference.summary,locator='article/main; normalized-text',
            text_sha256=hashlib.sha256(normalized(document['text']).encode()).hexdigest(),text_fingerprints=fingerprints(document['text'])))
    features=[]
    for f in reference.features:
        text=documents[f.source_index]['text'];offset=text.find(f.evidence)
        if offset<0:raise ValueError('Testigo no localizado.')
        if normalized(f.description)==normalized(f.evidence):raise ValueError('Se requiere paráfrasis, no una cita.')
        features.append(PatternFeature(**f.model_dump(exclude={'evidence'}),
            locator=f'normalized-text:{offset}:{offset+len(f.evidence)}',
            witness_sha256=hashlib.sha256(f.evidence.encode()).hexdigest()))
    country_code='AR' if normalized(reference.country) in {'argentina','ar'} else 'ZZ'
    return CuratedReference(**reference.model_dump(exclude={'sources','features','policy_version','analysis_method','verification','reviewed_by','reviewed_at'}),
        country_code=country_code,channel='email',case_type='documented_case',verification='documented',
        sources=tuple(sources),features=tuple(features),analysis_method='llm_supported_extraction')


def eligible(reference, brand_name, catalog_policy=None):
    if reference.verification!='human_reviewed':return False
    # Legacy evidence is historical only; it lacks v2 country/channel attestation.
    if not isinstance(reference,CuratedReference) or reference.case_type!='documented_case' or reference.channel!='email':return False
    name=normalized(brand_name)
    if catalog_policy is not None:
        return reference.country_code=='AR' or catalog_policy.get('international_pattern_allowed') is True
    if name in INTERNATIONAL:return True
    return reference.country_code=='AR'


def similarity(text,reference):
    supplied=set(fingerprints(text))
    originals={v for s in reference.sources for v in getattr(s,'text_fingerprints',())}
    matches=len(supplied & originals)
    return {'algorithm':'normalized-sha256-8gram-v1','matching_windows':matches,
            'checked_windows':len(supplied),'blocked':matches>0}


def validate_argentina(text):
    # Explicit jurisdiction and currency leaks. Brand names remain valid.
    foreign=r'\b(?:EUR|USD|MXN|COP|CLP|PEN|BRL|GBP|euros?|d[oó]lares?|SAT|SUNAT|DIAN|AEAT|NIF|NIE|IBAN|CLABE|RFC|RUC|CPF|CNPJ|PIX|SSN|DNI espa[nñ]ol|Agencia Tributaria|Hacienda|Seguridad Social de Espa[nñ]a|pesos mexicanos|pesos colombianos|soles peruanos)\b|[€£]'
    if re.search(foreign,text,re.I):raise ValueError('El correo debe usar exclusivamente contexto argentino y pesos $.')
    if re.search(r'\b(?:Madrid|Barcelona|Murcia|M[eé]xico|Colombia|Per[uú]|Espa[nñ]a|Estados Unidos|Chile|Brasil|Uruguay|Paraguay|Bolivia|Ecuador|Venezuela|Reino Unido)\b',text,re.I):
        raise ValueError('El cuerpo contiene contexto extranjero.')


def validate_generated_prose(text,*,authorized_facts=''):
    validate_argentina(text)
    dates=r'\b\d{1,2}\s+(?:de\s+)?(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b'
    for match in re.finditer(dates,text,re.I):
        if normalized(match[0]) not in normalized(authorized_facts):
            raise ValueError('No inventes fechas de calendario: omití el día y el mes si no constan en el contexto autorizado.')
    if re.search(r'credencial|contrase[nñ]a|clave\b|\btoken\b|\b2fa\b|\bCUIT\b|\bCBU\b|\bCVU\b|\bDNI\b|datos (?:personales|bancarios|financieros)|informaci[oó]n (?:personal|bancaria|financiera)|tarjeta (?:de cr[eé]dito|de d[eé]bito)|inici[aeá]\w* sesi[oó]n|autentic',text,re.I):
        raise ValueError('El cuerpo no puede mencionar ni pedir datos sensibles, credenciales o autenticación; sólo consultar una comunicación.')
    if re.search(r'\badjunt[oa]s?\b|\bdescarg\w*|\bred (?:corporativa|interna)\b|\binstal(?:ar|e|á)\b',text,re.I):
        raise ValueError('No se permiten adjuntos, descargas ni condiciones técnicas de acceso inventadas.')
    if re.search(r'phishing|simulaci[oó]n|caso documentado|correo sospechoso|remitente falsificado|enlace malicioso|se[nñ]ales de alerta',text,re.I):
        raise ValueError('El análisis educativo va fuera del correo, en su ficha de evidencia.')


class CuratedRevisionEvidence(Contract):
    policy_version: Literal['hooklight.documented-phishing.v2'] = POLICY
    organization_id: UUID
    campaign_id: str
    email_id: UUID
    revision_id: UUID
    artifact_id: UUID
    generation_mode: Literal['online','offline']
    basis: Literal['documented_case','generic_educational']
    brand_id: UUID | None = None
    brand_name: str | None = None
    reference_id: UUID | None = None
    reference_hash: Digest | None = None
    reference_snapshot: CuratedReference | None = None
    template_id: str
    template_version: int = Field(ge=1,strict=True)
    template_hash: Digest
    adaptations: tuple[FeatureAdaptation,...] = Field(default=(),max_length=40)
    reason: str
    target_country: Literal['AR'] = 'AR'
    language: Literal['es-AR'] = 'es-AR'
    composition_mode: Literal['original','verbatim'] = 'original'
    visual_identity: dict = Field(default_factory=dict)
    similarity_check: dict = Field(default_factory=dict)
    adapted_context: dict = Field(default_factory=dict)

    @model_validator(mode='after')
    def exact(self):
        ref=self.reference_snapshot
        if self.basis=='generic_educational':
            if ref or self.reference_id or self.reference_hash or self.adaptations:raise ValueError('Genérico con atribución.')
        else:
            if (self.generation_mode!='online' or ref is None or not eligible(ref,self.brand_name or '',self.adapted_context.get('brand_policy')) or
                (self.brand_id,self.reference_id,self.reference_hash)!=(ref.brand_id,ref.reference_id,evidence_hash(ref))):
                raise ValueError('El caso requiere revisión humana, marca, país y hash válidos.')
            keys={f.key for f in ref.features}
            if any(a.feature_key not in keys for a in self.adaptations):raise ValueError('Rasgo desconocido.')
            if not any(a.action=='recreated' and next(f for f in ref.features if f.key==a.feature_key).kind=='scenario' for a in self.adaptations):
                raise ValueError('Falta recrear el escenario.')
        return self


def parse_evidence(value):
    from .research_contracts import RevisionResearchEvidence
    if isinstance(value,Contract):value=value.model_dump(mode='json')
    return (CuratedRevisionEvidence if value.get('policy_version')==POLICY else RevisionResearchEvidence).model_validate(value)
