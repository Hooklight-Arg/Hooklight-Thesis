"""Sync only the approved LOCAL metrics files, preserving effective config/mounts."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[3]
APP = ROOT / 'project/hooklight-ai/api/app'
OUT = ROOT / 'outputs/operator-metrics-review'
FILES = ['campaign_metrics.py', 'final_report.py', 'metric_cohort.py', 'operator_metrics.py', 'metric_queries/cohort.sql',
         'main.py', 'static/operator.html', 'static/operator-navigation.js', 'static/operator-metrics.js',
         'static/operator-metrics.css', 'static/vendor/chart.umd.min.js', 'static/vendor/chartjs-LICENSE.md',
         'static/vendor/leaflet.js', 'static/vendor/leaflet.css', 'static/vendor/leaflet-LICENSE.txt']


def run(*args, code=None):
    proc = subprocess.run(['docker', *args], cwd=ROOT, input=code, capture_output=True, encoding='utf-8')
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return proc.stdout


def fingerprint(container):
    obj = json.loads(run('inspect', container))[0]
    # Docker does not guarantee the ordering of the mount inventory.
    normalized = [sorted(obj['Config']['Env']), obj['HostConfig'], sorted(obj['Mounts'], key=lambda m:m['Destination'])]
    return obj, hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


def main():
    global FILES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--assets-only', action='store_true', help='Sync static assets without restarting the API')
    args = parser.parse_args()
    if args.assets_only:
        FILES = [f for f in FILES if f.startswith('static/')]
    before, config_hash = fingerprint('hooklight-ai')
    env = dict(v.split('=', 1) for v in before['Config']['Env'])
    assert env.get('HOOKLIGHT_ENVIRONMENT') == 'local'
    assert env.get('HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED', 'false').lower() == 'false'
    assert env.get('HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED', 'false').lower() == 'false'
    grafana = json.loads(run('inspect', 'grafana'))[0]
    assert grafana['State']['Running']
    for name in FILES:
        assert (APP / name).is_file(), name
    print(json.dumps({'files': FILES, 'config_fingerprint': config_hash, 'grafana_running': True}))
    if not args.apply:
        return
    backup = '/tmp/hooklight-metrics-backup-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    code = '''import json,shutil
from pathlib import Path
files=FILES
base=Path(BACKUP)
for name in files:
 source=Path('/app/app')/name
 if source.is_file():
  target=base/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
print('Existing files backed up')
'''.replace('FILES', repr(FILES)).replace('BACKUP', repr(backup))
    run('compose', 'exec', '-T', 'hooklight-ai', 'python', '-', code=code)
    run('compose', 'exec', '-T', 'hooklight-ai', 'python', '-c',
        "from pathlib import Path;[Path('/app/app',p).mkdir(parents=True,exist_ok=True) for p in ['metric_queries','static/vendor']]")
    for name in FILES:
        run('cp', str(APP / name), 'hooklight-ai:/app/app/' + name)
    run('compose', 'exec', '-T', 'hooklight-ai', 'python', '-m', 'compileall', '-q', '/app/app/operator_metrics.py', '/app/app/metric_cohort.py', '/app/app/main.py')
    if not args.assets_only:
        run('restart', 'hooklight-ai')
    for attempt in range(30):
        try:
            with urlopen('http://127.0.0.1:8010/health/ready', timeout=2) as r:
                health = json.load(r)
            break
        except Exception:
            time.sleep(1)
    else:
        raise RuntimeError('API no respondió después de la sincronización; respaldo en ' + backup)
    after, after_hash = fingerprint('hooklight-ai')
    if config_hash != after_hash:
        changed=[k for k in before['HostConfig'] if before['HostConfig'][k]!=after['HostConfig'].get(k)]
        raise AssertionError('Configuración diferente; campos HostConfig: '+','.join(changed)+
                             '; entorno igual: '+str(sorted(before['Config']['Env'])==sorted(after['Config']['Env'])))
    current_grafana = json.loads(run('inspect', 'grafana'))[0]
    assert current_grafana['Id'] == grafana['Id'] and current_grafana['State']['Running']
    hashes = {}
    for name in FILES:
        local = hashlib.sha256((APP / name).read_bytes()).hexdigest()
        actual = run('compose', 'exec', '-T', 'hooklight-ai', 'python', '-c',
                     'import hashlib;print(hashlib.sha256(open('+repr('/app/app/'+name)+",'rb').read()).hexdigest())").strip()
        assert local == actual, name
        hashes[name] = local
    evidence = {'result': 'PASS', 'backup': backup, 'configuration_unchanged': True,
                'grafana_unchanged_running': True, 'health': health, 'files': hashes}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'sync.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    print(json.dumps({'result': 'PASS', 'backup': backup, 'config_unchanged': True, 'grafana_running': True}))


if __name__ == '__main__':
    main()
