"""Neutral unit environment; SQL only on the named disposable Compose server."""
import os
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[4]
evidence = Path(os.environ.get('F4_EVIDENCE', repo / 'outputs/arreglos-qa1-F4-20261118'))
evidence.mkdir(parents=True, exist_ok=True)
os.chdir(repo / 'project/hooklight-ai/api')
sys.path.insert(0, str(Path.cwd()))

for key in list(os.environ):
    if key.startswith('HOOKLIGHT_'):
        del os.environ[key]

integration = '--integration' in sys.argv
if integration:
    disposable_url = os.environ.get('F4_DATABASE_URL', 'postgresql://suite_f4@/hooklight_suite_f4?host=/var/run/postgresql')
    assert disposable_url in {
        'postgresql://suite_f4@/hooklight_suite_f4?host=/var/run/postgresql',
        'postgresql://suite_f4@127.0.0.1:25484/hooklight_suite_f4',
    }, 'SQL F4 only permits its exclusive database/socket or portable port'
    os.environ['HOOKLIGHT_DATABASE_URL'] = disposable_url
    os.environ['HOOKLIGHT_REPORT_TEST_POSTGRES'] = '1'
    os.environ['HOOKLIGHT_REACTION_TEST_POSTGRES'] = '1'

# On Windows load the renderer's native libraries before psycopg's bundled
# libraries; both ship DLLs with the same names. Linux Compose needs no override.
if sys.platform == 'win32' and os.environ.get('WEASYPRINT_DLL_DIRECTORIES'):
    import weasyprint

import pytest

name = 'sql' if integration else 'pytest'
temporary = tempfile.mkdtemp(prefix=f'{name}-', dir=evidence)
args = ['-ra', '--tb=short', '-p', 'no:cacheprovider', f'--basetemp={temporary}', f'--junitxml={evidence / (name + ".xml")}']
if integration:
    args += ['tests/test_report_reads_pg.py', 'tests/test_report_charts_pg.py', 'tests/test_reaction_metrics.py']
args += [arg for arg in sys.argv[1:] if arg != '--integration']
raise SystemExit(pytest.main(args))
