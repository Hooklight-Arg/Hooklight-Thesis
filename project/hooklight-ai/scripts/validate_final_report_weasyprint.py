"""Offline presentation fixtures. Never connects to a database or sends mail."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import re
import sys

api_root=Path(__file__).resolve().parents[1] / 'api'
if not (api_root/'app').is_dir():
    api_root=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(api_root))
from app.final_report import CampaignFinalReportData, build_campaign_final_report_html, build_campaign_final_report_pdf
from app.report_email_projection import project_email


def fixture(*, opened, clicked, stress=False):
    """Explicit synthetic values, not data imported from the mockup."""
    now = datetime(2026, 10, 19, 12, tzinfo=timezone.utc)
    count = 10
    rates = [dict(population='accepted', unit='unique_recipients', metric=metric,
        numerator=n, denominator=count, percent=n*100/count) for metric,n in [('opened_unique',opened),('clicked_unique',clicked)]]
    total = dict(delivery_count=count,accepted_deliveries=count,delivered_deliveries=count,
        shared_mailboxes=0,events={'open':{'events':opened},'click':{'events':clicked}},rates=rates)
    reaction = dict(individual_clickers=clicked,minimum_clickers=5,
        median_open_to_click_seconds=120 if clicked>=5 else None,first_hour_click_percent=66.67 if clicked>=5 else None,
        median_status='available' if clicked>=5 else 'insufficient_sample',
        first_hour_status='available' if clicked>=5 else 'insufficient_sample')
    email = project_email(dict(sender_name='Soporte del portal de pruebas',sender_email='soporte@portal.example',
        subject='Aviso de prueba: verificación antes del cierre',html_body='<p>Hola Persona de QA.</p>'
        '<p>Esta es una simulación sintética para validar el diseño del informe.</p>'
        '<p>Verificá el aviso antes de que venza el plazo.</p>'
        '<a href="https://portal.example/simulacion?destinatario=persona@example.org">Verificar aviso</a>'),
        {'risk_signals':['Urgencia en el mensaje','Enlace con destino a revisar','Remitente del aviso']},
        ['Persona de QA','persona@example.org'],label='Correo 1 / Revisión 2')
    research = [dict(basis='generic_educational',revision_number=2,title='Escenario sintético de validación LOCAL',
        summary='Referencia de QA para comprobar el anexo. No representa un caso real documentado.',
        features=[],neutralized_features=[],sources=[],risk_signals=['Urgencia en un aviso simulado'],
        neutralization='Los enlaces de prueba están desactivados en este informe.')]
    metrics = dict(total=total,emails=[dict(name='Etiqueta interna que no se exporta',metrics=total,
        revisions=[dict(number=2,metrics=total)])],reaction_time=reaction,research_references=research)
    areas = tuple(dict(label=f'Área de prueba {i}',sent_users=count,click_users=i%8) for i in range(25)) if stress else (
        dict(label='Área de prueba A',sent_users=5,click_users=min(clicked,5)),
        dict(label='Área de prueba B',sent_users=5,click_users=max(0,clicked-5)))
    return CampaignFinalReportData(campaign_id='qa-weasyprint',campaign_name='Validación sintética',
        organization_name='Organización sintética de validación LOCAL',authorization_id='AUT-QA-LOCAL',retention_days=90,
        authorized_start_at=now-timedelta(days=7),authorized_end_at=now-timedelta(days=4),
        results_close_at=now-timedelta(days=1),generated_at=now,participant_count=count,
        individual_recipient_count=count,planned_deliveries=count,sent_deliveries=count,failed_deliveries=0,
        open_events=opened,unique_openers=opened,click_events=clicked,unique_clickers=clicked,
        unique_bounced_recipients=0,hooklight_risk_score=round(opened/count*25+clicked/count*55+10),
        click_timeline=tuple(dict(hours=h,cumulative=n,clickers=clicked) for h,n in [(0,0),(1,4),(2,5),(4,6)]) if clicked==6 else (),
        metrics=metrics,area_segments=areas,age_segments=(dict(label='26-35',sent_users=count,click_users=clicked),),sent_emails=(email,))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    from pypdf import PdfReader
    for name,opened,clicked,stress in [('sin-interacciones',0,0,False),('menos-de-cinco',6,4,False),
                                      ('completo',8,6,False),('segmentos-largos',8,6,True)]:
        data=fixture(opened=opened,clicked=clicked,stress=stress)
        html=build_campaign_final_report_html(data)
        path=args.output/f'hooklight-informe-qa-{name}.pdf'
        path.with_suffix('.html').write_text(html,encoding='utf-8')
        path.write_bytes(build_campaign_final_report_pdf(data))
        reader=PdfReader(path)
        text=' '.join(' '.join(page.extract_text().split()) for page in reader.pages)
        assert 'WeasyPrint' in reader.metadata.producer
        assert ('tiempo de reacción' in text.casefold())==(clicked>=5)
        assert 'KnowBe4, 2025 Phishing by Industry Benchmarking Report' in text and 'AUTH-2027-0048' not in text and '■' not in text
        assert all(len(page.extract_text())>100 for page in reader.pages)
        assert not re.findall(r'Página \d+', reader.pages[0].extract_text())
        for folio, page in enumerate(reader.pages[1:], 1):
            assert re.findall(r'Página (\d+)\b', page.extract_text()) == [str(folio)]
        assert text.count('Uso ético.') == 1 and 'Lectura en clave formativa.' not in text
        assert 'Acciones prioritarias' not in text and 'ACCIONES PRIORITARIAS' not in text
        assert not re.search(r'\b\d{2}:\d{2}\b', text)
        for hidden in ['Anexo A','Anexo B','Huella de referencia','Huella de evidencia',
                       'Escenario sintético de validación LOCAL','Etiqueta interna que no se exporta']:
            assert hidden not in text
        assert 'anexo-a' not in html and 'anexo-b' not in html
        assert text.count('Los correos utilizaron escenarios educativos genéricos')==1
        assert 'Cómo leer el informe y glosario' in text
        if stress:assert 'Área de prueba 24' in text
        print(json.dumps(dict(case=name,status='PASS',pages=len(reader.pages),producer=reader.metadata.producer),ensure_ascii=False))


if __name__=='__main__':
    main()
