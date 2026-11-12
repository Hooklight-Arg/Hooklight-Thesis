"""114 real catalog names, fictitious publications/HTTP, disposable PostgreSQL.

No real publication is approved; no external provider request is made.
"""
import argparse,hashlib,json,os,re,sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.conninfo import conninfo_to_dict,make_conninfo


def snapshot(c):
    tables=('brand_phishing_references','brand_reference_reviews','campaign_email_revisions','campaign_revision_reviews','campaign_deliveries','events','campaign_revision_reference_bindings')
    return {t:c.execute('SELECT count(*),md5(coalesce(jsonb_agg(to_jsonb(t) ORDER BY to_jsonb(t)::text)::text,\'[]\')) FROM '+t+' t').fetchone() for t in tables}


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.root/'api'))
    from app import research_worker as worker
    from app.research_v2 import normalized,CuratedReference
    from app.research_contracts import evidence_hash
    from app.research_repository import research_cursor,select_reference
    from app.research_generation import generate_researched_content
    from app.research_catalog import coverage
    from app.auth import AuthPrincipal
    from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext,CampaignContext
    source=os.environ['HOOKLIGHT_DATABASE_URL'];conf=conninfo_to_dict(source)
    name='hooklight_qa_server_research_'+uuid4().hex[:10]
    admin=make_conninfo(**{**conf,'dbname':'postgres'});target=make_conninfo(**{**conf,'dbname':name})
    with psycopg.connect(source) as c:
        c.read_only=True;before=snapshot(c)
        brands=c.execute('SELECT id::text,canonical_name,origin,scope,sector FROM brand_catalog ORDER BY canonical_name').fetchall()
    counts={'brave_http':0,'groq_analysis_http':0,'groq_generation_http':0,'publication_fetches':0,'real_network_requests':0}
    public={b[1]:{'id':b[0],'name':b[1]} for b in brands};ids={b[0]:b[1] for b in brands}
    checks=[];steps=[]
    class Response:
        def __init__(self,payload):self.body=json.dumps(payload,ensure_ascii=False).encode()
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):return self.body
    def http(request,**kwargs):
        u=urlsplit(request.full_url)
        if u.hostname=='api.search.brave.com':
            counts['brave_http']+=1
            q=parse_qs(u.query)['q'][0];assert 'phishing' in q and len(q)<=600
            brand=re.search(r'"([^"]+)"',q)[1];item=public.get(brand) or public['ARCA']
            return Response({'web':{'results':[{'title':'Publicación sintética '+age,'url':'https://www.fiscales.gob.ar/qa-catalogo/'+item['id']+'/'+age+'/'} for age in ('old','new')]+
                             [{'title':'Fuente no admitida','url':'https://untrusted.example/qa/'}]}})
        if u.hostname=='api.groq.com':
            content=json.loads(json.loads(request.data)['messages'][-1]['content'])
            if 'catalog_brand' in content:
                counts['groq_analysis_http']+=1
                result={'is_documented_case':True,'documented_brand':content['catalog_brand'],'country':'Argentina',
                  'channel':'email','channel_evidence':'correo electrónico',
                  'title':'Caso sintético QA, sin publicación real','summary':'Fixture de aviso operativo atribuido a la marca, sólo para verificar el circuito.',
                  'features':[{'key':kind,'kind':kind,'description':description,'source_index':0,'evidence':witness} for kind,description,witness in (
                    ('scenario','Pretexto de notificación administrativa vinculada al servicio.','una supuesta comunicación administrativa de la marca'),
                    ('technique','Uso de la confianza asociada a una entidad reconocida.','utiliza apariencia institucional para lograr confianza'),
                    ('warning','Acción inesperada destinada a obtener información privada.','pedido inesperado de datos por un enlace'))]}
            else:
                counts['groq_generation_http']+=1
                assert content['documented_case'] is None
                result={'content':{'template_id':'administrative','subject':'ARCA · Comunicación administrativa disponible',
                  'preheader':'Novedad para tu equipo','greeting':'Hola {{RECIPIENT_LABEL}},',
                  'blocks':[{'kind':'paragraph','text':'Hay una comunicación tributaria disponible para la gestión administrativa de {{ORGANIZATION_NAME}}.'},
                            {'kind':'paragraph','text':'Podés consultar el detalle para organizar las tareas del área de Administración.'}],
                  'cta_label':'Consultar comunicación','footer':'ARCA · Comunicaciones','risk_signals':['Aviso inesperado','Identidad aparente del organismo','Acción propuesta en un enlace']}}
            return Response({'choices':[{'message':{'content':json.dumps(result,ensure_ascii=False)}}]})
        raise AssertionError('Intento de red externa no simulado')
    def fetch(url,roots,*args,**kwargs):
        counts['publication_fetches']+=1
        assert urlsplit(url).hostname!='untrusted.example'
        match=re.search(r'/qa-catalogo/([a-f0-9-]+)/(old|new)/',url)
        if match:
            brand=ids[match[1]];stamp='2020-01-01' if match[2]=='old' else '2026-10-01'
            text=('En Argentina se detectó una campaña de phishing por correo electrónico que suplanta a '+brand+'. '
                  'El engaño presenta una supuesta comunicación administrativa de la marca. '
                  'La técnica observada utiliza apariencia institucional para lograr confianza. '
                  'La señal de alerta es el pedido inesperado de datos por un enlace.')
            html='<html><head><title>Publicación sintética QA</title><meta property="article:published_time" content="'+stamp+'"></head><body><article>'+text+'</article></body></html>'
        else:html='<html><title>Guía general sintética</title><article>'+('Recomendaciones generales sin un caso concreto acreditado. '*5)+'</article></html>'
        return {'url':url,'text':html,'sha256':hashlib.sha256(html.encode()).hexdigest()}
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        with psycopg.connect(target) as c:
            for f in sorted((a.root/'sql/schema').glob('*.sql')):
                if f.name.startswith('015_'):c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                c.execute(f.read_text(encoding='utf-8'))
            for f in sorted((a.root/'sql/views').glob('*.sql')):c.execute(f.read_text(encoding='utf-8'))
            for b in brands:
                c.execute('INSERT INTO brand_catalog(id,canonical_name,normalized_name,origin,scope,sector) VALUES(%s,%s,%s,%s,%s,%s)',
                  (b[0],b[1],normalized(b[1]),b[2],b[3],b[4]))
            oid,uid=uuid4(),uuid4()
            c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Institución QA descartable','Servicios')",(oid,))
            c.execute("INSERT INTO app_users(id,oidc_issuer,email) VALUES(%s,'qa-research','qa@example.invalid')",(uid,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'campaign_manager')",(uuid4(),uid,oid))
        env={'HOOKLIGHT_DATABASE_URL':target,'HOOKLIGHT_ENVIRONMENT':'production','HOOKLIGHT_SEARCH_PROVIDER':'brave',
             'BRAVE_SEARCH_API_KEY':'synthetic-not-a-secret','HOOKLIGHT_AI_PROVIDER':'groq','GROQ_API_KEY':'synthetic-not-a-secret'}
        failures=[];original_finish=worker.finish
        def finish_checked(brand,outcome):
            try:return original_finish(brand,outcome)
            except Exception as error:
                failures.append(type(error).__name__+': '+str(error))
                raise
        with patch.dict(os.environ,env),patch('urllib.request.urlopen',side_effect=http),patch('app.phishing_research.fetch_public',side_effect=fetch),patch.object(worker,'finish',side_effect=finish_checked):
            for _ in brands:
                step=worker.process_one();assert step['status']=='pending_human_review',(step,failures);steps.append(step)
            assert worker.process_one()['status']=='idle'
            checks+=['all_catalog_brands_processed','brave_adapter_simulated','publication_domain_content_date_verified','groq_adapter_simulated',
                     'pending_paraphrases_saved','no_duplicate_work_before_next_due']
            principal=AuthPrincipal(str(uid),'qa@example.invalid',str(oid),'QA','campaign_manager',False)
            arca=next(b for b in brands if b[1]=='ARCA')
            request=CampaignGenerationRequest(organization=OrganizationContext(company_name='Organización QA de Mendoza',industry='Servicios',
                authorized_brand_names=['ARCA'],system_names=['ARCA'],preferred_brand_name='ARCA'),
                participant=ParticipantContext(first_name='Persona QA',email='persona@example.invalid',area='Administración',role='Analista'),
                campaign=CampaignContext(contextual_generation=True))
            with research_cursor(principal,read_only=True) as cur:
                assert select_reference(cur,principal,{'id':arca[0],'canonical_name':'ARCA','origin':'Argentina','scope':'Nacional'},request) is None
                report=coverage(cur)
            campaign=generate_researched_content(request,None,'online')
            assert campaign.research_generation['basis']=='generic_educational' and campaign.requires_human_approval
            checks+=['common_selector_excludes_all_pending','online_generation_keeps_generic_educational','editorial_review_still_required',
                     'selection_policy_latest_approved_case_v1']
            with worker.worker_cursor() as cur:
                for table in ('brand_reference_reviews','campaign_revision_reviews','campaign_deliveries'):
                    cur.execute('SELECT has_table_privilege(current_user,%s,\'INSERT\') allowed',(table,));assert not cur.fetchone()['allowed']
                for statement in ('INSERT INTO brand_reference_reviews DEFAULT VALUES','INSERT INTO campaign_deliveries DEFAULT VALUES'):
                    try:
                        with cur.connection.transaction():cur.execute(statement)
                    except psycopg.Error as exc:assert exc.sqlstate=='42501'
                    else:raise AssertionError('Machine gained review/delivery privileges')
                cur.execute('SELECT document FROM brand_phishing_references LIMIT 1')
                forged=cur.fetchone()['document'];forged.update(reference_id=str(uuid4()),verification='human_reviewed',
                    reviewed_by=str(uid),reviewed_at=datetime.now(timezone.utc).isoformat(),review_notes='Intento ficticio prohibido.')
                try:
                    with cur.connection.transaction():
                        cur.execute("INSERT INTO brand_phishing_references(id,brand_id,content_hash,document,created_by,ingestion_origin) VALUES(%s,%s,%s,%s::jsonb,NULL,'catalog_research')",
                            (forged['reference_id'],forged['brand_id'],'f'*64,json.dumps(forged)))
                except psycopg.Error as exc:assert exc.sqlstate in {'42501','23514'}
                else:raise AssertionError('Machine inserted human_reviewed')
                try:
                    with cur.connection.transaction():cur.execute("UPDATE brand_catalog_research_runs SET error_code='rewritten' WHERE status='pending_human_review'")
                except psycopg.Error as exc:assert exc.sqlstate=='23514'
                else:raise AssertionError('Machine rewrote completed attempt history')
            checks+=['worker_role_cannot_approve','worker_role_cannot_deliver','worker_cannot_insert_forged_human_reviewed','completed_attempt_history_immutable']
            with psycopg.connect(target,row_factory=dict_row) as c:
                rows=c.execute('SELECT document,created_by,ingestion_origin FROM brand_phishing_references').fetchall()
                assert len(rows)==len(brands)
                for row in rows:
                    ref=CuratedReference.model_validate(row['document'])
                    assert ref.verification=='documented' and ref.reviewed_by is None and row['created_by'] is None
                    assert ref.sources[0].published_on.isoformat()=='2026-10-01'
                    assert row['ingestion_origin']=='catalog_research'
                    assert 'excerpt' not in row['document']['sources'][0] and 'evidence' not in row['document']['features'][0]
                assert c.execute('SELECT count(*) n FROM brand_reference_reviews').fetchone()['n']==0
                assert c.execute('SELECT count(*) n FROM campaign_deliveries').fetchone()['n']==0
                new_id=uuid4();ids[str(new_id)]='Marca nueva sintética';public['Marca nueva sintética']={'id':str(new_id),'name':'Marca nueva sintética'}
                c.execute("INSERT INTO brand_catalog(id,canonical_name,normalized_name,origin,scope) VALUES(%s,'Marca nueva sintética','marca nueva sintetica','Argentina','Nacional')",(new_id,))
            new=worker.process_one();assert new['brand_id']==str(new_id) and new['status']=='pending_human_review'
            checks+=['latest_publication_selected_before_persisting','country_and_email_gate_preserved','no_copied_html_text_or_logos',
                     'new_catalog_brand_inherits_worker_queue']
            # Claim fencing, crash recovery and idempotent content on a repeated attempt.
            with psycopg.connect(target) as c:c.execute('UPDATE brand_research_enrollment SET next_research_at=now() WHERE brand_id=%s',(arca[0],))
            first=worker.claim();assert first['id']==arca[0] and worker.claim() is None
            with psycopg.connect(target) as c:c.execute("UPDATE brand_research_enrollment SET lease_until=now()-interval '1 second' WHERE brand_id=%s",(arca[0],))
            replacement=worker.claim();assert replacement['id']==arca[0] and replacement['lease_token']!=first['lease_token']
            assert worker.finish(first,{'status':'generic','reference':None})['status']=='lease_lost'
            retry=worker.finish(replacement,worker.investigate(replacement));assert retry['status']=='pending_human_review'
            with psycopg.connect(target) as c:
                assert c.execute('SELECT count(*) FROM brand_phishing_references WHERE brand_id=%s',(arca[0],)).fetchone()[0]==1
                c.execute('UPDATE brand_research_enrollment SET next_research_at=now() WHERE brand_id=%s',(arca[0],))
            with patch.object(worker,'investigate',side_effect=RuntimeError('synthetic provider unavailable')):
                assert worker.process_one()['status']=='failed'
            assert worker.process_one()['status']=='idle'
            checks+=['claims_exclusive_across_instances','expired_lease_recoverable','stale_claim_cannot_persist',
                     'repeated_publication_deduplicated','provider_failure_records_retry_without_approval']
            # LOCAL blocks even with keys, and performs no DB/network work.
            with patch.dict(os.environ,HOOKLIGHT_ENVIRONMENT='local'),patch.object(worker,'claim') as claim:
                assert worker.process_one()['status']=='disabled';claim.assert_not_called()
            checks+=['local_block_before_any_io']
        with psycopg.connect(source) as c:
            c.read_only=True;assert before==snapshot(c)
        checks+=['existing_local_database_unchanged']
        a.output.mkdir(parents=True,exist_ok=True)
        result={'result':'PASS','simulation':True,'catalog_brands':len(brands),'pending_human_review':len(steps),
                'new_brand_pending':1,'human_reviewed':0,'reference_review_decisions':0,'sends':0,'counts':counts,
                'selection_policy':'latest-approved-case-v1','checks':checks,'coverage_totals':report['totals']}
        (a.output/'server-simulation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(result,ensure_ascii=False))
    finally:
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s',(name,))
            c.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(name)))


if __name__=='__main__':main()
