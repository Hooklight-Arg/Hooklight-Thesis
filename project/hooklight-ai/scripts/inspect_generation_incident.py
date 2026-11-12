"""Read-only exact revision/content/context evidence; never calls Groq or commands."""
import json,os,sys,hashlib
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    rows=c.execute('''SELECT e.id::text,e.name,e.scenario,e.campaign_id,e.organization_id::text,c.name AS campaign_name,c.authorization_id::text,o.name AS organization_name
        FROM campaign_emails e JOIN campaigns c ON c.id=e.campaign_id JOIN organizations o ON o.id=e.organization_id
        WHERE c.authorization_id='d0e42f78-0f81-46b4-b36a-64fb49412457' ORDER BY e.created_at''').fetchall()
    for email in rows:
        email['revisions']=c.execute('''SELECT id::text,number,origin,provider,model,document,content_hash,generation_info,parent_revision_id::text,captured_at
            FROM campaign_email_revisions WHERE email_id=%s ORDER BY number''',(email['id'],)).fetchall()
        email['reviews']=c.execute('SELECT revision_id::text,decision,number FROM campaign_revision_reviews WHERE email_id=%s ORDER BY number',(email['id'],)).fetchall()
        email['systems']=c.execute('''SELECT submitted_name,declared_usage,effective_context,approval_status,brand_id::text FROM company_systems WHERE organization_id=%s''',(email['organization_id'],)).fetchall()
        email['request']=c.execute('SELECT payload FROM institutional_requests WHERE id=%s',(email['authorization_id'],)).fetchone()
    result={'emails':rows,'read_only':True,'provider_calls':0,'mutations':0}
target=Path(sys.argv[1]);target.mkdir(parents=True,exist_ok=True)
(target/'generation-incident-before.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
summary=[]
for e in rows:
    summary.append({k:v for k,v in e.items() if k not in {'request','revisions'}})
    summary[-1]['revisions']=[{k:v for k,v in r.items() if k not in {'document'}} for r in e['revisions']]
    summary[-1]['content']=[{'number':r['number'],'artifacts':[{'recipient':a['recipient'],'content':a['content']} for a in r['document']['artifacts']]} for r in e['revisions']]
print(json.dumps(summary,default=str))
