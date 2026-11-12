"""Shared choices and validation for the operator's organization profile."""
from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def organization_form_options():
    return json.loads(Path(__file__).with_name('organization_form_options.json').read_text(encoding='utf-8'))
