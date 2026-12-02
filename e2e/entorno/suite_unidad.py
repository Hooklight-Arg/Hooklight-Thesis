"""Run unit tests without inheriting the API's QA runtime configuration."""
import os
import sys
from pathlib import Path

for key in list(os.environ):
    if key.startswith('HOOKLIGHT_') or key in {'GROQ_API_KEY', 'OPENAI_API_KEY', 'BRAVE_SEARCH_API_KEY'}:
        os.environ.pop(key)
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
api = Path('/repo/project/hooklight-ai/api')
os.chdir(api)
sys.path.insert(0, str(api))
import pytest
raise SystemExit(pytest.main(sys.argv[1:] or ['tests', '-q', '-p', 'no:cacheprovider']))
