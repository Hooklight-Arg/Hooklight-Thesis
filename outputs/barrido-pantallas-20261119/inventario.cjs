const fs=require('node:fs'),{spawnSync}=require('node:child_process');
const script=String.raw`
import os,json
import psycopg
from psycopg.rows import dict_row
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
 c.read_only=True
 result={}
 for key,sql in {
  'organizations':'SELECT id::text,name FROM organizations ORDER BY name',
  'campaigns':'SELECT id,organization_id::text,name,status,is_active,execution_mode,results_closed_at FROM campaigns ORDER BY id',
  'emails':'SELECT id::text,campaign_id,organization_id::text,name FROM campaign_emails ORDER BY campaign_id,id',
  'revisions':'SELECT id::text,email_id::text,campaign_id,organization_id::text FROM campaign_email_revisions ORDER BY campaign_id,email_id,number',
  'seed':"SELECT resource_id,details->>'state' state FROM platform_operation_audit WHERE resource_type='defense_seed' ORDER BY id DESC LIMIT 4",
  'roles':"SELECT rolname FROM pg_roles WHERE rolname NOT LIKE 'pg_%'",
 }.items():
  result[key]=c.execute(sql).fetchall()
 print(json.dumps(result,default=str))
`;
const r=spawnSync('docker',['exec','-i','hooklight-ai','python','-'],{input:script,encoding:'utf8'});
if(r.status)throw Error(r.stderr);
fs.writeFileSync(__dirname+'/inventario.json',r.stdout);
const x=JSON.parse(r.stdout);console.log(Object.fromEntries(Object.entries(x).map(([k,v])=>[k,v.length])));
