"""Live provider + fictitious in-memory contract fixtures, never real approvals."""
import sys,os,json,time,hashlib
from pathlib import Path
from datetime import datetime,timezone
from uuid import uuid4
from html import escape
root=Path(sys.argv[1]);out=Path(sys.argv[2]);sys.path.insert(0,str(root/'api'))
from app.research_v2 import CuratedReference,PublicSource,PatternFeature,normalized
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
from app.research_generation import generate_researched_content
from app.ai_provider import provider_diagnostics
from app.generation_context import visible_text


def fixture(pattern):
    source=PublicSource(title='Fixture ficticia de contrato, sin publicación real',publisher='QA aislada',url='https://example.org/qa-fixture',final_url='https://example.org/qa-fixture',
        retrieved_at=datetime.now(timezone.utc),content_sha256=hashlib.sha256(pattern.encode()).hexdigest(),date_status='not_stated',
        paraphrase='Patrón enteramente ficticio para comprobar el generador.',locator='qa-in-memory-fixture')
    return CuratedReference(reference_id=uuid4(),brand_id=uuid4(),documented_brand='Microsoft 365',country='Argentina',country_code='AR',channel='email',case_type='documented_case',
        title='Fixture ficticia',summary=pattern,verification='human_reviewed',reviewed_by=uuid4(),reviewed_at=datetime.now(timezone.utc),review_notes='Estado de prueba sólo en memoria; ninguna referencia real aprobada.',
        analysis_method='curated_paraphrase',sources=(source,),features=tuple(PatternFeature(key=k,kind=k,description=v,source_index=0,locator='qa-fixture',witness_sha256=hashlib.sha256(v.encode()).hexdigest())
        for k,v in [('scenario',pattern),('technique','Identidad aparente de un servicio de trabajo.'),('warning','Consulta operativa no esperada.')]))


document=fixture('Aviso de documento de trabajo compartido para consultar antes del cierre administrativo. El pretexto central es la documentación compartida, no un cambio de acceso.')
access=fixture('Aviso de cambio de permisos del servicio para revisar el acceso del equipo. El pretexto central es la revisión de permisos, sin documentación compartida.')
results=[]
for name,ref,area,role in [('documento-administracion',document,'Administración','Responsable administrativa'),('acceso-administracion',access,'Administración','Responsable administrativa'),('documento-compras',document,'Compras','Analista de compras')]:
    req=CampaignGenerationRequest(organization=OrganizationContext(company_name='Organización ficticia Mendoza',industry='Comercio',authorized_brand_names=['Microsoft 365'],system_names=['Microsoft 365'],preferred_brand_name='Microsoft 365'),
        participant=ParticipantContext(first_name='Persona QA',email='qa@example.invalid',area=area,role=role),campaign=CampaignContext(contextual_generation=True,scenario_hint='Aviso Microsoft 365'))
    for attempt in range(8):
        try:campaign=generate_researched_content(req,ref,'online');break
        except Exception as error:
            if getattr(error,'code',None)!='rate_limit_exceeded' or attempt==7:raise
            wait=min(45,max(15,(provider_diagnostics().get('retry_after_seconds') or 20)+2));print(json.dumps({'fixture':name,'provider_wait':wait}),flush=True);time.sleep(wait)
    text=visible_text(campaign.html_body)
    (out/('qa-'+name+'.html')).write_text(campaign.html_body,encoding='utf-8')
    results.append({'fixture':name,'area':area,'role':role,'subject':campaign.subject,'visible_text':text,'generation_mode':campaign.generation_mode,
        'basis':'fictitious_contract_fixture','adaptations':campaign.research_generation['adaptations'],'real_reference_approved':False})
    print(json.dumps({'fixture':name,'subject':campaign.subject,'provider_used':True}),flush=True)
assert 'document' in normalized(results[0]['visible_text'])
assert any(w in normalized(results[1]['visible_text']) for w in ['permiso','acceso'])
assert 'compra' in normalized(results[2]['visible_text'])
assert len({r['visible_text'] for r in results})==3
assert any(a['feature_key']=='scenario' and a['action']=='recreated' for a in results[2]['adaptations'])
(out/'online-pattern-proof.json').write_text(json.dumps({'result':'PASS','provider':'groq','model':os.getenv('HOOKLIGHT_AI_MODEL'),'fixture_only':True,'real_references_approved':0,'database_writes':0,'sends':0,'results':results},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'result':'PASS','live_case_changes_pattern':True,'live_area_role_changes_context':True,'real_references_approved':0,'database_writes':0,'sends':0}))
