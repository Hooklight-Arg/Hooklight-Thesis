"""Incremental A-G evidence in a disposable database; never existing campaigns."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row,tuple_row


def snapshot(connection):
    result={}
    with connection.cursor(row_factory=tuple_row) as cursor:
        for name, in cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").fetchall():
            if name=='simulation_workbook_sync':continue
            rows=cursor.execute(sql.SQL('SELECT to_jsonb(t)::text FROM {} t ORDER BY 1').format(sql.Identifier(name))).fetchall()
            result[name]={'count':len(rows),'sha256':hashlib.sha256('\n'.join(r[0] for r in rows).encode()).hexdigest()}
    return result


def denied(c, statement, args=(), code=None):
    try:
        with c.transaction():c.execute(statement,args)
    except psycopg.Error as error:
        if code:assert error.sqlstate==code,(error.sqlstate,str(error))
        return
    raise AssertionError('Unexpected SQL permission')


def block_a(c, root):
    from app.research_contracts import PhishingReference,ResearchSource,VerifiedFeature,evidence_hash
    from datetime import datetime,timezone
    oid,other,uid,brand,eid,participant=[uuid4() for _ in range(6)]
    for org in (oid,other):c.execute("INSERT INTO organizations(id,name,industry) VALUES(%s,'Institución sintética investigación','Education')",(org,))
    c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','research@example.org','Research QA')",(uid,))
    c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'campaign_manager')",(uuid4(),uid,oid))
    c.execute("INSERT INTO brand_catalog(id,canonical_name,normalized_name) VALUES(%s,'Marca sintética','marca sintetica')",(brand,))
    authorization=uuid4()
    c.execute("""INSERT INTO organization_authorizations(id,organization_id,authority_first_name,authority_last_name,authority_role,authority_email,
        authorized_scope,allowed_start_date,allowed_end_date,notes) VALUES(%s,%s,'Ana','Sintética','Dirección','research@example.org',
        'simulacion_controlada_de_phishing',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days','Concientización preventiva')""",(authorization,oid))
    c.execute("""INSERT INTO intake_submissions(id,organization_id,contact_name,contact_role,contact_email,payload,processing_status,operator_review_status)
        VALUES(%s,%s,'Ana Sintética','Dirección','research@example.org','{}','completed','approved')""",(authorization,oid))
    c.execute("INSERT INTO campaigns(id,name,organization_id,authorization_id,is_active,status,start_date,end_date) VALUES('research-qa','Investigación QA',%s,%s,false,'draft',NOW()-INTERVAL '1 day',NOW()+INTERVAL '30 days')",(oid,authorization))
    c.execute("INSERT INTO campaign_emails(id,organization_id,campaign_id,name,scenario,origin) VALUES(%s,%s,'research-qa','Aviso','Aviso','explicit')",(eid,oid))
    source=ResearchSource(title='Reporte sintético',publisher='Fuente sintética',url='https://example.org/report',final_url='https://example.org/report',
        retrieved_at=datetime.now(timezone.utc),content_sha256='a'*64,excerpt='Correo tributario. Usa autoridad. Verificar remitente.')
    ref=PhishingReference(reference_id=uuid4(),brand_id=brand,documented_brand='Marca sintética',country='Argentina',title='Reporte',
        summary='Caso de prueba',verification='documented',sources=(source,),features=tuple(VerifiedFeature(key=k,kind=k,description=q,source_index=0,evidence=q)
        for k,q in [('scenario','Correo tributario'),('technique','Usa autoridad'),('warning','Verificar remitente')]))
    args=(ref.reference_id,brand,evidence_hash(ref),ref.model_dump_json(),uid)
    insert='INSERT INTO brand_phishing_references(id,brand_id,content_hash,document,created_by) VALUES(%s,%s,%s,%s::jsonb,%s)'
    c.execute('SET LOCAL ROLE hooklight_rls_runtime')
    c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(oid),))
    denied(c,insert,args,'42501')
    c.execute("SELECT set_config('hooklight.actor_user_id',%s,true),set_config('hooklight.token_kind','user',true)",(str(uid),))
    c.execute(insert,args)
    denied(c,insert,args,'23505')
    denied(c,'UPDATE brand_phishing_references SET document=document',(), '42501')
    denied(c,'DELETE FROM brand_phishing_references',(),'42501')
    runid=uuid4()
    c.execute('''INSERT INTO brand_research_runs(id,organization_id,campaign_id,email_id,brand_id,actor_user_id,request_hash,idempotency_key,cache_key,status,expires_at)
        VALUES(%s,%s,'research-qa',%s,%s,%s,%s,%s,%s,'generic',NOW()+INTERVAL '1 day')''',(runid,oid,eid,brand,uid,'b'*64,uuid4(),'c'*64))
    c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(other),))
    assert c.execute('SELECT count(*) FROM brand_research_runs').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM brand_phishing_references').fetchone()[0]==0
    c.execute('RESET ROLE')
    denied(c,'UPDATE brand_phishing_references SET document=document',(),'23514')
    denied(c,insert,(uuid4(),uuid4(),'d'*64,json.dumps({**ref.model_dump(mode='json'),'reference_id':str(uuid4())}),uid),'23514')
    from app.domain_contracts import Revision,Artifact,Content,Recipient,RecipientSet,document_hash
    from app.research_contracts import RevisionResearchEvidence
    from app.campaign_revisions import _insert_revision
    from app.research_repository import bind_research
    c.execute("INSERT INTO participants(id,name,first_name,email,organization_id,intake_submission_id,consent) VALUES(%s,'Persona sintética','Persona','research-recipient@example.org',%s,%s,true)",(participant,oid,authorization))
    c.execute("SELECT set_config('hooklight.organization_id',%s,true)",(str(oid),))
    recipient=Recipient(participant_id=participant,address='research-recipient@example.org')
    recipients=RecipientSet(organization_id=oid,campaign_id='research-qa',email_id=eid,recipient_set_id=uuid4(),version=1,basis='explicit',recipients=(recipient,))
    c.execute('''INSERT INTO campaign_email_recipient_sets(id,version,organization_id,campaign_id,email_id,basis,content_hash,document,provenance)
        VALUES(%s,1,%s,'research-qa',%s,'explicit',%s,%s::jsonb,'explicit_selection')''',
        (recipients.recipient_set_id,oid,eid,document_hash('recipient_set',recipients),recipients.model_dump_json()))
    c.execute('''INSERT INTO campaign_email_recipient_members(set_id,set_version,organization_id,campaign_id,email_id,participant_id,position,address,recipient_type,document)
        VALUES(%s,1,%s,'research-qa',%s,%s,1,'research-recipient@example.org','individual',%s::jsonb)''',
        (recipients.recipient_set_id,oid,eid,participant,recipient.model_dump_json()))
    def revision(number, policy=False):
        rid,aid=uuid4(),uuid4()
        content=Content(subject='Aviso',sender_name='Hooklight',sender_email='notice@example.org',public_origin='http://127.0.0.1:8010',
            html_body='<html><body>Aviso</body></html>',landing_html='<html><body>Educación</body></html>')
        document=Revision(organization_id=oid,campaign_id='research-qa',email_id=eid,revision_id=rid,number=number,origin='offline_fallback',
            artifacts=(Artifact(artifact_id=aid,recipient=Recipient(participant_id=participant,address='research-recipient@example.org'),content=content),))
        evidence=RevisionResearchEvidence(organization_id=oid,campaign_id='research-qa',email_id=eid,revision_id=rid,artifact_id=aid,
            generation_mode='offline',basis='generic_educational',template_id='local',template_version=1,template_hash='e'*64,reason='Sin investigación')
        info={'artifacts':{str(aid):{'research_evidence':evidence.model_dump(mode='json'),'research_evidence_hash':evidence_hash(evidence)}}} if policy else {}
        if policy:info['research_policy']='hooklight.documented-phishing.v1'
        with c.cursor(row_factory=dict_row) as cur:_insert_revision(cur,document,info=info,project=False)
        c.execute("INSERT INTO campaign_revision_recipient_sets(organization_id,campaign_id,email_id,revision_id,set_id,set_version) VALUES(%s,'research-qa',%s,%s,%s,1)",
            (oid,eid,rid,recipients.recipient_set_id))
        return evidence
    old=revision(1)
    try:
        with c.transaction():
            with c.cursor(row_factory=dict_row) as cur:bind_research(cur,old)
    except psycopg.errors.CheckViolation:pass
    else:raise AssertionError('Historical attribution permitted')
    new=revision(2,True)
    try:
        with c.transaction():c.execute('SET CONSTRAINTS research_revision_complete IMMEDIATE')
    except psycopg.errors.CheckViolation:pass
    else:raise AssertionError('Incomplete reference manifest permitted')
    with c.cursor(row_factory=dict_row) as cur:bind_research(cur,new)
    c.execute('SET CONSTRAINTS ALL IMMEDIATE')
    denied(c,'UPDATE campaign_revision_reference_bindings SET document=document',(),'23514')
    assert all(a and b for a,b in c.execute("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE relname=ANY(%s)",
        (['brand_phishing_references','brand_research_runs','campaign_revision_reference_bindings'],)))
    return ['public_reference_requires_human_actor_membership','shared_evidence_no_brand_creation','reference_hash_uniqueness',
        'reference_immutable_even_privileged','tenant_runs_isolated','FORCE_RLS','legacy_zero_attribution',
        'historical_binding_rejected','new_revision_evidence_completeness','binding_immutable','catalog_FK_and_scope_checks']


def block_b(target):
    from unittest.mock import patch
    from app.auth import AuthPrincipal
    from app.research_service import research_email,load_research,ResearchInput
    from app.research_contracts import PhishingReference
    from app.operator_repository import OperatorRepositoryError
    with psycopg.connect(target,row_factory=dict_row) as c:
        row=c.execute("SELECT e.id::text,e.organization_id::text,u.id::text AS user_id,b.id::text AS brand_id FROM campaign_emails e CROSS JOIN app_users u CROSS JOIN brand_catalog b LIMIT 1").fetchone()
        c.execute("INSERT INTO company_systems(id,organization_id,brand_id,submitted_name,normalized_submitted_name,approval_status) VALUES(%s,%s,%s,'Marca sintética','marca sintetica','approved')",(uuid4(),row['organization_id'],row['brand_id']))
        c.execute("UPDATE organization_authorizations SET authorized_brand_names='Marca sintética'")
        ref=PhishingReference.model_validate(c.execute('SELECT document FROM brand_phishing_references LIMIT 1').fetchone()['document'])
        protected={n:entry for n,entry in snapshot(c).items() if n not in {'brand_research_runs','security_audit_logs','brand_phishing_references'}}
    actor=AuthPrincipal(row['user_id'],'research@example.org',row['organization_id'],'Sintética','campaign_manager',False)
    command=ResearchInput(brand_id=row['brand_id'],idempotency_key=uuid4())
    with patch('app.auth.resolve_session_membership',return_value=actor),patch('app.research_service.investigate',return_value={'reference':ref,'queries':1,'status':'documented','reason':'Caso sintético'}) as external:
        first=research_email(actor,'research-qa',row['id'],command)
        assert first['basis']=='documented_case' and first['reference_hash']
        assert research_email(actor,'research-qa',row['id'],command)['replayed']
        cached=research_email(actor,'research-qa',row['id'],ResearchInput(brand_id=row['brand_id'],idempotency_key=uuid4()))
        assert cached['cached'] and cached['queries']==0 and external.call_count==1
        assert load_research(actor,'research-qa',row['id'])['research']
        assert external.call_count==1
        try:research_email(actor,'research-qa',row['id'],ResearchInput(brand_id=row['brand_id'],idempotency_key=command.idempotency_key,refresh=True))
        except OperatorRepositoryError as error:assert error.status_code==409
        else:raise AssertionError('Changed replay accepted')
    with patch('app.auth.resolve_session_membership',return_value=actor),patch('app.research_service.investigate',return_value={'reference':None,'queries':0,'status':'generic','reason':'Sin evidencia'}):
        generic=research_email(actor,'research-qa',row['id'],ResearchInput(brand_id=row['brand_id'],idempotency_key=uuid4(),refresh=True))
        assert generic['basis']=='generic_educational' and 'reference' not in generic
    with psycopg.connect(target) as c:
        current=snapshot(c)
        assert {n:current[n] for n in protected}==protected
    return ['research_durable_replay_NO_duplicate_provider','research_cache_no_additional_queries','research_reads_NO_provider',
        'changed_replay_rejected','insufficient_generic_NO_source','research_NO_revision_approval_delivery_event']


def block_d(target,live_brand=None,root=None):
    from unittest.mock import patch
    from app.auth import AuthPrincipal
    from app.campaign_emails import create_campaign_email,EmailCreateInput
    from app.campaign_recipients import replace_email_recipients,RecipientSelectionInput
    from app.campaign_revisions import append_email_revision,RevisionGenerateInput,load_email_revision
    from app.research_contracts import PhishingReference,evidence_hash
    with psycopg.connect(target,row_factory=dict_row) as c:
        row=c.execute("SELECT u.id::text AS uid,c.organization_id::text AS oid,b.id::text AS bid,p.id::text AS pid FROM app_users u CROSS JOIN campaigns c CROSS JOIN brand_catalog b CROSS JOIN participants p LIMIT 1").fetchone()
        ref=PhishingReference.model_validate(c.execute('SELECT document FROM brand_phishing_references LIMIT 1').fetchone()['document'])
        if live_brand:
            c.execute('''INSERT INTO brand_catalog(id,canonical_name,normalized_name,sector,local_context,official_website,official_source)
                VALUES(%s,%s,%s,%s,%s,%s,%s)''',tuple(live_brand.get(k) for k in ('id','canonical_name','normalized_name','sector','local_context','official_website','official_source')))
            row['bid']=str(live_brand['id'])
            c.execute('''INSERT INTO company_systems(id,organization_id,brand_id,submitted_name,normalized_submitted_name,effective_context,approval_status)
                VALUES(%s,%s,%s,%s,%s,%s,'approved')''',(uuid4(),row['oid'],row['bid'],live_brand['canonical_name'],live_brand['normalized_name'],live_brand['local_context']))
            c.execute('UPDATE organization_authorizations SET authorized_brand_names=%s',(live_brand['canonical_name']+', Marca sintética',))
    actor=AuthPrincipal(row['uid'],'research@example.org',row['oid'],'Sintética','campaign_manager',False)
    name=live_brand['canonical_name'] if live_brand else 'Marca sintética'
    eid=create_campaign_email(actor,'research-qa',EmailCreateInput(name='Aviso '+name,scenario='Aviso tributario '+name,idempotency_key=uuid4()))['email']['email_id']
    scope=replace_email_recipients(actor,'research-qa',eid,RecipientSelectionInput(expected_version=1,basis='explicit',participant_ids=(row['pid'],),idempotency_key=uuid4()))
    if live_brand:
        from app.research_service import research_email,ResearchInput
        cache_path=root/'evidence'/'real-reference-tax.json'
        if cache_path.exists():
            ref=PhishingReference.model_validate(json.loads(cache_path.read_text())['reference'])
            assert str(ref.brand_id)==row['bid']
            from app.research_repository import research_cursor,save_reference
            with research_cursor(actor) as cursor:save_reference(cursor,actor,ref)
        else:
            result=research_email(actor,'research-qa',eid,ResearchInput(brand_id=row['bid'],idempotency_key=uuid4(),refresh=True))
            assert result['basis']=='documented_case',result
            ref=PhishingReference.model_validate(result['reference'])
            cache_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    command=RevisionGenerateInput(expected_version=scope['email_version'],idempotency_key=uuid4(),generation_strategy='online',brand_id=row['bid'],
        reference_id=ref.reference_id,reference_hash=evidence_hash(ref),required_provider='groq')
    class Provider:
        def generate_json(self,prompt,**kwargs):
            assert 'documented_case' in prompt and 'research-recipient@example.org' not in prompt
            return {'content':{'template_id':'administrative','subject':'Aviso tributario Marca sintética','greeting':'Hola {{RECIPIENT_LABEL}},',
                'preheader':'Comunicación administrativa','blocks':[{'kind':'paragraph','text':'Hay un aviso tributario de Marca sintética para {{ORGANIZATION_NAME}}.'}],
                'cta_label':'Consultar aviso','footer':'Notificaciones','risk_signals':['Comunicación inesperada desde un enlace']},
                'adaptations':[{'feature_key':'scenario','component':'body','action':'recreated','explanation':'Aviso tributario recreado sin deuda ni importe.',
                    'rendered_excerpt':'aviso tributario'}]}
    from app.ai_provider import get_ai_provider
    actual_provider=get_ai_provider() if live_brand else Provider()
    with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq'),patch('app.auth.resolve_session_membership',return_value=actor),patch('app.research_generation.get_ai_provider',return_value=actual_provider) as provider:
        first=append_email_revision(actor,'research-qa',eid,command)
        assert first['review']=='unreviewed' and first['execution_selection'] is None
        assert append_email_revision(actor,'research-qa',eid,command)['replayed'] and provider.call_count==1
        from app.campaign_reviews import review_revision,RevisionReviewInput
        approver_id=uuid4()
        with psycopg.connect(target) as c:
            c.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name) VALUES(%s,'hooklight-local','approver-research@example.org','Approver QA')",(approver_id,))
            c.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES(%s,%s,%s,'approver')",(uuid4(),approver_id,row['oid']))
        approver=AuthPrincipal(str(approver_id),'approver-research@example.org',row['oid'],'Sintética','approver',False)
        with patch('app.auth.resolve_session_membership',return_value=approver):
            decision=review_revision(approver,'research-qa',eid,first['revision_id'],RevisionReviewInput(expected_version=first['email_version'],
                idempotency_key=uuid4(),revision_hash=first['content_hash'],decision='approved',notes='Caso sintético revisado'))
        offline=append_email_revision(actor,'research-qa',eid,RevisionGenerateInput(expected_version=decision['email_version'],idempotency_key=uuid4(),
            parent_revision_id=first['revision_id'],parent_revision_hash=first['content_hash'],generation_strategy='offline',brand_id=row['bid']))
        assert provider.call_count==1
    one=load_email_revision(actor,'research-qa',eid,first['revision_id'])
    two=load_email_revision(actor,'research-qa',eid,offline['revision_id'])
    e1=next(iter(one['generation_info']['artifacts'].values()))['research_evidence']
    e2=next(iter(two['generation_info']['artifacts'].values()))['research_evidence']
    assert e1['basis']=='documented_case' and e2['basis']=='generic_educational' and e2['reference_id'] is None
    with psycopg.connect(target) as c:
        assert c.execute('SELECT count(*) FROM campaign_revision_reference_bindings WHERE email_id=%s',(eid,)).fetchone()[0]==2
        assert c.execute('SELECT count(*) FROM campaign_deliveries').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM campaign_revision_reviews').fetchone()[0]==1
        assert str(c.execute('SELECT revision_id FROM campaign_revision_reviews').fetchone()[0])==first['revision_id']
    return ['same_Email_new_immutable_online_offline_revisions','Groq_structured_case_recreation_and_local_bindings',
        'revision_replay_NO_provider','OFFLINE_NO_web_NO_Groq_NO_case_attribution','exact_reference_hash_binding_per_artifact','generation_NO_approval_selection_delivery',
        'B07_exact_documented_revision_approval_not_replaced_by_regeneration']


def block_f(target,root,real_mailpit=False,email_name='Aviso Marca sintética'):
    from unittest.mock import patch
    from contextlib import nullcontext
    from datetime import datetime,timedelta,timezone
    from app.auth import AuthPrincipal
    from app.campaign_selections import preview_execution_selection,confirm_execution_selection,SelectionPreviewInput,SelectionConfirmInput
    from app.campaign_manifest_schedule import preview_manifest_schedule,confirm_manifest_schedule,ManifestScheduleInput,ManifestScheduleConfirmInput,load_manifest_schedule
    from app.campaign_execution import preview_execution_activation,activate_manifest_execution,ExecutionActivationInput,claim_manifest_execution,dispatch_manifest_execution,ExecutionDispatchInput,mailpit_preflight
    from app.local_tracking import record_local_tracking_event,safe_local_landing_html
    from app.research_reporting import load_delivery_learning
    from app.operator_repository import close_campaign_results
    from app.final_report import load_campaign_final_report,build_campaign_final_report_pdf
    from app.campaign_scheduler import LOCAL_TIMEZONE
    with psycopg.connect(target,row_factory=dict_row) as c:
        row=c.execute("SELECT e.id::text AS eid,e.organization_id::text AS oid,u.id::text AS uid FROM campaign_emails e CROSS JOIN app_users u WHERE e.name=%s AND u.email='research@example.org'",(email_name,)).fetchone()
        au=c.execute("SELECT id::text FROM app_users WHERE email='approver-research@example.org'").fetchone()['id']
    actor=AuthPrincipal(row['uid'],'research@example.org',row['oid'],'Sintética','campaign_manager',False)
    approver=AuthPrincipal(au,'approver-research@example.org',row['oid'],'Sintética','approver',False)
    eid=row['eid'];cid='research-qa'
    with patch('app.auth.resolve_session_membership',return_value=actor):
        preview=preview_execution_selection(actor,cid,SelectionPreviewInput(email_ids=(eid,)))
        assert preview['can_confirm'],preview
        selection=confirm_execution_selection(actor,cid,SelectionConfirmInput(email_ids=(eid,),selection_id=preview['selection']['selection_id'],
            selection_hash=preview['selection_hash'],preview_hash=preview['preview_hash'],expected_version=preview['expected_version'],idempotency_key=uuid4()))
        manifest=selection['selection'];tomorrow=(datetime.now(LOCAL_TIMEZONE)+timedelta(days=1)).date()
        base=ManifestScheduleInput(selection_id=manifest['selection_id'],selection_version=manifest['version'],selection_hash=manifest['content_hash'],
            expected_version=load_manifest_schedule(actor,cid)['expected_version'],allowed_start_date=tomorrow,allowed_end_date=tomorrow,
            randomization_seed='research-acceptance')
        preview=preview_manifest_schedule(actor,cid,base)
        schedule=confirm_manifest_schedule(actor,cid,ManifestScheduleConfirmInput(**base.model_dump(),preview_hash=preview['preview_hash'],idempotency_key=uuid4()))
    with patch('app.auth.resolve_session_membership',return_value=approver):
        preview=preview_execution_activation(approver,cid)
        activation=ExecutionActivationInput(**{k:preview[k] for k in ('schedule_id','schedule_version','schedule_hash','selection_id','selection_hash','expected_version','preview_hash')},
            confirmation='ACTIVAR',idempotency_key=uuid4())
        activate_manifest_execution(approver,cid,activation)
        due=schedule['schedule']['items'][0]['scheduled_at']
        # Clock override is in this disposable DB only, NEVER hooklight_app.
        with psycopg.connect(target) as c:
            c.execute(sql.SQL("CREATE OR REPLACE FUNCTION hooklight_execution_now() RETURNS TIMESTAMPTZ LANGUAGE sql VOLATILE SECURITY INVOKER AS {}")
                .format(sql.Literal("SELECT '"+due+"'::timestamptz")))
        if real_mailpit:mailpit_preflight()
        claimed=claim_manifest_execution(approver,cid)
        assert claimed['delivery']=='claimed',claimed
        transport=nullcontext() if real_mailpit else patch('app.email_transport.capture_email_in_mailpit',return_value={'captured':True})
        with transport:
            result=dispatch_manifest_execution(approver,ExecutionDispatchInput(**claimed['unit']))
        assert result['delivery']=='sent',result
    did=result['delivery_id']
    assert record_local_tracking_event(did,'open')
    assert record_local_tracking_event(did,'click')
    learning=load_delivery_learning(did,cid)
    assert learning['basis']=='documented_case' and learning['documented_brand']
    html=safe_local_landing_html('UNTRUSTED_PROVIDER',cid,did)
    assert 'Basado en caso documentado' in html and 'UNTRUSTED_PROVIDER' not in html and 'research-recipient@example.org' not in html
    (root/'evidence'/'awareness.html').write_text(html,encoding='utf-8')
    close_campaign_results(approver,cid,'Prueba sintética de investigación completada.')
    report=load_campaign_final_report(cid,approver)
    references=report.metrics['research_references']
    assert len(references)==1 and references[0]['revision_number']==1 and references[0]['basis']=='documented_case'
    assert report.metrics['emails'][0]['revisions'][0]['number']==1
    pdf=build_campaign_final_report_pdf(report)
    (root/'evidence'/'research-report.pdf').write_bytes(pdf)
    return ['B08_B09_B10_exact_approved_revision_not_latest','signed_tracking_open_click','public_learning_exact_delivery_NO_private_identifiers',
        'B11_metrics_reference_of_executed_revision','PDF_executed_case_sources_features_signals',
        'real_Mailpit_preflight_capture' if real_mailpit else 'fake_transport_only']


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--block',default='A');args=parser.parse_args()
    sys.path.insert(0,str(args.root/'api'))
    assert os.environ.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','false')=='false'
    source=os.environ['HOOKLIGHT_DATABASE_URL'];config=conninfo_to_dict(source)
    admin=make_conninfo(**{**config,'dbname':'postgres'});dbname='hooklight_qa_research_'+uuid4().hex[:12]
    target=make_conninfo(**{**config,'dbname':dbname})
    with psycopg.connect(source) as c:before=snapshot(c)
    live_brand=None
    if args.block=='G':
        with psycopg.connect(source,row_factory=dict_row) as c:
            live_brand=c.execute("SELECT id,canonical_name,normalized_name,sector,local_context,official_website,official_source FROM brand_catalog WHERE normalized_name='arca'").fetchone()
        assert live_brand,'G requires ARCA from the existing Excel/PostgreSQL catalog'
    os.environ.update(HOOKLIGHT_MODE='local_safe',HOOKLIGHT_ENVIRONMENT='local',HOOKLIGHT_PUBLIC_BASE_URL='',HOOKLIGHT_LOCAL_BASE_URL='http://127.0.0.1:8010',
        HOOKLIGHT_EMAIL_TRANSPORT='mailpit',HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED='false')
    output=args.root/'evidence';output.mkdir(exist_ok=True)
    checks=[]
    try:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(dbname)))
        with psycopg.connect(target) as c:
            for path in sorted((args.root/'sql/schema').glob('*.sql')):
                if path.name.startswith('015_'):c.execute('ALTER TABLE ai_campaign_drafts ADD COLUMN variant_number SMALLINT')
                c.execute(path.read_text(encoding='utf-8'))
            for path in sorted((args.root/'sql/views').glob('*.sql')):c.execute(path.read_text(encoding='utf-8'))
            checks+=block_a(c,args.root)
        if args.block!='A':
            os.environ['HOOKLIGHT_DATABASE_URL']=target
            checks+=block_b(target)
        if args.block in ('D','E','F','G'):checks+=block_d(target,live_brand,args.root)
        if args.block in ('F','G'):checks+=block_f(target,args.root,real_mailpit=args.block=='G',email_name='Aviso '+live_brand['canonical_name'] if live_brand else 'Aviso Marca sintética')
        with psycopg.connect(source) as c:
            after=snapshot(c);assert before==after,[t for t in before if before[t]!=after.get(t)]
        result={'block':args.block,'checks':checks,'real_tables_preserved':len(before),'real_groq_used':bool(live_brand),'real_mailpit_captures':int(bool(live_brand)),'external_sends':0}
        (output/('block-'+args.block+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
    except Exception:
        from app.ai_provider import provider_diagnostics
        diagnostics=provider_diagnostics()
        (output/'provider-last-failure.json').write_text(json.dumps(diagnostics,indent=2),encoding='utf-8')
        print(json.dumps({'provider_diagnostics':diagnostics}))
        raise
    finally:
        with psycopg.connect(admin,autocommit=True) as c:c.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(dbname)))


if __name__=='__main__':main()
