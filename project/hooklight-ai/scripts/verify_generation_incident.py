"""Read-only post-deploy evidence. Never generates or reviews a revision."""
import json,os,sys,hashlib
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from app.operator_repository import _organization_cursor
from app.auth import AuthPrincipal
from app.campaign_recipients import effective_rows
from app.campaign_revisions import _request_for
from app.models import GeneratedCampaign
from app.generation_context import quality_warnings,trace
from app.prompt_builder import build_privacy_safe_prompt_payload

root=Path(sys.argv[1]);expected=json.loads((root/'generation-incident-before.json').read_text())['emails']
assert len(expected)==1
original=expected[0];eid=original['id'];cid=original['campaign_id'];oid=original['organization_id']
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    actual=c.execute('SELECT id::text,number,document,content_hash,generation_info,parent_revision_id::text FROM campaign_email_revisions WHERE email_id=%s ORDER BY number',(eid,)).fetchall()
    assert len(actual)==2
    for old,new in zip(original['revisions'],actual):
        assert all(old[k]==new[k] for k in ['id','number','document','content_hash','generation_info','parent_revision_id'])
    reviews=c.execute('SELECT revision_id::text,decision,number FROM campaign_revision_reviews WHERE email_id=%s ORDER BY number',(eid,)).fetchall()
    assert reviews==original['reviews']
    user=c.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
actor=AuthPrincipal(user['id'],user['email'],oid,'Read-only incident inspection','platform_admin',False)
audit=[]
with _organization_cursor(actor) as cursor:
    scope,rows=effective_rows(cursor,cid,eid)
    email=cursor.execute('SELECT name,scenario FROM campaign_emails WHERE id=%s',(eid,)).fetchone()
    request=_request_for(rows[0],email)
    payload=build_privacy_safe_prompt_payload(request)
    assert len(payload['declared_authorized_systems'])==7
    assert payload['simulated_identity']['system_reference']=='ARCA'
    assert request.organization.company_name not in json.dumps(payload) and rows[0]['email'] not in json.dumps(payload)
    for revision in actual:
        a=revision['document']['artifacts'][0]
        content=GeneratedCampaign(**{k:v for k,v in a['content'].items() if k!='public_origin'},scenario=email['scenario'],risk_signals=['Audit'],ethical_notes=['Audit'])
        audit.append({'number':revision['number'],'revision_id':revision['id'],'subject':content.subject,'simulated_identity':content.sender_name,
            'technical_sender':content.sender_email,'current_policy_issues':quality_warnings(content,request),'history_preserved':True})
report={'result':'PASS','email_id':eid,'campaign_id':cid,'versions_preserved':2,'reviews_preserved':reviews,
    'approved_systems_now_in_context':len(payload['declared_authorized_systems']),'expected_simulated_identity':trace(request)['simulated_identity'],
    'personal_identifiers_sent':False,'regenerations_of_actual_test':0,'approvals':0,'emails_sent':0,'audit':audit}
(root/'generation-audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False))
