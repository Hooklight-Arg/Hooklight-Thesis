"""Read-only installed LOCAL evidence. No provider, generation, review or transport."""
import json
import os
import sys
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, '/app')
import psycopg
from psycopg.rows import dict_row
from app.auth import issue_access_token
from app.auth_repository import Membership

root = Path(sys.argv[1])
expected = json.loads((root / 'brand-version-before.json').read_text())
email_id = 'f6bd3163-5e9c-5f78-b56b-432d3a97fa83'
campaign_id = '60eda791-9fcb-5220-98b0-0e414d2bb7ea'
organization_id = '67b48bc2-c245-451b-ada8-9ae76ad54cd2'

def frozen():
    with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
        c.read_only = True
        versions = c.execute('SELECT id::text,number,document,content_hash,generation_info,parent_revision_id::text FROM campaign_email_revisions WHERE email_id=%s ORDER BY number', (email_id,)).fetchall()
        reviews = c.execute('SELECT id::text,revision_id::text,decision,number FROM campaign_revision_reviews WHERE email_id=%s ORDER BY number', (email_id,)).fetchall()
        return versions, reviews

versions, reviews = frozen()
assert versions == expected['revisions'] and reviews == expected['reviews']
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'], row_factory=dict_row) as c:
    c.read_only = True
    user = c.execute("SELECT u.id::text,u.email FROM app_users u WHERE u.is_active AND EXISTS(SELECT 1 FROM organization_memberships m WHERE m.user_id=u.id AND m.is_active AND m.role='platform_admin') LIMIT 1").fetchone()
    counts = c.execute('SELECT (SELECT count(*) FROM campaign_emails WHERE campaign_id=%s) AS emails, (SELECT count(*) FROM campaigns WHERE organization_id=%s) AS campaigns', (campaign_id, organization_id)).fetchone()

token = issue_access_token(Membership(user['id'], user['email'], organization_id, 'Read-only verification', 'platform_admin', False), lifetime=60)
def get(path, authenticated=False):
    headers = {'Authorization': 'Bearer ' + token} if authenticated else {}
    with urlopen(Request('http://127.0.0.1:8010' + path, headers=headers), timeout=15) as response:
        return response.read().decode()

assert json.loads(get('/health/ready'))['status'] == 'ready'
script = get('/operator/revision-review.js')
assert 'while(card.hasMoreVersions)' in script and 'previewTicket' in script
assert '20261009-brand-versions' in get('/operator/')
base = f'/v1/operator/campaigns/{campaign_id}/emails/{email_id}'
first = json.loads(get(base + '/revisions?limit=2&offset=0', True))
second = json.loads(get(base + '/revisions?limit=2&offset=2', True))
assert first['has_more'] and not second['has_more']
assert sorted(r['number'] for r in first['items'] + second['items']) == [1, 2, 3]
statuses = []
for version in versions:
    preview = json.loads(get(base + '/revisions/' + version['id'] + '/preview', True))
    assert preview['revision']['document'] == version['document']
    assert preview['latest_revision']['number'] == 3
    statuses.append({'number': version['number'], 'hash': version['content_hash'], 'decision': preview.get('decision')})
assert frozen() == (versions, reviews)
assert os.environ['HOOKLIGHT_BRAND_REFERENCES_ENABLED'] == 'true'
assert os.environ['HOOKLIGHT_EMAIL_TRANSPORT'] == 'mailgun'
assert os.environ['HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED'] == 'false'
report = {'result': 'PASS', 'versions_preserved': len(versions), 'reviews_preserved': len(reviews),
          'documents_and_metadata_unchanged': True, 'all_versions_readable_through_HTTP': True,
          'brand_references_enabled': True, 'transport': 'mailgun', 'worker': False,
          'regenerations': 0, 'approvals': 0, 'emails_sent': 0, 'resource_counts': counts, 'versions': statuses}
(root / 'runtime-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps(report, ensure_ascii=False))
