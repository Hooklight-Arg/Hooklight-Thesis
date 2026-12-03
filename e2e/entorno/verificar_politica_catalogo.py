"""Read-only validator regression in the explicitly named disposable QA database.

The fixture must contain a reviewed, unsent email for an enabled participant.
This checks the SQL detail policy; it neither activates nor sends a campaign.
"""
import argparse
import json
import os
from datetime import datetime

import psycopg

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--campana', required=True)
parser.add_argument('--participante', required=True)
parser.add_argument('--correo-no-enviado', required=True)
args = parser.parse_args()
dsn = os.environ['HOOKLIGHT_DATABASE_URL']
assert dsn.endswith('/hooklight_qa_vps_correo_real_20261202'), 'Solo la base aislada de esta evidencia.'
cases = [
    ('Andreani', '2026-12-03T22:10:00-03:00', True),
    ('OSDE', '2026-12-03T22:10:00-03:00', True),
    ('Mercado Libre Argentina', '2026-12-03T22:10:00-03:00', True),
    ('Marca QA declarada', '2026-12-03T22:10:00-03:00', True),
    ('Andreani', '2026-12-08T22:10:00-03:00', False),
    ('Banco Galicia', '2026-12-08T22:10:00-03:00', False),
    ('Microsoft', '2026-12-08T22:10:00-03:00', True),
    ('Andreani', '2026-12-05T22:10:00-03:00', False),
    ('Andreani', '2026-12-03T21:59:00-03:00', False),
    ('Andreani', '2026-12-03T22:30:00-03:00', False),
]
results = []
with psycopg.connect(dsn) as db:
    db.read_only = True
    assert db.execute("SELECT 1 FROM hooklight_schema_migrations WHERE name='schema/117_align_catalog_schedule_policy.sql'").fetchone()
    assert db.execute("SELECT kind FROM campaign_holidays_ar WHERE day='2026-12-08'").fetchone() == ('national',), 'Fixture incompleto: cargar el calendario de referencia del producto.'
    assert not db.execute('SELECT hooklight_campaign_already_sent(%s,%s,%s)',
                          (args.campana, args.correo_no_enviado, args.participante)).fetchone()[0]
    for brand, at, expected in cases:
        try:
            with db.transaction():
                db.execute('SELECT hooklight_validate_detail_intention(%s,%s,%s,%s,%s::jsonb)',
                           (args.campana, args.participante, args.correo_no_enviado,
                            datetime.fromisoformat(at), json.dumps({'brand': brand})))
            accepted = True
        except psycopg.errors.CheckViolation:
            accepted = False
        assert accepted == expected, (brand, at, accepted, expected)
        results.append({'brand': brand, 'at': at, 'accepted': accepted, 'pass': True})
    db.rollback()
print(json.dumps({'checks': results, 'passed': len(results), 'database_transaction': 'read only; rollback',
                  'scope': 'SQL detail validator; full agenda approval at 22h is separate HTTP evidence',
                  'external_messages': 0}, ensure_ascii=False))
