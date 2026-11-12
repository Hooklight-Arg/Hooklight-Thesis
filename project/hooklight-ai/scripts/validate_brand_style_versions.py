"""Public-reference provenance regression in disposable PG; fake HTTP/Groq."""
import os,sys,json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import psycopg
import validate_contextual_generation as prior
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics
previous=metrics.run_b11


def run(ctx):
    previous(ctx)
    from app.auth import AuthPrincipal
    from app.campaign_emails import create_campaign_email,EmailCreateInput
    from app.campaign_recipients import replace_email_recipients,RecipientSelectionInput
    from app.campaign_revisions import append_email_revision,RevisionGenerateInput,load_email_revision
    target=ctx['target']
    with psycopg.connect(target) as c:
        oid,cid=c.execute("SELECT organization_id::text,id FROM campaigns WHERE status='draft' AND execution_mode='local_safe' ORDER BY created_at DESC LIMIT 1").fetchone()
        brand=uuid4()
        c.execute("INSERT INTO brand_catalog(id,canonical_name,normalized_name,sector,approved_context,official_website) VALUES(%s,'ARCA','arca','Tributario','Avisos y comunicaciones tributarias','https://www.arca.gob.ar/') ON CONFLICT(normalized_name) DO NOTHING",(brand,))
        brand=c.execute("SELECT id FROM brand_catalog WHERE normalized_name='arca'").fetchone()[0]
        c.execute("INSERT INTO company_systems(id,organization_id,brand_id,submitted_name,normalized_submitted_name,sector,declared_usage,effective_context,approval_status) VALUES(%s,%s,%s,'ARCA','arca','Tributario','Consulta de avisos','Consulta de avisos','approved')",(uuid4(),oid,brand))
        c.execute("UPDATE organization_authorizations SET authorized_brand_names=concat_ws(', ',NULLIF(authorized_brand_names,''),'ARCA') WHERE id=(SELECT authorization_id FROM campaigns WHERE id=%s)",(cid,))
        protected=fixture.snapshot(c,['campaigns','campaign_deliveries','events','campaign_revision_reviews'])
    actor=AuthPrincipal(str(ctx['users']['platform_admin']),'platform_admin@example.com',oid,'Synthetic','platform_admin',False)
    eid=create_campaign_email(actor,cid,EmailCreateInput(name='Aviso ARCA',scenario='Aviso ARCA pendiente',idempotency_key=uuid4()))['email']['email_id']
    scope=replace_email_recipients(actor,cid,eid,RecipientSelectionInput(basis='all_authorized_snapshot',expected_version=1,idempotency_key=uuid4()))
    command=RevisionGenerateInput(expected_version=scope['email_version'],idempotency_key=uuid4(),required_provider='groq',recipient_set_id=scope['recipient_set']['document']['recipient_set_id'],
        recipient_set_version=scope['recipient_set']['document']['version'],recipient_set_hash=scope['recipient_set']['content_hash'])
    content='<html><head><title>ARCA</title><style>.brand{color:#008abc;font-family:Arial}</style></head><body><header>ARCA</header><section>Consulta de avisos y notificaciones públicas. Servicio de comunicaciones para consultar documentación y trámites de la entidad.</section><button>Consultar</button><footer>ARCA</footer></body></html>'
    def source(url,*args):return {'url':url,'text':content,'content_type':'text/html','sha256':'a'*64}
    class Provider:
        def generate_json(self,prompt):
            assert '#008abc' in prompt
            return {'scenario':'Aviso ARCA','subject':'Aviso ARCA','sender_name':'{{SIMULATED_SENDER}}','sender_email':'no-reply@mg.hooklight.org',
                'html_body':'<html><body><p>Hay un aviso de ARCA para {{ORGANIZATION_NAME}}.</p><a href="{{TRACKING_LINK}}">Consultar aviso</a><img src="{{OPEN_PIXEL}}" alt=""></body></html>',
                'landing_html':'<html><body>Ejercicio educativo.</body></html>','risk_signals':['Comunicación inesperada'],'ethical_notes':['Sin credenciales'],'requires_human_approval':True}
    with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq',HOOKLIGHT_BRAND_REFERENCES_ENABLED='true'),patch('app.brand_reference.fetch_public',side_effect=source),patch('app.campaign_generator.get_ai_provider',return_value=Provider()):
        result=append_email_revision(actor,cid,eid,command)
        assert append_email_revision(actor,cid,eid,command)['replayed']
    saved=load_email_revision(actor,cid,eid,result['revision_id'])
    info=next(iter(saved['generation_info']['artifacts'].values()))
    assert info['context_trace']['brand_reference']['status']=='available'
    assert info['context_trace']['brand_reference']['sources'][0]['sha256']=='a'*64
    assert 'role="presentation"' in saved['document']['artifacts'][0]['content']['html_body']
    with psycopg.connect(target) as c:assert fixture.snapshot(c,protected)==protected
    ctx['checks']+=['B05_public_reference_snapshot_URL_hash_retrieval_style_saved_immutably','B05_original_brand_layout_no_remote_assets_or_added_links','B05_style_generation_idempotent_NO_campaign_approval_delivery_event']


metrics.run_b11=run
if __name__=='__main__':
    import builtins
    output=builtins.print
    def evidence(value='',*args,**kwargs):
        if isinstance(value,str) and value.startswith('{"checks":'):
            root=Path(sys.argv[sys.argv.index('--root')+1]);(root/'brand-style-qa.json').write_text(json.dumps(json.loads(value),indent=2))
        output(value,*args,**kwargs)
    with patch('builtins.print',side_effect=evidence):fixture.main()
