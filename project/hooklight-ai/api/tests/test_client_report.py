"""Approved HTML/Jinja2 -> real WeasyPrint PDF, synthetic aggregates only."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
import tinyhtml5

from app.client_report import (build_client_report_html, clean_segments, render_client_report_pdf,
    report_context, reaction_context, dimension_context, _blocked_url_fetcher, click_curve_context, report_logo, pct)
from app.final_report import (CampaignFinalReportData, _load_client_metrics, build_campaign_final_report_html,
                              build_campaign_final_report_pdf, client_report_summary)
from app.report_email_projection import project_email, load_sent_report_emails

NOW = datetime(2026, 10, 19, 12, tzinfo=timezone.utc)


def report(**changes):
    data = CampaignFinalReportData('synthetic-report', 'Synthetic', 'Empresa de prueba', NOW-timedelta(days=7),
        NOW-timedelta(days=4), NOW-timedelta(days=1), NOW, 10, 10, 10, 0, 8, 8, 6, 6)
    return replace(data, **changes)


def root(html):
    return tinyhtml5.parse(html, namespace_html_elements=False)


def text_of(html):
    return ' '.join(root(html).find('body').itertext())


@pytest.mark.parametrize('contact,brand,expected', [
    (None, None, 'hooklight@example.org'),
    ({'name': 'Partner Ejemplo', 'support_email': 'equipo@example.org'}, None, 'equipo@example.org'),
    (None, {'legal_name': 'Partner Ejemplo', 'support_email': 'equipo@example.org', 'logo': None}, 'equipo@example.org'),
])
def test_individual_report_request_contact(monkeypatch, contact, brand, expected):
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_CONTACT', 'hooklight@example.org')
    html = build_campaign_final_report_html(report(request_contact=contact), partner_brand=brand)
    block = next(node for node in root(html).iter('div') if node.get('id') == 'detalle-individual')
    assert 'qué personas, correos o áreas' in ' '.join(block.itertext())
    assert [node.get('href') for node in block.iter('a')] == ['mailto:' + expected]


def product_offer(html):
    # Match the semantic class token; padding classes may change independently.
    offers=[node for node in root(html).iter('section') if 'product-offer' in node.get('class','').split()]
    assert len(offers)==1
    return offers[0]


@pytest.mark.parametrize('value,expected', [(0,'0%'),(50,'50%'),(83.3333,'83,3%'),(60.04,'60%'),(60.15,'60,1%'),(100,'100%')])
def test_percentages_only_show_a_useful_decimal(value,expected):
    assert pct(value)==expected


@pytest.mark.parametrize('score, label', [(0,'bajo'),(25,'bajo'),(26,'medio'),(50,'medio'),(51,'alto'),(75,'alto'),(76,'crítico'),(100,'crítico')])
def test_score_bands_are_exact_and_never_replace_the_click_rate(score, label):
    summary = client_report_summary(report(hooklight_risk_score=score))
    context = report_context('Empresa', NOW, NOW, NOW, summary)
    assert context['risk']['value'] == score and context['risk']['name'] == label
    html = build_campaign_final_report_html(report(hooklight_risk_score=score))
    assert '60%' in text_of(html)
    assert root(html).find('.//div[@class="secondary-score score"]') is not None


@pytest.mark.parametrize('score', [None,-1,101,float('nan'),float('inf'),True,25.5])
def test_missing_or_invalid_score_is_omitted(score):
    assert root(build_campaign_final_report_html(report(hooklight_risk_score=score))).find('.//div[@class="secondary-score score"]') is None


def test_missing_data_has_no_mockup_numbers_or_external_benchmark():
    html = build_client_report_html('Empresa', NOW, NOW, NOW, {})
    text = text_of(html)
    for absent in ['Mockup v7','AUTH-2027-0048','Cooperativa Sintética de Avisos','KnowBe4','33%','48 acreditados','4 min','fuera de horario laboral']:
        assert absent not in text
    for id in ['reaccion','anexo-a','anexo-b']:
        assert root(html).find(f'.//*[@id="{id}"]') is None
    assert root(html).find('.//div[@class="hint"]') is None
    assert 'Sin una población acreditada' in text


def test_canonical_empty_population_never_falls_back_to_historical_rate():
    summary = client_report_summary(report(metrics={'total': {'accepted_deliveries':0, 'rates':[]}}))
    assert 'recipients' not in summary and 'click_percent' not in summary
    assert not report_context('Empresa',NOW,NOW,NOW,summary)['funnel']


@pytest.mark.parametrize('score, click_rate', [(72, 60), (10, 0), (None, 35)])
def test_external_benchmark_uses_click_percent_separately_from_internal_score(score, click_rate):
    summary = dict(hooklight_risk_score=score, click_percent=click_rate)
    context = report_context('Empresa', NOW, NOW, NOW, summary)
    assert context['external_benchmark']['percent'] == 33.1 and context['external_benchmark']['year'] == 2025
    doc = root(build_client_report_html('Empresa', NOW, NOW, NOW, summary))
    assert doc.find('.//*[@id="referencia-externa"]') is None
    summary_node = doc.find('.//*[@id="resumen"]')
    assert not any(e.find('div[@class="t"]').text == 'Tasa de click' for e in summary_node.findall('.//div[@class="kcard"]'))
    external = summary_node.find('.//*[@id="referencia-general"]')
    assert f'Tu medición {click_rate}%' in ' '.join(external.itertext())
    assert external.find('.//{*}svg') is not None and 'Contexto general previo a la capacitación de KnowBe4.' in ' '.join(external.itertext())
    summary_text = ' '.join(summary_node.itertext())
    assert 'KnowBe4 · 2025' in summary_text and '~4%' not in summary_text
    glossary_source = doc.find('.//*[@id="metodologia"]').find('.//*[@id="fuente-referencia-general"]')
    source_text = ''.join(glossary_source.find('dd').itertext())
    assert 'Referencia global de 33,1%' in source_text and 'no corresponde al rubro específico' in source_text
    assert '~4%' not in text_of(build_client_report_html('Empresa', NOW, NOW, NOW, summary))
    internal = doc.find('.//*[@id="escala-interna"]')
    assert (internal is not None) == (score is not None)
    if internal is not None:
        assert internal.find('.//div[@class="scale-zone current"]') is not None
        assert 'KnowBe4' not in ' '.join(internal.itertext())


def test_missing_click_rate_omits_external_reference_even_when_score_exists():
    doc = root(build_client_report_html('Empresa', NOW, NOW, NOW, dict(hooklight_risk_score=72)))
    assert doc.find('.//*[@id="escala-interna"]') is not None
    assert doc.find('.//*[@id="referencia-externa"]') is None
    assert doc.find('.//*[@id="referencia-general"]') is None
    assert doc.find('.//*[@id="fuente-referencia-general"]') is None


def test_diagnostic_priorities_and_recommendations_have_no_product_mapping():
    context = report_context('Empresa', NOW, NOW, NOW, {})
    assert context['main_recommendation'] == 'Recomendación principal: capacitar primero a los equipos más expuestos y volver a medir a las 6–8 semanas.'
    assert all(set(rec) == {'finding', 'title', 'action', 'decision', 'coordination', 'timing', 'evidence'} for rec in context['recommendations'])
    doc = root(build_campaign_final_report_html(report()))
    recommendations = doc.find('.//*[@id="recomendaciones"]')
    diagnostic = context['main_recommendation'] + ' '.join(recommendations.itertext())
    for commercial in ['Con Hooklight', 'Guard', 'Detector IA', 'Academy', 'Simulator']:
        assert commercial not in diagnostic
    assert recommendations.find('.//div[@class="how"]') is None
    assert 'Capacitar y volver a medir' in ' '.join(doc.find('.//*[@id="propuesta"]').itertext())


def test_canonical_cohort_drives_all_funnel_counts():
    rates = [dict(population='accepted',unit='unique_recipients',metric=metric,numerator=n,denominator=4,percent=n*25)
             for metric,n in [('opened_unique',3),('clicked_unique',2)]]
    data = report(metrics={'total':{'accepted_deliveries':16,'rates':rates}})
    context = report_context('Empresa',NOW,NOW,NOW,client_report_summary(data))
    assert [r['count'] for r in context['funnel']] == [4,3,2]
    assert [r['percent'] for r in context['funnel']] == [100,75,50]


def test_no_open_or_click_is_valid_zero_instead_of_missing():
    data=report(open_events=0,unique_openers=0,click_events=0,unique_clickers=0,hooklight_risk_score=10)
    context=report_context('Empresa',NOW,NOW,NOW,client_report_summary(data))
    assert [r['count'] for r in context['funnel']] == [10,0,0]
    assert context['reaction'] is None and context['click_percent']==0
    assert dimension_context({'total':{'events':{}}})[0]['counts'][-2:]==[0,0]
    assert build_campaign_final_report_pdf(data).startswith(b'%PDF')


@pytest.mark.parametrize('n',[0,1,4])
def test_reaction_enforces_five_clickers_even_if_an_inconsistent_status_says_available(n):
    reaction=dict(individual_clickers=n,median_open_to_click_seconds=120,first_hour_click_percent=60,
                  median_status='available',first_hour_status='available')
    assert reaction_context(reaction)==(None,'insufficient_sample')
    html=build_campaign_final_report_html(report(metrics={'reaction_time':reaction}))
    section=root(html).find('.//*[@id="reaccion"]')
    assert section is not None
    text=' '.join(section.itertext())
    assert 'Muestra insuficiente.' in text and 'al menos cinco personas' in text
    assert '60%' not in text and '2 minutos' not in text
    assert section.find('.//h3') is None


def test_reaction_with_missing_send_shows_only_accredited_median():
    reaction=dict(individual_clickers=5,median_open_to_click_seconds=0,first_hour_click_percent=None,
                  median_status='available',first_hour_status='insufficient_timestamps')
    context,status=reaction_context(reaction)
    assert status=='available' and context['median']=='0 s' and context['hour'] is None


def test_bounce_is_unique_and_keeps_its_denominator_explanation():
    summary=client_report_summary(report(unique_bounced_recipients=2,bounce_events=10))
    assert summary['unique_bounced']==2 and summary['bounce_percent']==20
    assert '10 destinatarios' in summary['bounce_basis']


def test_segments_show_n_exclude_empty_and_do_not_mark_tied_worst():
    segments=tuple(dict(label=l,sent_users=n,click_users=c) for l,n,c in
        [('Ventas',12,7),('Soporte',12,7),('Administración',10,0),('Sin informar',3,1),('N/A',5,0),('Vacío',0,0)])
    cleaned=clean_segments(segments)
    assert len(cleaned)==3 and not any(r['worst'] for r in cleaned)
    html=build_campaign_final_report_html(report(area_segments=segments,age_segments=segments))
    text=text_of(html)
    assert '58,3%' in text and '12 personas' in text and 'Por rango de edad' in text
    for absent in ['Sin informar','N/A','Vacío','banda etaria']:
        assert absent not in text
    assert root(html).find('.//span[@class="tag-worst"]') is None


@pytest.mark.parametrize('counts, expected', [([7, 6, 0], ['Grupo 0']), ([7, 7, 0], []), ([0, 0], []), ([7], [])])
def test_worst_requires_one_distinct_nonzero_maximum(counts, expected):
    rows = clean_segments([dict(label=f'Grupo {i}', sent_users=12, click_users=n) for i, n in enumerate(counts)])
    assert [r['label'] for r in rows if r['worst']] == expected


def test_indistinguishable_displayed_rates_are_not_a_clear_maximum():
    rows = clean_segments([dict(label='A', sent_users=100000, click_users=58001),
                           dict(label='B', sent_users=100000, click_users=58002)])
    assert not any(r['worst'] for r in rows)


def test_segment_badge_is_nonpunitive_and_only_marks_the_unique_highest_rate():
    areas = tuple(dict(label=label, sent_users=10, click_users=n)
                  for label, n in [('Ventas', 7), ('Administración', 7)])
    ages = tuple(dict(label=label, sent_users=10, click_users=n)
                 for label, n in [('26-35', 6), ('36-45', 2)])
    doc = root(build_campaign_final_report_html(report(area_segments=areas, age_segments=ages)))
    badges = doc.findall('.//span[@class="tag-worst"]')
    assert len(badges) == 1 and badges[0].text == 'más expuesto'
    marked = [e for e in doc.findall('.//div[@class="al"]') if e.find('span') is not None]
    assert len(marked) == 1 and marked[0].text == '26-35'
    assert 'peor' not in text_of(build_campaign_final_report_html(report(area_segments=areas, age_segments=ages)))


@pytest.mark.parametrize('seconds, expected', [(0, '0 s'), (30.4, '30 s'), (59, '59 s'), (59.6, '1 minuto'), (60, '1 minuto'), (61, '≈1 minuto'), (90, '1,5 minutos'), (91, '≈1,5 minutos'), (119.6, '2 minutos'), (120, '2 minutos'), (120.6, '≈2 minutos'), (180, '3 minutos')])
def test_reaction_seconds_are_rounded_for_client_readability(seconds, expected):
    reaction = dict(individual_clickers=5, median_open_to_click_seconds=seconds, median_status='available')
    assert reaction_context(reaction)[0]['median'] == expected


def test_segment_names_are_revealed_in_detail_and_recommendations_after_generic_summary():
    segments = tuple(dict(label=l, sent_users=12, click_users=c) for l, c in [('Ventas', 7), ('Administración', 6)])
    html = build_campaign_final_report_html(report(area_segments=segments))
    doc = root(html)
    priority = ' '.join(doc.find('.//*[@id="resumen"]').itertext())
    assert 'Ventas' not in priority and 'Administración' not in priority and 'Acciones prioritarias' not in priority
    text = ' '.join(doc.find('.//*[@id="recomendaciones"]').itertext())
    assert 'Capacitar primero a los segmentos más expuestos: Ventas.' in text
    assert len(doc.findall('.//div[@class="rec"]')) == 3


def test_continuity_starts_after_the_diagnosis_without_catalogue_or_future_features():
    html=build_campaign_final_report_html(report())
    text=text_of(html)
    assert 'Este informe ya establece el punto de partida.' in text
    assert 'Alcance, duración, modalidad y precio se confirman con la empresa' in text
    assert len(root(html).findall('.//div[@class="pack feat"]'))==1
    for absent in ['Hooklight Partner', 'Detector IA', 'Catálogo de servicios', 'En desarrollo', 'Simulación inicial']:
        assert absent not in text
    assert 'sin costo de diagnóstico' not in text


def test_jinja_autoescape_and_renderer_block_all_fetches():
    name='<img src="https://example.test/private" /> & Empresa'
    html=build_campaign_final_report_html(report(organization_name=name))
    doc=root(html)
    assert len(doc.findall('.//img')) == 1 and doc.find('.//script') is None
    assert name in text_of(html)
    for url in ['https://example.test/private','http://127.0.0.1:8010/','file:///etc/passwd','data:text/html,private']:
        with pytest.raises(ValueError):_blocked_url_fetcher(url)
    assert render_client_report_pdf(html).startswith(b'%PDF')


def test_aggregate_reader_is_tenant_scoped_and_not_an_average_of_scores():
    class Cursor:
        def execute(self,sql,scope):
            assert scope==('campaign','tenant') and 'organization_id=%s::uuid' in sql
            self.sql=sql
        def fetchone(self):
            assert 'SUM(sent_users)' in self.sql and 'AVG(' not in self.sql
            return (72,)
        def fetchall(self):return [('Ventas' if 'anonymized_area_metrics' in self.sql else '26-35',12,7)]
    score,areas,ages=_load_client_metrics(Cursor(),SimpleNamespace(organization_id='tenant'),'campaign')
    assert score==72 and areas[0]['sent_users']==12 and ages[0]['label']=='26-35'


def test_email_projection_uses_actual_text_marks_recorded_signals_and_removes_personal_data():
    content=dict(sender_name='Soporte',sender_email='soporte@portal.example',subject='Ana Privada: bloqueo urgente',
        html_body='<style>STYLE_PRIVATE</style><p>Hola Ana Privada, ana@example.org</p><p>Bloqueo urgente</p>'
        '<a href="https://portal.example/c/123?user=ana@example.org">Verificar</a><script>EVIL</script><img src="https://track.example/person"/>')
    mail=project_email(content,{'signal_codes':['urgent_language','sender_mismatch','masked_link']},['Ana','Privada','ana@example.org'],label='Correo 1 / Revisión 2')
    encoded=json.dumps(mail,ensure_ascii=False)
    for absent in ['Ana','Privada','ana@example.org','EVIL','STYLE_PRIVATE','user=','/c/123','track.example']:
        assert absent not in encoded
    assert mail['subject_mark'] and mail['sender_mark'] and any(run['mark'] for block in mail['blocks'] for run in block)
    assert 'portal.example' in encoded and 'Bloqueo urgente' in encoded
    assert 'urgent_language' not in encoded and 'sender_mismatch' not in encoded
    unmarked=project_email(content,{},['Ana','Privada','ana@example.org'],label='Correo 1')
    assert not unmarked['signals'] and not unmarked['subject_mark']


def test_only_sent_revision_with_matching_execution_and_artifact_evidence_is_exported(monkeypatch):
    from app.domain_contracts import Artifact,document_hash
    from app.campaign_manifest_schedule import schedule_hash
    artifact=Artifact(artifact_id=uuid4(),recipient=dict(participant_id=uuid4(),address='ana@example.org'),
        content=dict(subject='Hola Ana',sender_name='Soporte',sender_email='soporte@portal.example',html_body='<p>Hola Ana</p>',landing_html='<p>Educación</p>',public_origin='https://portal.example'))
    payload={'content':artifact.content.model_dump(mode='json')}
    row=dict(email_id=str(uuid4()),revision_number=2,artifact=artifact.model_dump(mode='json'),content_hash=document_hash('artifact',artifact),
             payload=payload,payload_hash=schedule_hash('execution_payload',payload),metadata={})
    def rows(cursor,sql,scope):
        if 'FROM participants' in sql:return [dict(name='Ana',first_name='Ana',last_name='Privada',email='ana@example.org')]
        assert "d.status='sent'" in sql and "u.state='sent'" in sql and 'd.revision_id' in sql
        assert scope==('campaign','tenant')
        return [row]
    monkeypatch.setattr('app.campaign_metrics._rows',rows)
    actor=SimpleNamespace(organization_id='tenant')
    result=load_sent_report_emails(None,actor,'campaign')
    assert len(result)==1 and result[0]['label']=='Ejemplo del correo enviado'
    assert 'Ana' not in json.dumps(result)
    row['payload_hash']='0'*64
    assert load_sent_report_emails(None,actor,'campaign')==()


def test_pdf_keeps_client_sections_and_omits_technical_annexes():
    from pypdf import PdfReader
    rates=[dict(population='accepted',unit='unique_recipients',metric=m,numerator=n,denominator=10,percent=n*10)
           for m,n in [('opened_unique',8),('clicked_unique',6)]]
    metrics={'reaction_time':dict(individual_clickers=6,median_open_to_click_seconds=120,first_hour_click_percent=60,
        median_status='available',first_hour_status='available'),
        'total':{'accepted_deliveries':10,'rates':rates},'emails':[]}
    data=report(hooklight_risk_score=72,authorization_id='AUT-QA-LOCAL',retention_days=90,
        area_segments=tuple(dict(label=f'Área de prueba {i}',sent_users=10,click_users=i%8) for i in range(25)),metrics=metrics)
    reader=PdfReader(BytesIO(build_campaign_final_report_pdf(data)))
    text=' '.join(' '.join(p.extract_text().split()) for p in reader.pages)
    assert 'WeasyPrint' in reader.metadata.producer
    for expected in ['AUT-QA-LOCAL','72/100','Área de prueba 24','90 días','2 minutos']:
        assert expected.casefold() in text.casefold()
    assert 'Anexo A' not in text and 'Anexo B' not in text
    assert 'KnowBe4, 2025 Phishing by Industry Benchmarking Report' in text and '■' not in text
    assert all(len(p.extract_text())>100 for p in reader.pages)


def test_same_endpoint_reports_a_missing_pdf_engine_without_changing_access(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.final_report import FinalReportError
    from test_api import auth_headers
    monkeypatch.setattr('app.main.load_campaign_final_report',lambda *_:report())
    def unavailable(_):
        raise FinalReportError('Motor PDF no disponible',status_code=503)
    monkeypatch.setattr('app.main.build_campaign_final_report_pdf',unavailable)
    client=TestClient(app)
    response=client.post('/v1/campaigns/synthetic-report/final-report',headers=auth_headers(role='campaign_manager'))
    assert response.status_code==503 and response.json()['detail']=='Motor PDF no disponible'


@pytest.mark.parametrize('days',[None,30,90])
def test_retention_comes_from_exact_authorization_not_from_mockup(days):
    context=report_context('Empresa',NOW,NOW,NOW,{'retention_days':days})
    if days is None:
        assert 'autorización institucional' in context['retention'] and '90 días' not in context['retention']
    else:
        assert f'{days} días' in context['retention']


def test_documented_case_has_one_assurance_by_the_email_without_exporting_annex_evidence():
    from pypdf import PdfReader
    ref=dict(basis='documented_case',revision_number=2,email_name='PRIVATE-RECIPIENT-NAME',
        title='Caso documentado de prueba',summary='Resumen de validación',brand='Portal',documented_brand='Marca de prueba',
        country='Argentina',verification='documented',features=[{'description':'Urgencia registrada'}],
        neutralized_features=[{'description':'Pedido de credenciales','explanation':'Sustituido por una página educativa'}],
        risk_signals=['Enlace simulado'],sources=[dict(publisher='Fuente de prueba',title='Publicación de QA',
            published_on='2026-10-19',url='https://example.invalid/qa')],reference_hash='a'*64,evidence_hash='b'*64,
        neutralization='Sin captura de credenciales reales.')
    mail=project_email(dict(sender_name='Soporte',sender_email='soporte@portal.example',
        subject='Aviso de prueba',html_body='<p>Verificá este aviso.</p>'),{},[],label='Ejemplo del correo enviado')
    data=report(sent_emails=(mail,),metrics={'research_references':[ref],
        'emails':[dict(name='PRIVATE-EMAIL-LABEL',metrics={},revisions=[dict(number=42,metrics={})])]})
    html=build_campaign_final_report_html(data)
    text=text_of(html)
    guarantee=('Los correos se basaron en casos de phishing reales documentados y se '
        'neutralizaron las partes peligrosas. Metodología y fuentes disponibles a pedido.')
    node=root(html).find('.//*[@id="detalle"]/p[@class="lead small-note educational-guarantee"]')
    assert node is not None and node.text==guarantee and text.count(guarantee)==1
    reader=PdfReader(BytesIO(build_campaign_final_report_pdf(data)))
    pdf_text=' '.join(' '.join(page.extract_text().split()) for page in reader.pages)
    assert pdf_text.count(guarantee)==1
    for value in ['Anexo A','Anexo B','anexo-a','anexo-b','Publicación de QA','https://example.invalid/qa',
                  'Urgencia registrada','Sustituido por una página educativa','a'*64,'b'*64,
                  'PRIVATE-RECIPIENT-NAME','PRIVATE-EMAIL-LABEL','Revisión 42']:
        assert value not in html and value not in pdf_text
    def outline_titles(items):
        return [title for item in items for title in (outline_titles(item) if isinstance(item,list) else [item.title])]
    assert not any('Anexo' in title for title in outline_titles(reader.outline))
    assert 'Cómo leer el informe y glosario' in pdf_text
    assert root(html).find('.//*[@id="metodologia"]//dl[@class="glossary"]') is not None


@pytest.mark.parametrize('references,expected', [
    ([], 'Metodología disponible a pedido.'),
    ([dict(basis='generic_educational',neutralization='Enlace educativo')],
        'Los correos utilizaron escenarios educativos genéricos y se neutralizaron las partes peligrosas. Metodología disponible a pedido.'),
    ([dict(basis='documented_case',neutralization='Enlace educativo')], 'Metodología disponible a pedido.'),
    ([dict(basis='documented_case',verification='documented',sources=[{'url':'https://example.invalid/source'}],neutralization='Enlace educativo'),
      dict(basis='generic_educational',neutralization='Enlace educativo')],
        'Los correos combinaron casos de phishing reales documentados con escenarios educativos genéricos y se neutralizaron las partes peligrosas. Metodología y fuentes disponibles a pedido.'),
    ([dict(basis='documented_case',verification='documented',sources=[{'url':'https://example.invalid/source'}])],
        'Metodología disponible a pedido.'),
])
def test_client_assurance_does_not_present_generic_or_missing_evidence_as_real_cases(references,expected):
    context=report_context('Empresa',NOW,NOW,NOW,{'research_references':references})
    assert context['educational_guarantee']==expected
    assert 'research' not in context and 'dimensions' not in context
    # With no accredited example, do not leave a detached assurance in the report.
    html=build_client_report_html('Empresa',NOW,NOW,NOW,{'research_references':references})
    assert root(html).find('.//p[@class="lead small-note educational-guarantee"]') is None


def test_printed_summary_keeps_impact_recommendation_charts_and_secondary_score_in_order():
    from weasyprint import HTML
    document=HTML(string=build_campaign_final_report_html(report(hooklight_risk_score=63)),url_fetcher=_blocked_url_fetcher).render()
    summary=document.pages[2]
    classes=['v-lead business-impact','main-recommendation','summary-charts','secondary-score score']
    boxes={}
    for box in summary._page_box.descendants():
        if box.element is not None and box.element.get('class') in classes and type(box).__name__ in {'BlockBox','FlexBox'}:
            boxes.setdefault(box.element.get('class'),box)
    assert len(boxes)==4
    for a,b in zip(classes,classes[1:]):
        assert boxes[b].position_y>=boxes[a].position_y+boxes[a].height


def test_print_flows_with_requested_product_glossary_pages_and_keeps_short_blocks_whole(monkeypatch):
    monkeypatch.delenv('HOOKLIGHT_AUTHORITY_CONTACT', raising=False)
    from weasyprint import HTML
    mail = project_email(dict(sender_name='Soporte', sender_email='soporte@portal.example',
        subject='Aviso de prueba', html_body='<p>Verificá este aviso antes del cierre.</p>'),
        {'risk_signals':['Urgencia en el mensaje']}, [], label='Correo 1 / Revisión 1')
    segments = tuple(dict(label=label, sent_users=5, click_users=n)
                     for label, n in [('Ventas', 4), ('Administración', 2)])
    data = report(hooklight_risk_score=72, area_segments=segments, sent_emails=(mail,),
        metrics={'reaction_time':dict(individual_clickers=6, median_open_to_click_seconds=120,
            first_hour_click_percent=60, median_status='available', first_hour_status='available')})
    html = build_campaign_final_report_html(data)
    offer = product_offer(html)
    assert [item.text for item in offer.findall('.//h3[@class="offer-name"]')] == ['Academy', 'Guard', 'Verify']
    assert offer.find('.//div[@class="offer-contact"]//a').get('href') == 'mailto:hooklightar@gmail.com'
    document = HTML(string=html, url_fetcher=_blocked_url_fetcher).render()
    # F2 requests standalone products before the glossary; other sections flow.
    assert len(document.pages) <= 9
    protected = {'score', 'scope', 'exec', 'rec', 'pack', 'prod', 'area', 'mail-coaching', 'mail', 'tstep',
                 'sec-head', 'chart-card', 'product-offer', 'glossary-section'}
    placements = {}
    explicit_starts = set()
    for page_index, page in enumerate(document.pages):
        boxes = list(page._page_box.children[0].descendants())
        assert any(getattr(box, 'text', '').strip() for box in boxes)
        for box in boxes:
            if box.element is None:
                continue
            if box.element.get('id') in {'productos', 'metodologia'}:
                assert box.style.get('break_before') == 'page'
                explicit_starts.add(box.element.get('id'))
            elif box.element.get('class') not in {'cover', 'toc pad', 'pad summary-page'}:
                assert box.style.get('break_before') not in {'page', 'always'}
            if box.element.get('class') not in {'cover', 'toc pad', 'pad summary-page'}:
                assert box.style.get('break_after') not in {'page', 'always'}
            if set(box.element.get('class', '').split()) & protected:
                placements.setdefault(box.element, set()).add(page_index)
    assert explicit_starts == {'productos', 'metodologia'}
    assert placements and all(len(pages) == 1 for pages in placements.values())


@pytest.mark.parametrize('configured,expected', [(None,'hooklightar@gmail.com'),
    ('','hooklightar@gmail.com'), (' contacto@hooklight.example ','contacto@hooklight.example')])
def test_product_offer_uses_authority_contact_configuration(monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv('HOOKLIGHT_AUTHORITY_CONTACT', raising=False)
    else:
        monkeypatch.setenv('HOOKLIGHT_AUTHORITY_CONTACT', configured)
    offer = product_offer(build_campaign_final_report_html(report()))
    contact = offer.find('.//div[@class="offer-contact"]')
    assert contact.find('.//a').get('href') == f'mailto:{expected}'
    assert expected in ''.join(contact.itertext())
    assert 'soporte@hooklight.org' not in ''.join(offer.itertext())


@pytest.mark.parametrize('partner_email', ['soporte.partner@example.com', None])
def test_partner_offer_contact_routes_only_to_the_partner(monkeypatch, partner_email):
    monkeypatch.setenv('HOOKLIGHT_PUBLIC_WEB_BASE_URL', 'https://hooklight.org')
    monkeypatch.setenv('HOOKLIGHT_AUTHORITY_CONTACT', 'hooklightar@gmail.com')
    brand = dict(legal_name='Partner de prueba', support_email=partner_email, logo=None)
    html = build_campaign_final_report_html(report(), partner_brand=brand)
    offer = root(html).find('.//section[@class="pad product-offer partner-product-offer"]')
    contact = offer.find('.//div[@class="offer-contact"]')
    assert 'Consultalo con Partner de prueba.' in ''.join(contact.itertext())
    assert 'Información:' in ''.join(contact.itertext())
    assert [a.get('href') for a in contact.findall('.//a')] == (
        ([f'mailto:{partner_email}'] if partner_email else []) + ['https://hooklight.org'])
    assert 'hooklightar@gmail.com' not in ''.join(offer.itertext())
    assert 'soporte@hooklight.org' not in ''.join(offer.itertext())
    assert 'directamente a Hooklight' not in ''.join(offer.itertext())


def test_cover_summary_navigation_and_contacts_in_real_pdf():
    from pypdf import PdfReader
    from weasyprint import HTML
    generated = datetime(2026, 10, 20, 1, 30, tzinfo=timezone.utc)
    data = report(generated_at=generated, authorization_id='AUT-PRESENTACION', hooklight_risk_score=72)
    html = build_campaign_final_report_html(data)
    doc = root(html)
    cover_text = ' '.join(doc.find('.//div[@class="cover"]').itertext())
    assert '19/10/2026' in cover_text and '22:30' not in cover_text and 'AUT-PRESENTACION' in cover_text
    assert 'Período autorizado' not in cover_text and 'Cierre de resultados' not in cover_text
    paper = doc.find('.//div[@class="paper"]')
    assert paper[1].get('id') == 'indice' and paper[2].get('id') == 'resumen'
    assert len(doc.findall('.//div[@class="kcard"]')) == 0
    assert ''.join(doc.find('.//*[@id="resumen"]').itertext()).count('60%') <= 2
    assert doc.find('.//*[@id="embudo"]/{*}svg') is not None
    for link in doc.findall('.//nav//a'):
        assert doc.find(f'.//*[@id="{link.get("href")[1:]}"]') is not None
    text = text_of(html)
    assert text.count('Risk Score') == 1 and 'roadmap' not in text.casefold()
    assert 'En resumen,' in ' '.join(doc.find('.//*[@id="recomendaciones"]').itertext())
    proposal = doc.find('.//*[@id="propuesta"]')
    assert [e.text for e in proposal.findall('.//div[@class="pname"]')] == ['Capacitar al equipo', 'Capacitar y volver a medir', 'Acompañamiento continuo']
    assert 'Etapa' not in ' '.join(proposal.itertext()) and 'Paso 2' not in text
    reader = PdfReader(BytesIO(build_campaign_final_report_pdf(data)))
    first = reader.pages[0].extract_text()
    assert 'Resumen ejecutivo' not in first and 'Lectura en clave' not in first
    assert 'FECHA DE EMISIÓN' in first and 'AUT-PRESENTACION' in first
    assert 'Índice del informe' in reader.pages[1].extract_text()
    assert 'resumen ejecutivo' in reader.pages[2].extract_text().casefold()
    assert 'Recomendación principal:' in reader.pages[2].extract_text()
    assert 'Página ' not in first
    assert all(f'Página {i}' in page.extract_text() for i,page in enumerate(reader.pages) if i > 0)
    assert all('Página 1' not in page.extract_text() for page in reader.pages[2:])
    assert doc.find('.//*[@id="resumen"]//span[@class="sec-num"]') is None
    assert doc.find('.//*[@id="alcance"]//span[@class="sec-num"]').text == '01'
    assert reader.outline and reader.outline[0].title == 'Índice del informe'
    annotations = [a.get_object() for p in reader.pages for a in p.get('/Annots', [])]
    assert any(a.get('/Dest') for a in annotations)
    uris = [a.get('/A', {}).get('/URI', '') for a in annotations]
    assert 'mailto:hooklightar@gmail.com' in uris and 'https://www.hooklight.org' in uris
    # The summary and its priority actions stay on the first content page.
    document = HTML(string=html, url_fetcher=_blocked_url_fetcher).render()
    placements = {i for i, page in enumerate(document.pages) for box in page._page_box.descendants()
                  if box.element is not None and box.element.get('id') == 'resumen'}
    assert placements == {2}


def test_long_segment_lists_start_under_the_heading_and_flow_by_row():
    from weasyprint import HTML
    segments = tuple(dict(label=f'Área {i}', sent_users=10, click_users=i % 8) for i in range(25))
    html = build_campaign_final_report_html(report(area_segments=segments))
    document = HTML(string=html, url_fetcher=_blocked_url_fetcher).render()
    detail_pages, rows = [], {}
    for i, page in enumerate(document.pages):
        for box in page._page_box.descendants():
            if box.element is None:
                continue
            if box.element.get('id') == 'detalle':
                detail_pages.append(i)
            if box.element.get('class') == 'area':
                rows.setdefault(box.element, set()).add(i)
    assert len(rows) == 25 and min(detail_pages) == min(min(pages) for pages in rows.values())
    assert all(len(pages) == 1 for pages in rows.values())


def test_missing_data_omits_charts_and_zero_failures_are_not_printed():
    doc=root(build_client_report_html('Empresa',None,None,None,{}))
    for name in ['click-donut','embudo','referencia-general','curva-clicks','evolucion','reaccion']:
        assert doc.find(f'.//*[@id="{name}"]') is None
    html=build_campaign_final_report_html(report())
    assert 'Rebote' not in text_of(html) and 'Correos que no llegaron' not in text_of(html)
    assert 'Correos que no llegaron' in text_of(build_campaign_final_report_html(report(unique_bounced_recipients=2)))


def test_donut_and_volume_do_not_mix_cohorts_or_call_shared_mailboxes_people():
    data=report(individual_recipient_count=10)
    context=report_context('Empresa',NOW,NOW,NOW,client_report_summary(data))
    assert context['donut']['clicks']==6 and context['donut']['total']==10 and context['volume']['sent']==10
    shared=report(shared_mailbox_count=1,individual_recipient_count=9)
    context=report_context('Empresa',NOW,NOW,NOW,client_report_summary(shared))
    assert context['donut'] is None and context['volume']['unit']=='destinatarios'
    mismatch=report(individual_recipient_count=10,metrics={'total':{'rates':[dict(population='accepted',unit='unique_recipients',metric='clicked_unique',numerator=2,denominator=4,percent=50)]}})
    context=report_context('Empresa',NOW,NOW,NOW,client_report_summary(mismatch))
    assert context['donut'] is None and context['volume']['rate'] is None and context['click_percent']==50


def test_only_owned_optimized_logo_is_allowed_to_load():
    from PIL import Image
    uri,data=report_logo()
    assert uri.startswith('data:image/png;base64,') and len(data)<150000
    logo=Image.open(BytesIO(data))
    assert logo.mode=='RGBA' and logo.getchannel('A').getextrema()[0]==0
    result=_blocked_url_fetcher(uri)
    assert result.headers.get_content_type()=='image/png'
    for other in [uri+'A','data:image/png;base64,b3RoZXI=','file:///tmp/private.png']:
        with pytest.raises(ValueError):_blocked_url_fetcher(other)


def test_curve_requires_five_complete_clickers_and_never_draws_a_future_trend():
    points=[dict(hours=h,cumulative=n,clickers=6) for h,n in [(0,0),(1,4),(2,6)]]
    assert click_curve_context(points)['total']==6
    for invalid in [[],points[:1],[{**p,'clickers':4} for p in points],points[::-1],points[:-1],
                    [points[0],{**points[1],'cumulative':7},points[-1]]]:
        assert click_curve_context(invalid) is None
    doc=root(build_campaign_final_report_html(report(click_timeline=tuple(points))))
    assert doc.find('.//*[@id="curva-clicks"]/{*}svg/{*}polyline') is not None
    future=doc.find('.//*[@id="evolucion"]')
    assert future is None
    next_step=doc.find('.//div[@class="next-measurement"]')
    assert next_step.find('.//{*}svg') is None
    assert 'alcance y dificultad semejantes' in ' '.join(next_step.itertext())


def test_twenty_ranked_email_variants_render_one_example_without_internal_revision_labels():
    examples=tuple(dict(project_email(dict(sender_name='Soporte',sender_email='soporte@portal.example',subject=f'Ejemplo {i}',html_body='<p>Aviso</p>'),{},label=f'Correo {i} / Revisión 99'),click_users=i) for i in range(20))
    doc=root(build_campaign_final_report_html(report(sent_emails=examples)))
    assert len(doc.findall('.//div[@class="mail-example"]'))==1
    text=' '.join(doc.find('.//*[@id="detalle"]').itertext())
    assert 'Ejemplo 19' in text and 'Se enviaron 20 variantes' in text and 'Revisión 99' not in text
    assert 'Ejemplo 18' not in text


def test_cover_uses_only_the_white_icon_from_the_original_logo_alpha():
    from pathlib import Path
    from PIL import Image
    from app.client_report import report_watermark
    uri, data = report_watermark()
    icon = Image.open(BytesIO(data))
    original = Image.open(Path(__file__).resolve().parents[3] / 'web' / 'hooklogo.png')
    alpha = original.crop((500, 165, 1060, 605)).getchannel('A')
    assert icon.size == (529, 421)
    assert icon.getchannel('A').tobytes() == alpha.crop(alpha.getbbox()).tobytes()
    assert all(rgb.getextrema() == (255, 255) for rgb in icon.split()[:3])
    assert icon.getchannel('A').getextrema() == (0, 255)
    assert _blocked_url_fetcher(uri).headers.get_content_type() == 'image/png'
    doc = root(build_campaign_final_report_html(report()))
    assert doc.find('.//img[@class="cover-logo"]') is None
    assert doc.find('.//img[@class="cover-watermark"]').get('src') == uri
    cover = ' '.join(doc.find('.//div[@class="cover"]').itertext())
    assert 'Simulación de phishing: cómo respondió tu equipo' in cover


def test_business_impact_avoids_claiming_access_and_the_headline_uses_observed_counts():
    for clicks in (0,5,6):
        data=report(unique_clickers=clicks,click_events=clicks,individual_recipient_count=10)
        doc=root(build_campaign_final_report_html(data))
        headline=' '.join(doc.find('.//p[@class="outcome-headline"]').itertext())
        assert f'{clicks} de 10' in headline
        summary=' '.join(doc.find('.//*[@id="resumen"]').itertext())
        assert 'habría dado acceso' not in summary and 'abierto la puerta' not in summary
        if clicks:
            assert 'puede facilitar el robo de credenciales' in summary and 'datos de tus clientes' in summary
        else:
            assert 'No se registraron clicks' in summary


@pytest.mark.parametrize('clicks,expected', [(0,'sin clicks registrados'), (1,'menor tasa de click (10%)')])
def test_positive_area_result_is_evidence_based_and_only_revealed_in_detail(clicks, expected):
    areas = tuple(dict(label=label, sent_users=10, click_users=n)
        for label, n in [('Ventas', 7), ('Sistemas', clicks)])
    doc = root(build_campaign_final_report_html(report(area_segments=areas)))
    positive = doc.find('.//*[@id="detalle"]//div[@class="positive-result"]')
    assert positive is not None
    assert 'Sistemas:' in ' '.join(positive.itertext()) and expected in ' '.join(positive.itertext())
    summary = ' '.join(doc.find('.//*[@id="resumen"]').itertext())
    assert 'Sistemas' not in summary and 'Ventas' not in summary


def test_client_body_has_six_grouped_notes_at_the_end_one_ethics_note_and_date_only():
    mail = project_email(dict(sender_name='Soporte', sender_email='soporte@portal.example',
        subject='Aviso', html_body='<p>Revisá el aviso.</p>'), {}, label='Ejemplo')
    doc = root(build_campaign_final_report_html(report(sent_emails=(mail,), retention_days=90)))
    end = doc.find('.//*[@id="metodologia"]')
    groups = end.findall('.//div[@class="reading-group"]')
    assert [g.find('h4').text for g in groups] == ['Sobre las tasas', 'Sobre el tiempo', 'Sobre la retención']
    assert sum(len(g.findall('.//li')) for g in groups) == 6
    assert len(doc.findall('.//div[@class="eth"]')) == 1
    assert doc.find('.//div[@class="ethics-strip"]') is None
    assert list(end).index(end.find('div[@class="eth"]')) > list(end).index(end.find('section[@class="glossary-section"]'))
    body = ' '.join(doc.find('.//div[@class="body-content"]').itertext()).split('Cómo leer el informe y glosario')[0]
    for technical in ['no confirma llegada', 'inferidas por click', 'su base puede diferir', 'no acredita lectura previa']:
        assert technical not in body and technical in ' '.join(end.itertext())
    assert '12:00' not in text_of(build_campaign_final_report_html(report()))
    detail = ' '.join(doc.find('.//*[@id="detalle"]').itertext())
    assert detail.count('¿Qué lo hubiera evitado?') == 1
    assert detail.count('Mientras tanto') == 1
    assert doc.find('.//div[@class="flags"]') is None


def test_single_or_tied_segments_are_descriptive_and_not_automatically_prioritized():
    areas = tuple(dict(label=label,sent_users=5,click_users=clicks)
        for label,clicks in [('Ventas',4),('Sistemas',1)])
    ages = (dict(label='26-35',sent_users=10,click_users=6),)
    doc = root(build_campaign_final_report_html(report(area_segments=areas,age_segments=ages)))
    recommendations = ' '.join(doc.find('.//*[@id="recomendaciones"]').itertext())
    assert 'Ventas' in recommendations and '26-35' not in recommendations and 'Sistemas' not in recommendations
    assert 'Se muestra un único grupo' in text_of(build_campaign_final_report_html(report(age_segments=ages)))
    context=report_context('Empresa',NOW,NOW,NOW,dict(area_segments=tuple({**a,'click_users':2} for a in areas)))
    assert 'más expuestos:' not in context['recommendations'][0]['action']
    assert '4 de 5 personas' in ' '.join(doc.find('.//*[@id="detalle"]').itertext())


@pytest.mark.parametrize('hour,expected',[(0,'después de la primera hora'),(20,'Parte de los clicks'),(50,'La mitad de los clicks'),(80,'La mayoría de los clicks')])
def test_time_interpretation_matches_the_observed_share(hour,expected):
    data=report(metrics={'reaction_time':dict(individual_clickers=6,first_hour_click_percent=hour,first_hour_status='available')})
    doc=root(build_campaign_final_report_html(data))
    assert expected in ' '.join(doc.find('.//*[@id="reaccion"]').itertext())


def test_recommendations_include_a_decision_coordination_timing_and_review_without_guarantees():
    doc=root(build_campaign_final_report_html(report()))
    recs=doc.findall('.//div[@class="rec"]')
    assert len(recs)==3
    for rec in recs:
        assert 'Decisión de la empresa:' in ' '.join(rec.itertext())
        assert [dt.text for dt in rec.findall('.//dt')]==['Coordinación propuesta','Cuándo','Cómo revisarlo']
        assert all(dd.text for dd in rec.findall('.//dd'))
    text=text_of(build_campaign_final_report_html(report(retention_days=90)))
    for absent in ['campañas aún protegidas','~4%','<10%','habría dado acceso','abierto la puerta','Catálogo de servicios']:
        assert absent not in text
    assert 'bajo custodia de la empresa' in text


def test_pdf_toc_has_destination_folios_and_the_recommendations_heading_stays_with_its_first_action():
    from pypdf import PdfReader
    from weasyprint import HTML
    mail=project_email(dict(sender_name='Soporte',sender_email='soporte@portal.example',subject='Aviso',html_body='<p>Revisá el aviso.</p>'),{},label='Ejemplo')
    data=report(sent_emails=(mail,),area_segments=(dict(label='Área A',sent_users=10,click_users=6),))
    html=build_campaign_final_report_html(data)
    reader=PdfReader(BytesIO(build_campaign_final_report_pdf(data)))
    toc=' '.join(reader.pages[1].extract_text().split())
    assert 'Resumen ejecutivo' in toc and '2' in toc and 'Para una lectura rápida' in toc
    document=HTML(string=html,url_fetcher=_blocked_url_fetcher).render()
    heading_pages=[]; first_action_pages=[]
    first_action=None
    for i,page in enumerate(document.pages):
        for box in page._page_box.descendants():
            if box.element is None: continue
            if box.element.tag=='h2' and box.element.get('style')=="bookmark-label:'Recomendaciones'":
                heading_pages.append(i)
            if box.element.get('class')=='rec':
                if first_action is None: first_action=box.element
                if box.element is first_action: first_action_pages.append(i)
    assert heading_pages and first_action_pages and min(heading_pages)==min(first_action_pages)


@pytest.mark.parametrize('start,end,expected', [
    ('2026-10-08T12:00:00+00:00','2026-10-15T12:00:00+00:00','08–15 oct 2026'),
    ('2026-09-28T12:00:00+00:00','2026-10-05T12:00:00+00:00','28 sep – 05 oct 2026'),
    ('2026-12-28T12:00:00+00:00','2027-01-05T12:00:00+00:00','28/12/2026 – 05/01/2027'),
])
def test_cover_period_is_short_spanish_without_changing_authorized_dates(start,end,expected):
    from app.client_report import cover_period
    assert cover_period(start,end)==expected
    context=report_context('Empresa Demo',start,end,NOW,{})
    assert next(item['value'] for item in context['cover_meta'] if item['label']=='Período evaluado')==expected
    assert any(item['label']=='Período autorizado' for item in context['scope'])


@pytest.mark.parametrize('name', ['Empresa Demo', 'Cooperativa Regional de Servicios y Producción',
    'Organización de Servicios Integrales y Desarrollo Institucional de la Región Metropolitana'])
def test_cover_reference_composition_keeps_short_and_long_names_clear_of_the_footer(name):
    from weasyprint import HTML
    document=HTML(string=build_campaign_final_report_html(report(organization_name=name)),url_fetcher=_blocked_url_fetcher).render()
    boxes={}
    for box in document.pages[0]._page_box.descendants():
        if box.element is None:continue
        cls=box.element.get('class','')
        if type(box).__name__=='BlockBox' and (cls.startswith('org') or cls in {'mid','cover-bottom','report-title','kicker'}):
            boxes.setdefault('org' if cls.startswith('org') else cls,box)
        if cls in {'cover-watermark','cover-bottom'}:
            boxes.setdefault('watermark' if cls=='cover-watermark' else cls,box)
    assert boxes['kicker'].position_y < 230
    assert boxes['org'].position_y+boxes['org'].height <= boxes['report-title'].position_y
    assert boxes['report-title'].position_y+boxes['report-title'].height < boxes['cover-bottom'].position_y
    # No top-of-page watermark; the silhouette starts below the title area.
    assert boxes['watermark'].position_y > 240
    assert document.pages[0].width < document.pages[0].height


def test_editorial_pdf_has_legible_body_metadata_and_eight_point_folios():
    from math import hypot
    from pypdf import PdfReader
    reader=PdfReader(BytesIO(build_campaign_final_report_pdf(report())))
    found={}
    def visitor(text,cm,tm,font,size):
        effective=size*hypot(cm[2],cm[3])
        for key,phrase in [('body','Designar un referente interno'),('metadata','Coordinación propuesta'),('footer','Página ')]:
            if phrase in text:
                found.setdefault(key,[]).append(effective)
    for page in reader.pages:page.extract_text(visitor_text=visitor)
    assert min(found['body']) >= 10
    assert min(found['metadata']) >= 8.5
    assert min(found['footer']) >= 8


def test_continuity_titles_align_and_cards_have_real_gutters():
    from weasyprint import HTML
    document=HTML(string=build_campaign_final_report_html(report()),url_fetcher=_blocked_url_fetcher).render()
    titles=[]; cards=[]
    for page in document.pages:
        for box in page._page_box.descendants():
            if box.element is None or type(box).__name__!='BlockBox':continue
            cls=box.element.get('class')
            if cls=='pname':titles.append(box)
            if cls in {'pack','pack feat'}:cards.append(box)
    assert len(titles)==3 and len(cards)==3
    assert max(b.position_y for b in titles)-min(b.position_y for b in titles)<1
    cards.sort(key=lambda b:b.position_x)
    assert all(b.position_x-(a.position_x+a.border_width())>=20 for a,b in zip(cards,cards[1:]))


def test_descriptive_group_has_no_comparison_bar_and_recommendations_are_numbered():
    doc=root(build_campaign_final_report_html(report(age_segments=(dict(label='26-35',sent_users=10,click_users=6),))))
    single=doc.find('.//div[@class="area descriptive-segment"]')
    assert single is not None and single.find('.//{*}svg') is None
    assert '6 de 10 personas' in ' '.join(single.itertext())
    assert [e.text for e in doc.findall('.//div[@class="rec-number"]')]==['1','2','3']
