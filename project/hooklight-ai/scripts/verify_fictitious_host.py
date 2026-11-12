"""LOCAL read-only UI validation. Capture the temporary JWT without logging it."""
import json
import os
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[3]
output = root / 'outputs/fictitious-e2e-20261007/live-frontend'
compose = ['docker', 'compose', '-f', 'docker-compose.yml', '-f', 'docker-compose.hooklight-ai.yml']
execute = compose + ['exec', '-T', 'hooklight-ai', 'python', '/tmp/validate_fictitious_installed.py', '/tmp/fictitious-ui-result.json']
checked = subprocess.run(execute, cwd=root, capture_output=True, text=True)
if checked.returncode:
    raise RuntimeError(checked.stderr)
result = json.loads(checked.stdout)
(output / 'installed-result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result))
auth = subprocess.run(execute + ['--token-only'], cwd=root, capture_output=True, text=True)
if auth.returncode:
    raise RuntimeError('Temporary authentication unavailable; no token saved.')
runtime = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node'
env = {**os.environ, 'NODE_PATH': str(runtime / 'node_modules')}
ui = subprocess.run([str(runtime / 'bin/node.exe'), str(root / 'project/hooklight-ai/api/tests/operator_fictitious_readonly.cjs'), str(output)],
                    input=auth.stdout, cwd=root, env=env, capture_output=True, text=True)
auth = None
print(ui.stdout)
if ui.returncode:
    raise RuntimeError(ui.stderr)
