"""Check a synthetic, non-deliverable teaching fixture without selecting content."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import unicodedata


def comparable(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def audit(document):
    authorized = {}
    for name, blocked in document['identidades_ficticias_autorizadas'].items():
        identity = comparable(name)
        if not identity or identity in authorized:
            raise ValueError('Cada identidad ficticia autorizada debe tener un nombre distinto.')
        authorized[identity] = {date.fromisoformat(day) for day in blocked}
    errors = []
    combinations, area_topics, person_identities, person_topics = set(), set(), set(), set()
    for row in document['fichas']:
        person = row['persona']
        if not re.fullmatch(r'P[0-9]{2,6}', person):
            raise ValueError('El ejemplo requiere identificadores sintéticos como P01.')
        if not row['asunto'].startswith('Práctica Hooklight: '):
            raise ValueError('El asunto debe identificar la actividad como práctica de Hooklight.')
        identity, topic, subject, area = (
            comparable(row[key]) for key in ('identidad', 'tema', 'asunto', 'área')
        )
        if not all((identity, topic, area, comparable(row['rol']))):
            raise ValueError('Cada ficha requiere identidad, tema, área y rol.')
        day = date.fromisoformat(row['fecha_formativa'])
        if identity not in authorized:
            errors.append((person, 'identidad fuera de la lista autorizada'))
        elif day in authorized[identity]:
            errors.append((person, 'fecha formativa bloqueada para esa ficha'))
        for seen, key, reason in (
            (combinations, (identity, topic, subject), 'combinación repetida'),
            (area_topics, (area, topic), 'tema repetido en el área'),
            (person_identities, (person, identity), 'identidad repetida para la persona'),
            (person_topics, (person, topic), 'tema repetido para la persona'),
        ):
            if key in seen:
                errors.append((person, reason))
            seen.add(key)
    return errors


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('fixture', type=Path)
    args = cli.parse_args()
    try:
        document = json.loads(args.fixture.read_text(encoding='utf-8'))
        errors = audit(document)
    except (ValueError, KeyError, TypeError) as error:
        cli.error(str(error))
    if errors:
        for person, reason in errors:
            print(f'{person} · {reason}')
        return 1
    print(f"{len(document['fichas'])} fichas de práctica verificadas.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
