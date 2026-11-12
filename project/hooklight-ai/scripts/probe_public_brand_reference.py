"""Public reference probe only. Never reads actual Email data or calls Groq/mail."""
import json,sys
from pathlib import Path
from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
from app.brand_reference import get_reference,fetch_public,OFFICIAL
request=CampaignGenerationRequest(organization=OrganizationContext(company_name='Synthetic org',industry='Servicios',authorized_brand_names=['ARCA'],system_names=['ARCA'],
    brand_contexts=[{'name':'ARCA','sector':'Tributario','context':'Comunicaciones públicas'}]),
    participant=ParticipantContext(first_name='Synthetic',email='synthetic@example.org'),campaign=CampaignContext(scenario_hint='Aviso ARCA',contextual_generation=True))
result=get_reference(request)
if result['status']!='available':
    failures=[]
    for url in OFFICIAL['arca'][1]:
        try:
            doc=fetch_public(url,OFFICIAL['arca'][0]);failures.append({'url':url,'status':'fetched','bytes':len(doc['text'])})
        except Exception as exc:failures.append({'url':url,'error':type(exc).__name__+': '+str(exc)[:180]})
    result['probe_diagnostics']=failures
Path(sys.argv[1]).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':result['status'],'brand':result['brand'],'sources':[s['url'] for s in result['sources']],
    'observations':result.get('profile'),'probe_diagnostics':result.get('probe_diagnostics'),'provider_calls':0,'actual_Email_changes':0,'emails_sent':0},ensure_ascii=False))
