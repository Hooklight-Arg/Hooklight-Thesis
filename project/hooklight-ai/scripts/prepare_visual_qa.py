"""Disposable LOCAL visual acceptance identity; never run in production.

Creates one explicitly named QA organization and user. Records exact identifiers
before insertion. Existing users and credentials are never modified.
"""
import json
import os
import sys
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,'/app')
import psycopg
from app.passwords import hash_password
from app.runtime_config import is_local_safe_mode

assert is_local_safe_mode() and os.getenv('HOOKLIGHT_EMAIL_TRANSPORT')=='mailpit'
path=Path('/tmp/hooklight-visual-qa.json')
if path.exists():
    raise SystemExit('QA manifest already exists; inspect and reuse it, do not create duplicates.')
data={'organization_id':str(uuid4()),'user_id':str(uuid4()),'membership_id':str(uuid4()),
      'email':'qa.visual.'+uuid4().hex[:8]+'@example.com','name':'QA visual descartable Hooklight',
      'created_for':'local-completion-20260923','campaign_organizations':[]}
path.write_text(json.dumps(data),encoding='utf-8')
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']) as conn:
    conn.execute("INSERT INTO organizations(id,name,industry) VALUES (%s,%s,'QA exclusiva')",(data['organization_id'],data['name']))
    conn.execute("INSERT INTO app_users(id,oidc_issuer,email,display_name,local_password_hash) VALUES (%s,'hooklight-local',%s,'QA visual temporal',%s)",(data['user_id'],data['email'],hash_password('Hooklight-QA-Temporal-2026!')))
    conn.execute("INSERT INTO organization_memberships(id,user_id,organization_id,role) VALUES (%s,%s,%s,'platform_admin')",(data['membership_id'],data['user_id'],data['organization_id']))
print(json.dumps(data))
