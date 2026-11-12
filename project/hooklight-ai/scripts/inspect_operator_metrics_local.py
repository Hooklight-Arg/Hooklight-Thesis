"""Read-only LOCAL inventory and configuration fingerprint; no secrets emitted."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'outputs/operator-metrics-review'


def docker(*args, code=None):
    result = subprocess.run(['docker', *args], cwd=ROOT, input=code, capture_output=True,
                            encoding='utf-8')
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result.stdout


def main():
    runtime = json.loads(docker('inspect', 'hooklight-ai'))[0]
    config = runtime['Config']
    keys = ('HOOKLIGHT_MODE', 'HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED',
            'HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED', 'HOOKLIGHT_EMAIL_TRANSPORT')
    env = dict(v.split('=', 1) for v in config['Env'])
    evidence = {'environment_sha256': hashlib.sha256(json.dumps(sorted(env.items())).encode()).hexdigest(),
                'controls': {k: env.get(k) for k in keys},
                'mounts': [{'destination': m['Destination'], 'writable': m['RW']} for m in runtime['Mounts']]}
    code = '''import os,json,psycopg
from psycopg.rows import dict_row
with psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL'],row_factory=dict_row) as c:
 c.read_only=True
 out={}
 out['organizations']=c.execute("""SELECT o.id::text,o.name,
  (SELECT count(*) FROM organization_sites s WHERE s.organization_id=o.id) AS sites,
  (SELECT count(*) FROM campaigns a WHERE a.organization_id=o.id) AS campaigns,
  (SELECT count(*) FROM campaigns a WHERE a.organization_id=o.id AND a.status='completed') AS completed,
  (SELECT count(*) FROM campaign_deliveries d WHERE d.organization_id=o.id) AS deliveries
  FROM organizations o ORDER BY o.name""").fetchall()
 out['event_columns']=[r['column_name'] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='events' ORDER BY ordinal_position")]
 out['business']={}
 for table in ['campaigns','campaign_deliveries','events','participants','organization_sites']:
  out['business'][table]=c.execute("SELECT count(*) AS n,md5(string_agg(row_to_json(t)::text,'|' ORDER BY row_to_json(t)::text)) AS hash FROM "+table+' t').fetchone()
 from pathlib import Path
 import hashlib
 out['runtime_hashes']={p:hashlib.sha256(Path('/app/app/'+p).read_bytes()).hexdigest() if Path('/app/app/'+p).exists() else None for p in ['campaign_metrics.py','final_report.py','client_report.py','static/operator-navigation.js']}
 print(json.dumps(out,default=str))
'''
    evidence.update(json.loads(docker('compose', 'exec', '-T', 'hooklight-ai', 'python', '-', code=code)))
    OUT.mkdir(parents=True, exist_ok=True)
    destination = OUT / 'inspection-before.json'
    if destination.exists():
        destination = OUT / 'inspection-current.json'
    destination.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
