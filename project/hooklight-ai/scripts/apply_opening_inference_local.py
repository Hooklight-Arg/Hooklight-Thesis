"""Install the bounded LOCAL opening calculation; preserve raw events and RLS."""
import difflib
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile

import psycopg
from psycopg import sql

ROOT=Path('/tmp/hooklight-opening-inference-backup')
FILES=['app/campaign_metrics.py','app/campaign_directory.py','app/final_report.py',
       'app/static/campaign-directory.js','app/static/operator.js','app/static/operator.html']
VIEWS=[('campaign_unique_metrics','002_create_campaign_unique_metrics_view.sql','opens_unicos','clicks_unicos'),
       ('human_risk_score','007_create_human_risk_score_view.sql','open_users','click_users'),
       ('anonymized_area_metrics','008_create_anonymized_area_metrics_view.sql','open_users','click_users'),
       ('recipient_metrics','009_create_recipient_metrics_view.sql','open_recipients','click_recipients')]
assert os.environ['HOOKLIGHT_ENVIRONMENT']=='local'
assert os.getenv('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED')=='false'
assert (ROOT/'data-before.json').exists()
with tarfile.open('/tmp/hooklight-opening-inference-install.tar') as archive:
    source={name:archive.extractfile(name).read() for name in FILES+['sql/'+v[1] for v in VIEWS]}
for name in FILES:
    if name.endswith('.py'): compile(source[name],name,'exec')
if sys.argv[1]=='inspect':
    for name in FILES:
        old=(Path('/app')/name).read_text().splitlines()
        new=source[name].decode().splitlines()
        print('\n'.join(difflib.unified_diff(old,new,fromfile='runtime/'+name,tofile='pending/'+name)))
    sys.exit()

assert sys.argv[1]=='apply'
for name in FILES:
    backup=ROOT/name
    assert not backup.exists(), 'Do not replace an earlier runtime backup'
    backup.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(Path('/app')/name,backup)
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    before={}
    for view,filename,opened,clicked in VIEWS:
        before[view]=conn.execute('SELECT pg_get_viewdef(%s::regclass,true)',(view,)).fetchone()[0]
        assert conn.execute('SELECT reloptions FROM pg_class WHERE oid=%s::regclass',(view,)).fetchone()[0]==['security_invoker=true']
    (ROOT/'views-before.json').write_text(json.dumps(before))
    for view,filename,opened,clicked in VIEWS:
        conn.execute(source['sql/'+filename].decode(),prepare=False)
        violations=conn.execute(sql.SQL('SELECT count(*) FROM {} WHERE {} < {}').format(
            sql.Identifier(view),sql.Identifier(opened),sql.Identifier(clicked))).fetchone()[0]
        assert violations==0,view
        assert conn.execute('SELECT reloptions FROM pg_class WHERE oid=%s::regclass',(view,)).fetchone()[0]==['security_invoker=true']
for name in FILES: (Path('/app')/name).write_bytes(source[name])
print(json.dumps({'status':'installed','files':len(FILES),'unique_metric_views':len(VIEWS),
    'raw_events_written':0,'security_invoker_preserved':True,'backup':str(ROOT)}))
