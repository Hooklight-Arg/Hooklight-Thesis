"""Read-only incident evidence. Never changes request state or calls transport."""
import json
import os
from pathlib import Path
import sys
import psycopg
from psycopg.rows import dict_row

with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
    c.read_only=True
    requests=c.execute("SELECT id::text,payload->>'organization_name' AS name,state,version,organization_id::text,resolution_key::text,created_at FROM institutional_requests ORDER BY created_at DESC LIMIT 8").fetchall()
    for r in requests:
        r['decisions']=c.execute('SELECT decision,request_hash,result,created_at FROM institutional_request_decisions WHERE request_id=%s ORDER BY created_at,id',(r['id'],)).fetchall()
        r['organizations']=c.execute("SELECT o.id::text,o.name,m.classification,m.archived,o.created_at FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id WHERE o.id=%s::uuid OR EXISTS(SELECT 1 FROM organization_authorizations a WHERE a.id=%s::uuid AND a.organization_id=o.id) OR lower(btrim(o.name))=lower(btrim(%s)) ORDER BY o.created_at",(r['organization_id'],r['id'],r['name'])).fetchall()
        r['intakes']=c.execute('SELECT id::text,organization_id::text,operator_review_status,processing_status FROM intake_submissions WHERE id=%s',(r['id'],)).fetchall()
    tables=[r['tablename'] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND (tablename ILIKE '%%notif%%' OR tablename ILIKE '%%outbox%%')")]
    functions={name:c.execute('SELECT pg_get_functiondef(%s::regprocedure) AS source',(signature,)).fetchone()['source'] for name,signature in [
        ('review','hooklight_review_institutional_request(uuid,uuid,integer,uuid,text,text,text)'),
        ('resolve','hooklight_resolve_institutional_request(uuid,uuid,integer,uuid,text,uuid)')]}
    triggers=c.execute("SELECT pg_get_triggerdef(t.oid) AS definition FROM pg_trigger t WHERE t.tgrelid='institutional_requests'::regclass AND NOT t.tgisinternal").fetchall()
    admins=c.execute("SELECT DISTINCT u.id::text,u.email FROM app_users u JOIN organization_memberships m ON m.user_id=u.id WHERE u.is_active AND m.is_active AND m.role='platform_admin'").fetchall()
    report={'requests':requests,'notification_tables':tables,'admin_recipients':admins,'triggers':triggers,
        'runtime':{k:os.getenv(k) for k in ['HOOKLIGHT_MODE','HOOKLIGHT_EMAIL_TRANSPORT','HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED','HOOKLIGHT_PUBLIC_BASE_URL']},'functions':functions}
target=Path(sys.argv[1]);target.mkdir(parents=True,exist_ok=True)
(target/'request-incident-before.json').write_text(json.dumps(report,indent=2,default=str),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k!='functions'},default=str))
