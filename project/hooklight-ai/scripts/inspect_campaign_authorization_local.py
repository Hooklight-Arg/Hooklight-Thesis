"""Read-only authorization diagnosis; no contacts, addresses or recipient data."""
import json
import os
import sys

import psycopg
from psycopg.rows import dict_row

assert os.getenv('HOOKLIGHT_ENVIRONMENT')=='local'
search=sys.argv[1] if len(sys.argv)>1 else 'Piedra'
if search=='*':search=''
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as conn:
    conn.read_only=True
    organizations=conn.execute('''SELECT o.id,o.name,COALESCE(m.classification,'unclassified') AS classification
      FROM organizations o LEFT JOIN organization_classifications m ON m.organization_id=o.id
      WHERE strpos(lower(o.name),lower(%s))>0 AND m.deleted_at IS NULL AND m.purged_at IS NULL
      AND NOT COALESCE(m.archived,false) AND COALESCE(m.classification,'unclassified') IN ('unclassified','operational')''',(search,)).fetchall()
    authorizations=conn.execute('''SELECT a.id,a.organization_id,a.authorization_confirmed,a.authorized_scope,
      a.allowed_start_date,a.allowed_end_date,a.allowed_end_date>=CURRENT_TIMESTAMP AS period_current,
      a.accepts_no_real_credentials,a.accepts_educational_use,a.accepts_aggregate_reporting,a.accepts_data_minimization,
      i.operator_review_status
      FROM organization_authorizations a JOIN organizations o ON o.id=a.organization_id
      LEFT JOIN intake_submissions i ON i.id=a.id AND i.organization_id=a.organization_id
      WHERE strpos(lower(o.name),lower(%s))>0''',(search,)).fetchall()
    requests=conn.execute('''SELECT id,state,version,payload->>'organization_name' AS organization_name,
      payload->>'allowed_start_date' AS allowed_start_date,payload->>'allowed_end_date' AS allowed_end_date,
      organization_id
      FROM institutional_requests WHERE strpos(lower(payload->>'organization_name'),lower(%s))>0''',(search,)).fetchall()
visible={row['id'] for row in organizations}
authorizations=[row for row in authorizations if row['organization_id'] in visible]
from collections import Counter
summary=Counter()
for org in organizations:
    linked=[row for row in authorizations if row['organization_id']==org['id']]
    code='missing' if not linked else 'expired' if all(row['period_current'] is False for row in linked) else 'other'
    summary[code]+=1
print(json.dumps({'read_only':True,'summary':dict(summary),'organizations':organizations,'authorizations':authorizations,'requests':requests},default=str,ensure_ascii=False))
