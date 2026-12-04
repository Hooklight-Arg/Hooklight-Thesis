"""Transaction-local preservation checks for the approved data-only seed."""
import json,hashlib
from collections import Counter
from pathlib import Path

def structure(c):
 queries={
 'columns':"SELECT table_schema,table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema IN ('public','hooklight_data') ORDER BY table_schema,table_name,ordinal_position",
 'constraints':"SELECT conrelid::regclass::text tab,conname,pg_get_constraintdef(oid) definition FROM pg_constraint WHERE connamespace IN ('public'::regnamespace,'hooklight_data'::regnamespace) ORDER BY 1,2",
 'triggers':"SELECT tgrelid::regclass::text tab,tgname,tgenabled,pg_get_triggerdef(oid) definition FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1,2",
 'functions':"SELECT p.proname,pg_get_functiondef(p.oid) definition FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname IN ('public','hooklight_data') ORDER BY p.proname,p.oid::regprocedure::text",
 'policies':"SELECT * FROM pg_policies WHERE schemaname IN ('public','hooklight_data') ORDER BY schemaname,tablename,policyname"}
 return {k:hashlib.sha256(json.dumps(c.execute(q).fetchall(),default=str,sort_keys=True).encode()).hexdigest() for k,q in queries.items()}

def capture(c):
 tables=[r['tablename'] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]
 result={'structure':structure(c),'tables':{},'keys':{},'audit_max':c.execute('SELECT max(id) n FROM platform_operation_audit').fetchone()['n']}
 for t in tables:
  expr="to_jsonb(t)-'checked_at'-'synced_at'" if t=='simulation_workbook_sync' else 'to_jsonb(t)'
  result['tables'][t]=[r['hash'] for r in c.execute('SELECT md5(('+expr+')::text) hash FROM '+t+' t')]
 for t,k in [('campaigns','id'),('organization_classifications','organization_id')]:result['keys'][t]=[str(r[k]) for r in c.execute('SELECT '+k+' FROM '+t)]
 return result

def block_seed_notifications(c,ins,uid,batch,campaigns,now):
 # Existing worker only creates these three job kinds. A blocked job is never
 # requeued by its ON CONFLICT path. Lifecycle-created started/completed rows
 # are blocked as well, before this transaction becomes visible.
 ids=[x['id'] for x in campaigns]
 rows=c.execute('SELECT * FROM campaign_authority_notification_enrollments WHERE campaign_id=ANY(%s)',(ids,)).fetchall()
 for row in rows:
  for kind in ['before_start','before_end','results']:
   c.execute("INSERT INTO campaign_authority_notifications(id,organization_id,campaign_id,authorization_id,kind,state,failure_code,completed_at) VALUES(%s,%s,%s,%s,%s,'blocked','synthetic_seed_no_dispatch',%s) ON CONFLICT(campaign_id,authorization_id,kind) DO NOTHING",(uid('notification:'+row['campaign_id']+':'+kind),row['organization_id'],row['campaign_id'],row['authorization_id'],kind,now))
 c.execute("UPDATE campaign_authority_notifications SET state='blocked',failure_code='synthetic_seed_no_dispatch',completed_at=%s WHERE campaign_id=ANY(%s) AND state='queued'",(now,ids))
 assert not c.execute("SELECT 1 FROM campaign_authority_notifications WHERE campaign_id=ANY(%s) AND state IN ('queued','dispatching','sent','uncertain')",(ids,)).fetchone()
 return c.execute('SELECT count(*) n FROM campaign_authority_notifications WHERE campaign_id=ANY(%s)',(ids,)).fetchone()['n']

def validate(c,before,m,root):
 assert structure(c)==before['structure'],'Schema/functions/triggers/RLS changed'
 assert not c.execute("SELECT 1 FROM pg_trigger WHERE NOT tgisinternal AND tgenabled='D'").fetchone(),'Disabled trigger'
 changed={};counts={};proof={}
 for t,original in before['tables'].items():
  expr="to_jsonb(t)-'checked_at'-'synced_at'" if t=='simulation_workbook_sync' else 'to_jsonb(t)'
  current=[r['hash'] for r in c.execute('SELECT md5(('+expr+')::text) hash FROM '+t+' t')]
  missing=sum((Counter(original)-Counter(current)).values())
  assert len(current)>=len(original),'Rows lost: '+t
  if missing:changed[t]=missing
  proof[t]={'before':len(original),'after':len(current),'original_rows_changed_or_missing':missing,'original_hash':hashlib.sha256(''.join(sorted(original)).encode()).hexdigest()}
 assert changed=={'campaigns':1,'organization_classifications':16},changed
 for t,k in [('campaigns','id'),('organization_classifications','organization_id')]:
  assert set(before['keys'][t])<={str(r[k]) for r in c.execute('SELECT '+k+' FROM '+t)},'Original key deleted'
 assert not c.execute("SELECT 1 FROM events WHERE campaign_id LIKE 'defensa-%' AND event_time>now() AT TIME ZONE 'UTC'").fetchone(),'Future event'
 assert not c.execute('SELECT 1 FROM entitlement_subscribers s JOIN entitlement_plans p ON p.code=s.plan_code WHERE s.plan_code IS NULL OR s.kind<>p.audience').fetchone(),'Plan audience'
 pending=c.execute("SELECT count(*) n FROM campaign_authority_notifications WHERE campaign_id LIKE 'defensa-%' AND state IN ('queued','dispatching','sent','uncertain')").fetchone()['n'];assert pending==0,'Seed can dispatch notifications'
 result={'status':'PASS_BEFORE_COMMIT','structure':before['structure'],'preservation':proof,'changed_original_rows':changed,'original_rows_checked':sum(len(x) for x in before['tables'].values()),'baseline_audit_max':before['audit_max'],'physical_deletes':0,'schema_changed':False,'all_triggers_enabled':True,'seed_notification_dispatches':pending}
 Path(root,'transaction-checks.json').write_text(json.dumps(result,indent=2))
 return result
