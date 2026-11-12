"""LOCAL public ingestion and online samples. Never approves, schedules or sends."""
import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from html import escape
from pathlib import Path
import sys
import time
from uuid import UUID,uuid4
import psycopg
from psycopg.rows import dict_row


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--samples',action='store_true')
    parser.add_argument('--install',action='store_true');args=parser.parse_args()
    sys.path.insert(0,str(args.root/'api'))
    from app.phishing_research import retrieve_publication,PUBLISHERS
    from app.research_seeds import catalog,extract_seed
    from app.research_contracts import evidence_hash
    from app.research_v2 import CuratedReference
    from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
    from app.research_generation import generate_researched_content
    from app.campaign_validator import validate_campaign
    from app.ai_provider import provider_diagnostics
    assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
    assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
    args.output.mkdir(parents=True,exist_ok=True)
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as connection:
        rows=connection.execute('SELECT id::text,canonical_name FROM brand_catalog').fetchall()
    from app.research_v2 import normalized
    brands={normalized(b['canonical_name']):b for b in rows}
    references=[];coverage=[]
    for seed in catalog():
        brand=next((brands[normalized(n)] for n in seed['names'] if normalized(n) in brands),None)
        entry={'brand':seed['brand'],'url':seed['url'],'brand_id':brand['id'] if brand else None,'state':'pending_discovery'}
        try:
            if brand is None:raise ValueError('Marca ausente del catálogo; no se crea automáticamente.')
            document=retrieve_publication(seed['url'],PUBLISHERS)
            ref=extract_seed(seed,brand['id'],document)
            if ref is None:raise ValueError('No se acreditaron los rasgos mínimos o la marca/país de la semilla.')
            references.append(ref);entry.update(state='pending_human_review',case_type=ref.case_type,channel=ref.channel,
                reference_id=str(ref.reference_id),reference_hash=evidence_hash(ref))
        except Exception as error:entry['reason']=str(error)[:250]
        coverage.append(entry);print(json.dumps(entry,ensure_ascii=False),flush=True)
    (args.output/'references.json').write_text(json.dumps([r.model_dump(mode='json') for r in references],ensure_ascii=False,indent=2),encoding='utf-8')
    (args.output/'coverage.json').write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.install:install(args.root,references,args.output,coverage)
    samples=[]
    if args.samples:
        def sample(seed):
            brand=next((brands[normalized(n)] for n in seed['names'] if normalized(n) in brands),None)
            if not brand:return {'brand':seed['brand'],'error':'Sin vínculo de catálogo'}
            slug=normalized(seed['brand']).replace(' ','-')
            saved=args.output/(slug+'.json')
            if saved.exists() and (args.output/(slug+'.html')).exists():
                previous=json.loads(saved.read_text(encoding='utf-8'))
                from app.brand_visual_identity import visual_identity
                from app.research_v2 import validate_generated_prose
                from app.generation_context import visible_text
                import re
                try:validate_generated_prose(previous['subject']+' '+visible_text((args.output/(slug+'.html')).read_text(encoding='utf-8')));valid=True
                except ValueError:valid=False
                if valid and previous.get('generic_pattern_version')==1 and previous['visual_identity']['accent']==visual_identity(seed['brand'])['accent'] and not re.search('phishing|correo sospechoso',previous['subject'],re.I):
                    return {'brand':seed['brand'],'slug':slug,'subject':previous['subject'],'basis':previous['basis'],'generation_mode':'ai_provider','reused_local_sample':True}
            request=CampaignGenerationRequest(organization=OrganizationContext(company_name='Organización de muestra Mendoza',industry='Comercio y servicios',
                country='Argentina',province='Mendoza',authorized_brand_names=[seed['brand']],system_names=[seed['brand']],preferred_brand_name=seed['brand'],
                declared_system_contexts=[{'name':seed['brand'],'brand_id':brand['id'],'usage':'Consulta de comunicaciones y documentación operativa'}],
                brand_contexts=[{'name':seed['brand'],'exposure':'public','sector':'Servicios','context':'Sistema declarado para comunicaciones operativas.'}]),
                participant=ParticipantContext(first_name='Martina de muestra',email='muestra@example.invalid',area='Administración',role='Responsable administrativa'),
                campaign=CampaignContext(scenario_hint='Comunicación operativa de '+seed['brand'],contextual_generation=True,language='es-AR'))
            try:
                for attempt in range(5):
                    try:
                        campaign=generate_researched_content(request,None,'online');break
                    except Exception as error:
                        if getattr(error,'code',None)!='rate_limit_exceeded' or attempt==4:raise
                        reset=provider_diagnostics().get('rate_limit_reset_tokens') or ''
                        import re
                        seconds=re.fullmatch(r'([0-9.]+)s',reset)
                        wait=min(45,max(5,(provider_diagnostics().get('retry_after_seconds') or 20)+2,float(seconds[1]) if seconds else 0))
                        print(json.dumps({'brand':seed['brand'],'waiting_for_provider_seconds':wait}),flush=True);time.sleep(wait)
                checked=validate_campaign(campaign,request)
                if not checked.ok:raise ValueError('; '.join(checked.warnings))
                slug=normalized(seed['brand']).replace(' ','-')
                (args.output/(slug+'.html')).write_text(campaign.html_body,encoding='utf-8')
                evidence={**campaign.research_generation,'brand_id':brand['id'],'brand_name':seed['brand'],
                    'review':'unreviewed','references_state':'pending_human_review','requires_human_approval':True,
                    'subject':campaign.subject,'sender_name':campaign.sender_name,'sender_email':campaign.sender_email,
                    'risk_signals':campaign.risk_signals,'content_sha256':hashlib.sha256(campaign.html_body.encode()).hexdigest()}
                (args.output/(slug+'.json')).write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
                return {'brand':seed['brand'],'slug':slug,'subject':campaign.subject,'basis':'generic_educational','generation_mode':campaign.generation_mode}
            except Exception as error:return {'brand':seed['brand'],'error':str(error)[:350],'error_code':getattr(error,'code',None),'diagnostics':provider_diagnostics()}
        with ThreadPoolExecutor(max_workers=1) as pool:
            for result in pool.map(sample,catalog()):samples.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
    (args.output/'samples.json').write_text(json.dumps(samples,ensure_ascii=False,indent=2),encoding='utf-8')
    cards=''
    for seed in catalog():
        entry=next(c for c in coverage if c['brand']==seed['brand']);sample=next((s for s in samples if s['brand']==seed['brand']),{})
        ref=next((r for r in references if str(r.reference_id)==entry.get('reference_id')),None)
        card=f'<article><h2>{escape(seed["brand"])}</h2><p class="chip">Texto original · es-AR · revisión editorial pendiente</p>'
        if sample.get('slug'):
            card+=f'<p><strong>{escape(sample["subject"])}</strong></p><p>Patrón genérico: ninguna referencia fue aprobada.</p><iframe title="Correo {escape(seed["brand"])}" src="{sample["slug"]}.html" sandbox="" loading="lazy"></iframe><p><a href="{sample["slug"]}.html">Abrir correo completo</a> · <a href="{sample["slug"]}.json">Ficha de generación</a></p>'
        else:card+='<p>Generación online pendiente: '+escape(sample.get('error','Sin muestra solicitada'))+'</p>'
        card+=f'<details open><summary>Ficha de referencia · {escape(entry["state"])}</summary><p>{escape(seed["summary"])}</p><p>País: {escape(seed["country"])} · canal: {escape(seed["channel"])}</p><p><a href="{escape(seed["url"])}" target="_blank" rel="noopener noreferrer">Ver fuente pública</a></p>'
        if ref:
            card+='<p>Referencia candidata. Sin revisor y sin aprobación.</p><ul>'+''.join('<li>'+escape(f.kind+': '+f.description)+'<br><code>'+escape(f.locator)+'</code></li>' for f in ref.features)+'</ul>'
            card+='<p>Fecha de publicación: '+escape(str(ref.sources[0].published_on or 'No publicada'))+'</p><code>'+evidence_hash(ref)+'</code>'
            if ref.case_type!='documented_case':card+='<p class="note">Esta alerta general no habilita un caso de correo. La marca sigue usable con patrón genérico.</p>'
        else:card+='<p>'+escape(entry.get('reason','Pendiente de investigación'))+'</p>'
        cards+=card+'</details></article>'
    html='''<!doctype html><html lang="es-AR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hooklight · Muestra local de marcas y referencias</title><style>body{font:16px Arial;background:#f6f7f9;color:#182b3c;margin:0}header,main{max-width:1050px;margin:auto;padding:24px}header{border-top:6px solid #f47721}article{background:white;padding:24px;margin:0 0 24px;border:1px solid #dce3e9;border-radius:12px}h1{font-size:29px}h2{font-size:23px}.chip{font-size:13px;color:#8c3d00}iframe{border:1px solid #ddd;width:100%;height:640px;background:#fff}a{color:#075eab}code{overflow-wrap:anywhere;font-size:12px}summary{font-weight:bold;cursor:pointer}.note{background:#fff3e3;padding:12px}li{margin:12px 0}@media(max-width:500px){header,main{padding:12px}article{padding:12px}iframe{height:720px}}</style><header><h1>Marcas reales, texto original argentino</h1><p>Muestra LOCAL · datos ficticios · sin envíos · ninguna referencia aprobada</p><p>Los correos usan identidad visual cacheada y patrón genérico hasta tu revisión humana. Las fichas distinguen casos concretos de alertas generales y otros canales.</p><a href="references.json">Referencias y huellas</a> · <a href="coverage.json">Cobertura por marca</a></header><main>'''+cards+'</main></html>'
    (args.output/'index.html').write_text(html,encoding='utf-8')
    print(json.dumps({'online_samples':sum('slug' in s for s in samples),'pending_references':len(references),'approved_references':0,'sends':0,'diagnostics':provider_diagnostics()},ensure_ascii=False))


def install(root,references,output,coverage):
    from app.research_contracts import evidence_hash
    migration=root/'sql'/'schema'/'064_create_curated_research_v2.sql'
    digest=hashlib.sha256(migration.read_bytes()).hexdigest();name='schema/'+migration.name
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        assert c.execute('SELECT current_database() AS name').fetchone()['name']=='hooklight_app'
        c.execute('SELECT pg_advisory_xact_lock(742391)');c.execute("SET LOCAL lock_timeout='5s'")
        # Keep a fingerprint of the existing immutable generation/approval/delivery evidence.
        tables=['campaign_email_revisions','campaign_revision_reviews','campaign_deliveries','events','campaign_revision_reference_bindings']
        def snap():
            return {t:c.execute('SELECT count(*) AS n,md5(COALESCE(string_agg(v,\'\' ORDER BY v),\'\')) AS hash FROM (SELECT to_jsonb(t)::text v FROM '+t+' t) s').fetchone() for t in tables}
        before=snap()
        old=c.execute('SELECT sha256 FROM hooklight_schema_migrations WHERE name=%s',(name,)).fetchone()
        if old:assert old['sha256']==digest,'La migración instalada tiene otra huella.'
        else:
            c.execute(migration.read_text(encoding='utf-8'))
            c.execute('INSERT INTO hooklight_schema_migrations(name,sha256) VALUES(%s,%s)',(name,digest))
        user=c.execute("SELECT id FROM app_users WHERE is_active=true ORDER BY created_at LIMIT 1").fetchone()
        if not user:raise ValueError('No hay usuario local para registrar captura; no se inventa un revisor.')
        inserted=0
        from app.phishing_research import PUBLISHERS
        from urllib.parse import urlsplit
        from uuid import uuid5,NAMESPACE_URL
        for item in coverage:
            if not item.get('brand_id'):continue
            host=urlsplit(item['url']).hostname
            publisher=next(v for root,v in PUBLISHERS.items() if host==root or host.endswith('.'+root))
            c.execute('''INSERT INTO brand_research_candidates(id,brand_id,url,publisher,status,reason)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(brand_id,url) DO NOTHING''',
                (uuid5(NAMESPACE_URL,item['brand_id']+item['url']),item['brand_id'],item['url'],publisher,
                 'retrieved' if item['state']=='pending_human_review' else 'unavailable',item.get('reason')))
        for ref in references:
            assert ref.verification!='human_reviewed' and ref.reviewed_by is None
            # Match stable source/feature content to avoid duplicate captures on re-fetch.
            found=c.execute("SELECT id FROM brand_phishing_references WHERE brand_id=%s AND document->>'case_fingerprint'=%s AND document->>'verification'<>'human_reviewed'",(ref.brand_id,ref.case_fingerprint)).fetchone()
            if found:continue
            c.execute('INSERT INTO brand_phishing_references(id,brand_id,content_hash,document,created_by) VALUES(%s,%s,%s,%s::jsonb,%s)',
                (ref.reference_id,ref.brand_id,evidence_hash(ref),ref.model_dump_json(),user['id']));inserted+=1
        assert snap()==before,'La migración alteró evidencia previa.'
        assert c.execute('SELECT count(*) AS n FROM brand_reference_reviews').fetchone()['n']==0,'No se esperaba ninguna aprobación en esta instalación inicial.'
    (output/'installation.json').write_text(json.dumps({'migration':name,'sha256':digest,'pending_inserted':inserted,'historical_evidence_preserved':before,'approvals_created':0,'sends':0},indent=2),encoding='utf-8')


if __name__=='__main__':main()
