import pytest
from app.models import EmailAnalysisRequest
from app.email_evidence import unwrap_url, metadata_reasons
from app.risk_engine import CATEGORY_LIMITS, cap_categories, level_to_action


@pytest.mark.parametrize('level,action', [
    ('Bajo', 'No se detectaron señales de riesgo relevantes. Puede continuar con normalidad.'),
    ('Medio', 'Se detectaron algunas señales. Se recomienda verificar el remitente antes de abrir enlaces o adjuntos.'),
    ('Alto', 'Se recomienda no interactuar con este correo.'),
    ('Critico', 'Se recomienda no interactuar con este correo: no abra sus enlaces ni adjuntos y no responda.'),
])
def test_exact_guard_messages(level, action):
    assert level_to_action(level) == action


def test_unwrap_is_allowlisted_bounded_and_never_networked(monkeypatch):
    import socket
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: pytest.fail('Must not resolve any host'))
    target='https://example.test/info'
    assert unwrap_url('https://www.google.com/url?q=https%3A%2F%2Fexample.test%2Finfo')[0] == target
    assert unwrap_url('https://evil.test/?url=https%3A%2F%2Fexample.test%2Finfo')[0].startswith('https://evil.test/')
    assert unwrap_url('https://www.google.com/url?q=javascript:alert(1)')[1] == []
    from urllib.parse import quote
    for _ in range(8):
        target='https://www.google.com/url?q='+quote(target,safe='')
    assert len(unwrap_url(target)[1]) == 5


def test_alignment_is_not_authentication_and_never_cancels_attachment_risk():
    payload=EmailAnalysisRequest(sender='avisos@empresa.test',links=['https://portal.empresa.test/'],attachments=['factura.pdf.exe'])
    reasons=metadata_reasons(payload,payload.links,[])
    favorable=next(r for r in reasons if r.code=='sender_link_alignment')
    assert favorable.weight==0 and favorable.evidence['polarity']=='favorable'
    capped,totals=cap_categories(reasons)
    assert totals['attachments']>=50
    assert sum(r.weight for r in capped)>=50


def test_no_alignment_from_shared_suffix_or_attacker_controlled_subdomain():
    payload=EmailAnalysisRequest(sender='avisos@bank.co.uk',links=['https://evil.co.uk/','https://bank.co.uk.evil.test/'])
    assert not any(r.code=='sender_link_alignment' for r in metadata_reasons(payload,payload.links,[]))


def test_category_caps_make_duplicate_evidence_bounded():
    from app.models import RiskReason
    reasons=[RiskReason(code='link_text_mismatch',description='Synthetic',weight=55) for _ in range(20)]
    capped,totals=cap_categories(reasons)
    assert totals['destination']==CATEGORY_LIMITS['destination']
    assert sum(r.weight for r in capped)==70


def test_link_text_needs_a_visible_domain_not_an_arbitrary_cta():
    payload=EmailAnalysisRequest(link_details=[{'href':'https://evil.test/','text':'Consultar información'}])
    assert not any(r.code=='link_text_mismatch' for r in metadata_reasons(payload,['https://evil.test/'],[]))


def test_literal_redirector_url_is_not_misleading_text():
    url='https://www.google.com/url?q=https%3A%2F%2Fexample.test%2Finfo'
    payload=EmailAnalysisRequest(link_details=[{'href':url,'text':url}])
    assert not any(r.code=='link_text_mismatch' for r in metadata_reasons(payload,[url],[]))


@pytest.mark.parametrize('metadata', [
    {'reply_to':'reply@other.test'},
    {'link_details':[{'href':'https://other.test/','text':'https://empresa.test/'}]},
])
def test_fingerprint_preserves_legacy_inputs_and_distinguishes_new_evidence(monkeypatch, metadata):
    from app.email_evidence import fingerprint_metadata
    from app.verify_repository import content_hash
    monkeypatch.setenv('HOOKLIGHT_VERIFY_HASH_SECRET','p4-only-synthetic-fingerprint-secret-at-least-32-bytes')
    base=EmailAnalysisRequest(sender='sender@example.test',body='Synthetic message')
    legacy=content_hash(base.sender,base.subject,base.body)
    assert content_hash(base.sender,base.subject,base.body,*fingerprint_metadata(base))==legacy
    changed=EmailAnalysisRequest.model_validate({**base.model_dump(), **metadata})
    assert content_hash(changed.sender,changed.subject,changed.body,*fingerprint_metadata(changed))!=legacy


def test_subscription_verify_forwards_link_text_and_reply_to_without_database(monkeypatch):
    from types import SimpleNamespace
    from uuid import UUID
    from app import entitlements
    from app.models import VerifyConsultationRequest, VerifyQuotaResponse
    principal=SimpleNamespace(support=True)
    monkeypatch.setattr(entitlements,'require_authenticated_user',lambda value:principal)
    monkeypatch.setattr(entitlements,'require_product',lambda *args:None)
    monkeypatch.setattr(entitlements.workspace,'support_event',lambda *args:None)
    monkeypatch.setattr(entitlements,'subscription_verify_quota',lambda *args:VerifyQuotaResponse(plan='plus',remaining=None))
    monkeypatch.setattr('app.risk_signals.catalog',lambda:([],'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce',lambda result,payload:result)
    payload=VerifyConsultationRequest(consultation_type='email',sender='avisos@empresa.test',content='Mensaje sintético de prueba.',
        link_details=[{'href':'https://externo.test/','text':'https://empresa.test/'}],reply_to='respuestas@externo.test',voluntary_submission=True)
    result=entitlements.subscription_verify_consultation('Bearer synthetic',UUID('00000000-0000-4000-8000-000000000001'),payload)
    assert result.analysis.risk_score>=50
    assert {'link_text_mismatch','reply_to_mismatch'}<={r.code for r in result.analysis.reasons}
    assert result.analysis.risk_score==75
    assert result.analysis.suggested_action=='Se recomienda no interactuar con este correo: no abra sus enlaces ni adjuntos y no responda.'
    assert result.analysis.preventive_advice==[result.analysis.suggested_action]
