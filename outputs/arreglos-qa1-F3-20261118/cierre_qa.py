import hashlib,json,os,subprocess
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from content_v2 import BATCH
from upgrade_v2 import IDS,target_allowed
from verify_v2 import fingerprints
from app.campaign_manifest_schedule import schedule_hash

ROOT=Path(os.environ['F3_EVIDENCE_ROOT'])
REPO=ROOT.parents[1]
assert (ROOT/'idempotencia-rollback.json').exists(),'Finish the complete cycle first'
DB=os.environ['HOOKLIGHT_DATABASE_URL'];assert target_allowed(DB)
with psycopg.connect(DB,row_factory=dict_row) as c:
    c.read_only=True
    c.execute("SET LOCAL TIME ZONE 'UTC'")
    receipt=c.execute("SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed' AND resource_id=%s ORDER BY id DESC LIMIT 1",(BATCH,)).fetchone()
    assert receipt and receipt['details']['state']=='applied'
    manifest={'batch':BATCH,'algorithm':'sha256-canonical-json-utf8','campaigns':fingerprints(c)}
    assert len(manifest['campaigns'])==25
    (ROOT/'huellas-contenido-v2.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={}
    for table in ('campaigns','campaign_emails','ai_campaign_drafts','campaign_email_revisions','campaign_email_artifacts',
        'campaign_email_recipient_sets','campaign_email_recipient_members','campaign_revision_reviews',
        'campaign_execution_selections','campaign_manifest_schedules','campaign_schedule_intentions',
        'campaign_execution_activations','campaign_execution_units','campaign_deliveries','events'):
        key='id' if table=='campaigns' else 'campaign_id'
        summary[table]=c.execute(f'SELECT count(*) n FROM {table} WHERE {key}=ANY(%s)',(IDS,)).fetchone()['n']
    assert summary['campaigns']==25 and summary['ai_campaign_drafts']==996 and summary['campaign_deliveries']==672
    for row in c.execute('SELECT payload,payload_hash FROM campaign_execution_units WHERE campaign_id=ANY(%s)',(IDS,)):
        assert schedule_hash('execution_payload',row['payload'])==row['payload_hash']
    for row in c.execute('SELECT document,content_hash FROM campaign_manifest_schedules WHERE campaign_id=ANY(%s)',(IDS,)):
        assert schedule_hash('schedule',row['document'])==row['content_hash']
    assert c.execute("SELECT count(*) n FROM campaign_execution_units WHERE campaign_id=ANY(%s) AND state NOT IN ('sent','failed')",(IDS,)).fetchone()['n']==0
    assert c.execute("SELECT count(*) n FROM campaign_deliveries WHERE campaign_id=ANY(%s) AND status='planned' AND execution_unit_id IS NOT NULL",(IDS,)).fetchone()['n']==0
    assert c.execute("SELECT count(*) n FROM campaign_authority_notifications WHERE campaign_id=ANY(%s) AND state IN ('queued','dispatching','sent','uncertain')",(IDS,)).fetchone()['n']==0
    assert c.execute("SELECT count(*) n FROM pg_proc p JOIN pg_namespace s ON s.oid=p.pronamespace WHERE s.nspname='public' AND p.prokind='f' AND pg_get_functiondef(p.oid) LIKE '%pg_temp.f3_permitted%'").fetchone()['n']==0
    lines=[r['id']+' '+r['hash'] for r in c.execute('SELECT id,md5(to_jsonb(c)::text) hash FROM campaigns c WHERE id=ANY(%s) ORDER BY id',(IDS,))]
    (ROOT/'huellas-campanas-v2.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    summary.update(batch=BATCH,units_and_schedules_hashes_valid=True,no_executable_units=True,no_queued_notifications=True,no_durable_import_capability=True)
(ROOT/'cierre-qa.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')

paths=[*sorted((REPO/'project/hooklight-ai/scripts/defense_seed').glob('*v2.py'))]
paths += [REPO/'project/hooklight-ai/api/app'/p for p in ('campaign_generator.py','campaign_validator.py','research_generation.py',
    'educational_templates.py','generation_context.py','campaign_revisions.py','models.py','domain_contracts.py','report_email_projection.py',
    'final_report.py','client_report.py','report_templates/final_report.html','report_templates/final_report_print.css',
    'metric_queries/cohort.sql','report_queries/campaign_risk.sql')]
sources={str(p.relative_to(REPO)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip()
(ROOT/'fuentes-qa.json').write_text(json.dumps({'head_at_close':head,'sha256':sources},indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
