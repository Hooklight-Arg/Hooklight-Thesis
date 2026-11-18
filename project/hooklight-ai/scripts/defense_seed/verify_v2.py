"""Read-only 25-campaign v2 fingerprints, stable across QA and installation.

Operational timestamps added by the import and transport HMACs are intentionally
excluded. Existing campaign dates/identity, content, recipients, review document,
selection and delivery attribution are included. This is not a metrics replacement.
"""
import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from content_v2 import BATCH, SCENARIOS
from upgrade_v2 import digest, IDS


def fingerprints(c):
    result={}
    for cid in IDS:
        campaign=c.execute('SELECT to_jsonb(c) row FROM campaigns c WHERE id=%s',(cid,)).fetchone()
        if campaign is None:
            raise ValueError('Missing campaign '+cid)
        queries={
            'emails':"SELECT id,name,scenario,origin FROM campaign_emails WHERE campaign_id=%s ORDER BY id",
            'drafts':"""SELECT id,participant_id,scenario,subject,sender_name,sender_email,html_body,landing_html,
                risk_signals,ethical_notes,generation_mode,approval_status,model_kind,artifact_id
                FROM ai_campaign_drafts WHERE campaign_id=%s ORDER BY id""",
            'revision':"""SELECT id,document,content_hash,generation_info FROM campaign_email_revisions
                WHERE campaign_id=%s AND generation_info->>'seed_batch'='defense-seed-20261118-v2' ORDER BY id""",
            'recipients':"SELECT document,content_hash FROM campaign_email_recipient_sets WHERE campaign_id=%s ORDER BY id,version",
            'reviews':"SELECT document FROM campaign_revision_reviews WHERE campaign_id=%s ORDER BY id",
            'selections':"SELECT document,content_hash FROM campaign_execution_selections WHERE campaign_id=%s ORDER BY id,version",
            'schedule':"SELECT document,content_hash FROM campaign_manifest_schedules WHERE campaign_id=%s ORDER BY id,version",
            'units':"""SELECT id,delivery_id,intention_id,state,payload->'content' content,payload->'recipient' recipient
                FROM campaign_execution_units WHERE campaign_id=%s ORDER BY id""",
            'deliveries':"SELECT id,execution_unit_id,participant_id,draft_id,status,sent_at,scheduled_for FROM campaign_deliveries WHERE campaign_id=%s ORDER BY id",
        }
        parts={key:[dict(r) for r in c.execute(query,(cid,))] for key,query in queries.items()}
        result[cid]=digest({'campaign':campaign['row'],**parts})
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--write-manifest',type=Path)
    group.add_argument('--check',type=Path)
    args=parser.parse_args()
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
        c.read_only=True
        c.execute("SET LOCAL TIME ZONE 'UTC'")
        state=c.execute("SELECT details FROM platform_operation_audit WHERE resource_type='defense_seed' AND resource_id=%s ORDER BY id DESC LIMIT 1",(BATCH,)).fetchone()
        if not state or state['details'].get('state')!='applied':
            raise ValueError('v2 is not the current seed version')
        actual={'batch':BATCH,'algorithm':'sha256-canonical-json-utf8','campaigns':fingerprints(c)}
        assert len(actual['campaigns'])==25
        if args.write_manifest:
            args.write_manifest.write_text(json.dumps(actual,ensure_ascii=False,indent=2),encoding='utf-8')
        else:
            expected=json.loads(args.check.read_text(encoding='utf-8'))
            assert actual==expected,'Defense content/identity/attribution fingerprint mismatch'
        print(json.dumps({'batch':BATCH,'campaigns':25,'status':'PASS'}))


if __name__=='__main__':main()
