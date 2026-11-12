"""B05 contextual regression on disposable PG only, with a fake provider."""
import os,sys,json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import psycopg
import validate_request_notifications as prior
import validate_campaign_metrics as fixture
import validate_campaign_metrics_checks as metrics

previous=metrics.run_b11


def run(ctx):
    previous(ctx)
    from app.auth import AuthPrincipal
    from app.campaign_revisions import append_email_revision,RevisionGenerateInput,load_email_revision
    from app.campaign_recipients import load_email_recipients
    from app.campaign_generator import generate_revision_content
    from app.operator_repository import OperatorRepositoryError
    target=ctx['target']
    with psycopg.connect(target) as c:
        row=c.execute('''SELECT e.id::text,e.organization_id::text,e.campaign_id,e.version,r.id::text,r.content_hash
          FROM campaign_emails e JOIN campaigns c ON c.id=e.campaign_id JOIN campaign_email_revisions r ON r.email_id=e.id
          WHERE c.status='draft' AND c.execution_mode='local_safe' ORDER BY r.captured_at DESC LIMIT 1''').fetchone()
        assert row
        before=fixture.snapshot(c,['campaigns','campaign_emails','campaign_email_revisions','campaign_email_artifacts','campaign_deliveries','events','campaign_revision_reviews'])
    eid,oid,cid,version,rid,rhash=row
    # A declared approved system is a fixture fact, not inferred from the email.
    with psycopg.connect(target) as c:
        c.execute("INSERT INTO company_systems(id,organization_id,submitted_name,normalized_submitted_name,sector,declared_usage,effective_context,approval_status) VALUES(%s,%s,'Portal de tareas','portal de tareas','Education','Consulta de documentos internos','Consulta de documentos internos','approved')",(uuid4(),oid))
    actor=AuthPrincipal(str(ctx['users']['platform_admin']),'platform_admin@example.com',oid,'Synthetic','platform_admin',False)
    recipients=load_email_recipients(actor,cid,eid)['recipient_set']
    command=RevisionGenerateInput(expected_version=version,idempotency_key=uuid4(),required_provider='groq',parent_revision_id=rid,parent_revision_hash=rhash,
        recipient_set_id=recipients['document']['recipient_set_id'],recipient_set_version=recipients['document']['version'],recipient_set_hash=recipients['content_hash'])
    calls=[]
    def fake(request):
        calls.append(request)
        with patch('app.campaign_generator.get_ai_provider',return_value=None):result=generate_revision_content(request)
        return result.model_copy(update={'generation_mode':'ai_provider'})
    with patch.dict(os.environ,HOOKLIGHT_AI_PROVIDER='groq'),patch('app.campaign_revisions.generate_campaign',side_effect=fake):
        result=append_email_revision(actor,cid,eid,command)
        replay=append_email_revision(actor,cid,eid,command);assert replay['replayed']
    saved=load_email_revision(actor,cid,eid,result['revision_id'])
    assert saved['parent_revision_id']==rid
    assert all(info['context_trace']['provider_payload_hash'] for info in saved['generation_info']['artifacts'].values())
    assert all(info['context_trace']['local_context']['declared_systems'] for info in saved['generation_info']['artifacts'].values())
    assert all(request.campaign.contextual_generation for request in calls)
    with psycopg.connect(target) as c:
        after=fixture.snapshot(c,['campaigns','campaign_deliveries','events','campaign_revision_reviews'])
        assert after=={t:before[t] for t in after}
        assert c.execute('SELECT content_hash FROM campaign_email_revisions WHERE id=%s',(rid,)).fetchone()==(rhash,)
        assert c.execute('SELECT count(*) FROM campaign_emails WHERE id=%s',(eid,)).fetchone()==(1,)
    ctx['checks']+=['B05_context_new_revision_same_Email_parent_hash_preserved_provider_idempotent','B05_approved_system_context_and_provider_trace_persisted','B05_regeneration_NO_new_campaign_approval_delivery_event']


metrics.run_b11=run
if __name__=='__main__':
    import builtins
    output=builtins.print
    def evidence(value='',*args,**kwargs):
        if isinstance(value,str) and value.startswith('{"checks":'):
            root=Path(sys.argv[sys.argv.index('--root')+1]);(root/'contextual-qa.json').write_text(json.dumps(json.loads(value),indent=2))
        output(value,*args,**kwargs)
    with patch('builtins.print',side_effect=evidence):fixture.main()
