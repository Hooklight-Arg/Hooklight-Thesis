import json,os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row
from content_v2 import BATCH,SCENARIOS
from upgrade_v2 import target_allowed,IDS

url=os.environ['HOOKLIGHT_DATABASE_URL']
assert target_allowed(url)
with psycopg.connect(url,row_factory=dict_row) as c:
    c.isolation_level=psycopg.IsolationLevel.REPEATABLE_READ
    c.read_only=True
    state=c.execute("SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed' AND resource_id=%s ORDER BY id DESC LIMIT 1",(BATCH,)).fetchone()
    assert state and state['details']['state']=='applied'
    rows=c.execute('''SELECT DISTINCT ON(c.id) c.id,c.name,c.status,c.difficulty,o.name organization_name,
        d.subject,d.sender_name,d.sender_email FROM campaigns c JOIN organizations o ON o.id=c.organization_id
        JOIN ai_campaign_drafts d ON d.campaign_id=c.id WHERE c.id=ANY(%s) ORDER BY c.id,d.participant_id''',(IDS,)).fetchall()
    assert len(rows)==25
    assert all(r['subject']==SCENARIOS[r['id'].removeprefix('defensa-')][2] for r in rows)
    root=Path(os.environ['F3_EVIDENCE_ROOT'])
    (root/'correos/metadatos.json').write_text(json.dumps({r['id']:r for r in rows},ensure_ascii=False,indent=2),encoding='utf-8')
print('25 sobres de correo exportados desde el clon')
