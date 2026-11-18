"""F2: the same indexed products destination precedes the glossary in both PDFs."""
from datetime import datetime,timedelta,timezone
import pytest
import tinyhtml5
from app.final_report import CampaignFinalReportData,build_campaign_final_report_html


@pytest.mark.parametrize('partner',[None,{'legal_name':'Partner QA','support_email':'partner@example.com','logo':None}])
def test_products_have_one_indexed_destination_before_the_glossary(partner):
    now=datetime(2026,11,18,tzinfo=timezone.utc)
    data=CampaignFinalReportData('f2-report','QA sintético','Empresa QA',now-timedelta(days=11),now-timedelta(days=4),now-timedelta(days=1),now,10,10,10,0,8,8,2,2)
    html=build_campaign_final_report_html(data,partner_brand=partner)
    tree=tinyhtml5.parse(html,namespace_html_elements=False)
    body=list(tree.find('body').iter())
    products=[node for node in body if node.get('id')=='productos']
    glossary=[node for node in body if node.get('id')=='metodologia']
    assert len(products)==len(glossary)==1
    assert body.index(products[0])<body.index(glossary[0])
    index=next(node for node in body if node.get('id')=='indice')
    links=[node.get('href') for node in index.iter('a')]
    assert links.count('#productos')==1
    assert links.index('#productos')+1==links.index('#metodologia')
