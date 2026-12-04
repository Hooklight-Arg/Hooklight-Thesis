import pytest
import json
from pathlib import Path
from app.models import EmailAnalysisRequest, RiskReason
from app import risk_engine as engine

LABELED_CASES = json.loads((Path(__file__).parent.parent / 'fixtures/guard_p4_cases.json').read_text(encoding='utf-8'))
LABELED_CASES += json.loads((Path(__file__).parent.parent / 'fixtures/guard_p4_difficult_cases.json').read_text(encoding='utf-8'))
LABELED_CASES += json.loads((Path(__file__).parent.parent / 'fixtures/guard_p4_formal_marketing_cases.json').read_text(encoding='utf-8'))
CATALOG = json.loads((Path(__file__).parent.parent / 'fixtures/guard_p4_catalog.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case', LABELED_CASES, ids=lambda case: case['id']+'-'+case['scenario'])
def test_labeled_synthetic_email_corpus(monkeypatch, case):
    monkeypatch.setattr('app.risk_signals.catalog', lambda: (CATALOG, 'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce', lambda result, payload: result)
    result = engine.analyze_email_risk(EmailAnalysisRequest(**case['payload']))
    assert (result.risk_score >= 50) is (case['label'] == 'sospechoso')
    assert all(value <= result.category_limits[name] for name, value in result.category_scores.items())


@pytest.mark.parametrize('links', [
    ['mailto:a@example.test', 'tel:+123', 'cid:image', '#section', 'javascript:void(0)', 'ftp://example.test/a'],
    ['http://[malformed', '', 'not a URL'],
])
def test_non_web_links_do_not_produce_risk(links):
    result = engine._rules_email_risk(EmailAnalysisRequest(links=links))
    assert result.risk_score == 0
    assert result.reasons == []


@pytest.mark.parametrize('code,links,weight,domains', [
    ('no_https', ['http://a.test/1', 'http://a.test/2', 'http://a.test/1'], 10, 1),
    ('no_https', [f'http://d{i}.test/a' for i in range(50)], 15, 50),
    ('short_url', ['https://bit.ly/a', 'https://bit.ly/b', 'https://t.co/c'], 20, 2),
    ('ip_url', ['https://192.0.2.1/a', 'https://192.0.2.2/b', 'https://192.0.2.2/c'], 25, 2),
    ('ip_url', ['https://[2001:db8::1]/a'], 20, 1),
])
def test_link_signals_deduplicate_by_host_and_cap_weight(code, links, weight, domains):
    result = engine._rules_email_risk(EmailAnalysisRequest(links=links))
    reasons = [r for r in result.reasons if r.code == code]
    assert len(reasons) == 1
    assert reasons[0].weight == weight
    assert reasons[0].evidence['domain_count'] == domains
    assert reasons[0].evidence['link_count'] == len(set(links))


def test_website_link_count_alone_cannot_make_transactional_email_high_risk():
    result = engine._rules_email_risk(EmailAnalysisRequest(
        subject='Factura disponible', body='Gracias por su compra.',
        links=[f'http://d{i}.test/a' for i in range(30)]))
    assert result.risk_score == 20
    assert result.risk_level == 'Bajo'


def test_web_filter_is_shared_with_brand_checks(monkeypatch):
    seen = []
    monkeypatch.setattr('app.risk_signals.catalog', lambda: ([], 'available'))
    monkeypatch.setattr('app.risk_signals.brand_reasons', lambda payload, urls, brands: seen.extend(urls) or [])
    monkeypatch.setattr('app.analysis_reinforcement.reinforce', lambda result, payload: result)
    engine.analyze_email_risk(EmailAnalysisRequest(links=['mailto:someone@bit.ly', 'https://example.test/a']))
    assert seen == ['https://example.test/a']


@pytest.mark.parametrize('body,expected', [
    ('Haga clic e informe su token de acceso.', True),
    ('Ingrese al enlace y escriba su clave.', True),
    ('Nunca comparta su contraseña. Haga clic para consultar la guía.', False),
    ('No confirme su PIN mediante enlaces. Haga clic para consultar la guía.', False),
    ('Haga clic para consultar el aviso. Su factura incluye el CUIT informado.', False),
])
def test_credential_collection_needs_explicit_unnegated_request(body, expected):
    result = engine._rules_email_risk(EmailAnalysisRequest(body=body, links=['https://externo.test/qa']))
    assert any(reason.code == 'credential_action' for reason in result.reasons) is expected


@pytest.mark.parametrize('score,level', [(0, 'Bajo'), (25, 'Medio'), (50, 'Alto'), (75, 'Critico')])
def test_advice_follows_final_level_after_reinforcement(monkeypatch, score, level):
    monkeypatch.setattr('app.risk_signals.catalog', lambda: ([], 'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce', lambda result, payload: result.model_copy(update={
        'risk_score': score, 'risk_level': level, 'reasons': [
            RiskReason(code='urgent_language', description='QA', weight=15),
            RiskReason(code='sensitive_request', description='QA', weight=25)]}))
    result = engine.analyze_email_risk(EmailAnalysisRequest())
    assert result.suggested_action == engine.level_to_action(level)
    assert result.preventive_advice == [result.suggested_action]
    assert [r.weight for r in result.reasons] == [25, 15]


def test_verify_and_academy_keep_aggregated_signal_contract(monkeypatch):
    from uuid import UUID
    from app import verify_service, verify_repository
    from app.academy_service import build_personal_path
    from app.models import VerifyConsultationRequest

    monkeypatch.setenv('HOOKLIGHT_DATABASE_URL', 'postgresql://unused-qa-only')
    monkeypatch.setenv('HOOKLIGHT_VERIFY_HASH_SECRET', 'p4-test-only-privacy-secret-at-least-32-bytes')
    monkeypatch.setattr('app.risk_signals.catalog', lambda: ([], 'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce', lambda result, payload: result)
    captured = {}

    def save(**values):
        captured.update(values)
        return verify_repository.VerifyUsage('free', None, 1, None)

    monkeypatch.setattr(verify_service, 'save_verify_consultation', save)
    result = verify_service.create_verify_consultation(UUID('00000000-0000-4000-8000-000000000001'), VerifyConsultationRequest(
        consultation_type='email', content='Ingrese al enlace para confirmar su contraseña.',
        links=['http://bit.ly/a', 'http://bit.ly/b', 'mailto:qa@example.test'], voluntary_submission=True))
    reasons = {reason.code: reason for reason in result.analysis.reasons}
    assert reasons['short_url'].weight == 15
    assert reasons['short_url'].evidence['link_count'] == 2
    assert reasons['no_https'].weight == 10
    assert result.analysis.risk_level == 'Critico'
    assert result.analysis.suggested_action == engine.level_to_action('Critico')
    assert result.analysis.preventive_advice == [result.analysis.suggested_action]
    assert result.content_retained is False
    assert set(captured) == {'database_url', 'consultation_id', 'hashed_visitor', 'consultation_type', 'hashed_content', 'analysis'}
    path = build_personal_path({'verify': {'signal_codes': list(reasons), 'maximum_risk_score': result.analysis.risk_score}, 'progress': []})
    assert {'verificar-enlaces', 'proteger-datos'} <= {item.lesson_slug for item in path.recommendations}
