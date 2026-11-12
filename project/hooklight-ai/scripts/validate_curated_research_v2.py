"""Real PostgreSQL contracts in a disposable DB; fictitious decisions only."""
import argparse,json,os,sys
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.conninfo import conninfo_to_dict,make_conninfo


def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.root/'api'));sys.path.insert(0,str(a.root/'scripts'))
    from validate_phishing_research import block_a
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    name='hooklight_qa_curated_'+uuid4().hex[:10];admin=make_conninfo(**{**config,'dbname':'postgres'});target=make_conninfo(**{**config,'dbname':name})
    checks=[]
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        with psycopg.connect(target) as c:
            for file in sorted((a.root/'sql/schema').glob('*.sql')):
                if file.name.startswith('015_'):c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                c.execute(file.read_text(encoding='utf-8'))
            for file in sorted((a.root/'sql/views').glob('*.sql')):c.execute(file.read_text(encoding='utf-8'))
            checks+=block_a(c,a.root)
        os.environ['HOOKLIGHT_DATABASE_URL']=target
        from app.auth import AuthPrincipal
        from app.research_v2 import CuratedReference,PublicSource,PatternFeature,fingerprints
        from app.research_contracts import evidence_hash
        from app.research_repository import research_cursor,save_reference,select_reference
        from app.research_reviews import review_reference,ReferenceReviewInput
        from app.models import CampaignGenerationRequest,OrganizationContext,ParticipantContext
        from app.campaign_emails import create_campaign_email,EmailCreateInput
        from app.campaign_recipients import replace_email_recipients,RecipientSelectionInput
        from app.campaign_revisions import append_email_revision,RevisionGenerateInput
        from app.operator_repository import OperatorRepositoryError
        with psycopg.connect(target,row_factory=dict_row) as c:
            data=c.execute('SELECT u.id::text uid,m.organization_id::text oid,b.id::text bid,p.id::text pid FROM app_users u JOIN organization_memberships m ON m.user_id=u.id CROSS JOIN brand_catalog b CROSS JOIN participants p LIMIT 1').fetchone()
            c.execute("UPDATE brand_catalog SET canonical_name='BBVA Argentina',normalized_name='bbva argentina' WHERE id=%s",(data['bid'],))
            c.execute("UPDATE organization_authorizations SET authorized_brand_names='BBVA Argentina'")
            c.execute("INSERT INTO company_systems(id,organization_id,brand_id,submitted_name,normalized_submitted_name,effective_context,approval_status) VALUES(%s,%s,%s,'BBVA Argentina','bbva argentina','Comunicaciones operativas','approved')",(uuid4(),data['oid'],data['bid']))
            reviewer=uuid4();c.execute("INSERT INTO app_users(id,oidc_issuer,email) VALUES(%s,'hooklight-local','reviewer-fixture@example.invalid')",(reviewer,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'approver')",(uuid4(),reviewer,data['oid']))
        manager=AuthPrincipal(data['uid'],'research@example.org',data['oid'],'QA ficticia','campaign_manager',False)
        approver=AuthPrincipal(str(reviewer),'reviewer-fixture@example.invalid',data['oid'],'QA ficticia','approver',False)
        now=datetime.now(timezone.utc)
        src=PublicSource(title='Fixture de contrato',publisher='Fixture aislada',url='https://example.org/fixture',final_url='https://example.org/fixture',
            retrieved_at=now,published_on=None,date_status='not_stated',content_sha256='a'*64,paraphrase='Publicación ficticia para verificar contratos.',locator='normalized-text:0:10',text_fingerprints=fingerprints('Un texto fuente ficticio único con varias palabras para detectar copias literales.'))
        ref=CuratedReference(reference_id=uuid4(),brand_id=data['bid'],documented_brand='BBVA Argentina',country='Argentina',country_code='AR',channel='email',case_type='documented_case',
            title='Caso ficticio QA',summary='Aviso documental ficticio.',analysis_method='curated_paraphrase',sources=(src,),
            features=tuple(PatternFeature(key=k,kind=k,description=v,source_index=0,locator='normalized-text:0:10',witness_sha256='b'*64)
                for k,v in [('scenario','Comunicación documental.'),('technique','Suplantación.'),('warning','Origen inesperado.')]))
        with research_cursor(manager) as cur:save_reference(cur,manager,ref)
        request=CampaignGenerationRequest(organization=OrganizationContext(company_name='QA',industry='Comercio'),participant=ParticipantContext(first_name='QA',email='qa@example.invalid'))
        brand={'id':data['bid'],'canonical_name':'BBVA Argentina'}
        with research_cursor(manager) as cur:assert select_reference(cur,manager,brand,request) is None
        try:review_reference(manager,ref.reference_id,ReferenceReviewInput(reference_hash=evidence_hash(ref),decision='approved',notes='Fixture',idempotency_key=uuid4()))
        except OperatorRepositoryError as error:assert error.status_code==403
        else:raise AssertionError('Manager approved a case')
        cmd=ReferenceReviewInput(reference_hash=evidence_hash(ref),decision='approved',notes='Decisión ficticia sólo en DB descartable.',idempotency_key=uuid4())
        with patch('app.auth.resolve_session_membership',side_effect=lambda principal:principal):
            result=review_reference(approver,ref.reference_id,cmd)
            assert review_reference(approver,ref.reference_id,cmd)['replayed']
        with research_cursor(manager) as cur:
            selected=select_reference(cur,manager,brand,request)
            assert str(selected.reference_id)==result['approved_reference_id']
        checks+=['pending_never_selected','manager_cannot_approve_reference','human_review_append_only_and_idempotent','approved_case_selected']
        eid=create_campaign_email(manager,'research-qa',EmailCreateInput(name='Aviso BBVA Argentina',scenario='Comunicación BBVA Argentina',idempotency_key=uuid4()))['email']['email_id']
        scope=replace_email_recipients(manager,'research-qa',eid,RecipientSelectionInput(expected_version=1,basis='explicit',participant_ids=(data['pid'],),idempotency_key=uuid4()))
        class Provider:
            def generate_json(self,prompt,**kwargs):
                assert 'documented_case' in prompt
                return {'content':{'template_id':'document','subject':'BBVA Argentina · Comunicación documental','preheader':'Consulta disponible',
                    'greeting':'Hola {{RECIPIENT_LABEL}},','blocks':[{'kind':'paragraph','text':'Hay una comunicación documental para {{ORGANIZATION_NAME}}.'}],
                    'cta_label':'Consultar comunicación','footer':'BBVA Argentina · Notificaciones','risk_signals':['Origen inesperado']},
                    'adaptations':[{'feature_key':'scenario','component':'body','action':'recreated','explanation':'Adaptación ficticia.','rendered_excerpt':'comunicación documental'}]}
        generation=RevisionGenerateInput(expected_version=scope['email_version'],idempotency_key=uuid4(),brand_id=data['bid'],generation_strategy='online')
        with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq'),patch('app.research_generation.get_ai_provider',return_value=Provider()),patch('app.auth.resolve_session_membership',side_effect=lambda principal:principal):
            revision=append_email_revision(manager,'research-qa',eid,generation)
            assert append_email_revision(manager,'research-qa',eid,generation)['replayed']
        evidence=next(iter(revision['generation_info']['artifacts'].values()))['research_evidence']
        assert evidence['basis']=='documented_case' and evidence['reference_id']==str(selected.reference_id)
        assert revision['review']=='unreviewed' and revision['execution_selection'] is None
        assert evidence['visual_identity']['logo_sha256']
        with patch('app.auth.resolve_session_membership',side_effect=lambda principal:principal):
            review_reference(approver,ref.reference_id,ReferenceReviewInput(reference_hash=evidence_hash(ref),decision='withdrawn',notes='Retirada ficticia.',idempotency_key=uuid4(),expected_review_number=1))
        with research_cursor(manager) as cur:assert select_reference(cur,manager,brand,request) is None
        with psycopg.connect(target) as c:
            assert c.execute('SELECT count(*) FROM campaign_deliveries').fetchone()[0]==0
            assert c.execute('SELECT count(*) FROM campaign_revision_reviews').fetchone()[0]==0
        checks+=['real_db_generation_immutable_reference_binding','regeneration_idempotent','editorial_unreviewed_unselected','withdrawal_excludes_future_selection','no_deliveries_no_email_approval']
        # Catalog inheritance is exercised through a real INSERT, then rolled back.
        from app.research_catalog import coverage
        with psycopg.connect(target,row_factory=dict_row) as c:
            with c.transaction(force_rollback=True):
                new_id=uuid4()
                c.execute("INSERT INTO brand_catalog(id,canonical_name,normalized_name,origin,scope) VALUES(%s,'Marca nueva QA','marca nueva qa','Internacional','Global')",(new_id,))
                assert c.execute('SELECT attempts FROM brand_research_enrollment WHERE brand_id=%s',(new_id,)).fetchone()['attempts']==0
                report=coverage(c.cursor())
                item=next(b for b in report['brands'] if b['brand_id']==str(new_id))
                assert item['state']=='pending_discovery' and item['basis']=='generic_educational'
                assert item['policy']['international_pattern_allowed']
                assert report['totals']['catalog']==report['totals']['enrolled']
        with research_cursor(manager,read_only=True) as cur:
            assert coverage(cur)['totals']['catalog']==1
        checks+=['catalog_insert_automatically_enrolled','new_brand_generic_until_human_review','catalog_coverage_rls_read']
        # Review order deliberately opposes publication order; newest CASE wins.
        from datetime import date
        approved_ids=[]
        for year in (2025,2020):
            value=ref.model_dump(mode='json');value.update(reference_id=str(uuid4()),case_fingerprint=None)
            value['sources'][0].update(published_on=date(year,1,1).isoformat(),date_status='published',content_sha256=str(year)[-1]*64)
            value['sources'][0]['url']=value['sources'][0]['final_url']='https://example.org/fixture/'+str(year)
            candidate=CuratedReference.model_validate(value)
            with research_cursor(manager) as cur:save_reference(cur,manager,candidate)
            with patch('app.auth.resolve_session_membership',side_effect=lambda principal:principal):
                decision=review_reference(approver,candidate.reference_id,ReferenceReviewInput(reference_hash=evidence_hash(candidate),decision='approved',notes='Fixture de recencia en base descartable.',idempotency_key=uuid4()))
            approved_ids.append(decision['approved_reference_id'])
        with research_cursor(manager) as cur:assert str(select_reference(cur,manager,brand,request).reference_id)==approved_ids[0]
        checks+=['latest_case_beats_latest_review_in_postgresql']
        output={'result':'PASS','checks':checks,'real_references_approved':0,'external_provider_calls':0,'sends':0}
        (a.root/'evidence'/'postgres-v2.json').write_text(json.dumps(output,indent=2),encoding='utf-8');print(json.dumps(output))
    finally:
        os.environ['HOOKLIGHT_DATABASE_URL']=source
        with psycopg.connect(admin,autocommit=True) as c:
            c.execute('SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s',(name,))
            c.execute(sql.SQL('DROP DATABASE IF EXISTS {}').format(sql.Identifier(name)))


if __name__=='__main__':main()
