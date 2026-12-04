import pytest
from app.email_language import requests_sensitive_data, has_action, has_urgency
from app.models import EmailAnalysisRequest
from app.risk_engine import analyze_email_risk


@pytest.mark.parametrize('text,expected',[
    ('Ingrese su contraseña.',True),('Confirme su PIN.',True),('Provide your security code.',True),
    ('Enter your password.',True),('La contraseña protege su cuenta.',False),('Credit card and PIN safety.',False),
    ('Never enter your password in an email.',False),('No confirme su PIN por correo.',False),
    ('Esta guía explica cómo proteger su contraseña.',False),('No necesitamos datos. Envíe su contraseña.',True),
])
def test_request_not_mention(text,expected):
    assert requests_sensitive_data(text) is expected


@pytest.mark.parametrize('text',['Verifique su acceso.','Confirme el aviso.','Acceda al portal.','Haga clic para continuar.'])
def test_formal_action(text):
    assert has_action(text)


@pytest.mark.parametrize('text',['Acceso pendiente','Su cuenta será restringida','Revisión de acceso','Permiso pendiente'])
def test_formal_urgency(text):
    assert has_urgency(text)


def test_no_catalog_can_still_detect_company_authority_claim(monkeypatch):
    monkeypatch.setattr('app.risk_signals.catalog',lambda:([],'available'))
    monkeypatch.setattr('app.analysis_reinforcement.reinforce',lambda result,payload:result)
    result=analyze_email_risk(EmailAnalysisRequest(sender='Soporte Cobalto Viajes <aviso@correo-ajeno.test>',
        body='Acceda al portal de revisión.',links=['https://externo.test/gestion']))
    assert 'uncatalogued_brand_claim' in {r.code for r in result.reasons}
    assert result.risk_score>=50


def test_tracking_prefix_never_trusts_an_arbitrary_domain():
    from app.mail_infrastructure import tracking_host, temporary_host
    assert tracking_host('em52.microsoft.com',['microsoft.com'])
    assert not tracking_host('click.microsoft.com.evil.test',['microsoft.com'])
    assert not tracking_host('click.sendgrid.net.evil.test',['microsoft.com'])
    assert not temporary_host('notngrok.io')
    assert not temporary_host('ngrok.io.evil.test')


def test_tracking_exception_requires_official_sender():
    from app.risk_signals import brand_reasons
    brand={'id':'test','canonical_name':'GitHub','official_website':'https://github.com','official_email':'','aliases':[]}
    def codes(sender):
        return {r.code for r in brand_reasons(EmailAnalysisRequest(sender=sender),['https://click.sendgrid.net/qa'],[brand])}
    assert 'brand_link_mismatch' not in codes('GitHub <news@github.com>')
    assert 'brand_link_mismatch' in codes('GitHub <news@evil.test>')
