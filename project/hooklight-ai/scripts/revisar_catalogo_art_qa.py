"""Load the ART consent catalog into the isolated QA database."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from app.brand_catalog_repository import save_brand_rows
from app.brand_matching import normalize_brand_name
from app.simulation_workbook import parse_brand_catalog
from app.simulation_workbook_sync import export_brand_catalog_rows


def prepare_rows(catalog, manifest, existing):
    rows = []
    for item in catalog['entidades']:
        art = 'srt' in item
        name = item['corto'] if art else item['oficial']
        key = normalize_brand_name(name)
        logo = manifest.get(key, {})
        context = catalog['contexto_art'] if art else item['contexto']
        if art:
            context += ' Áreas relacionadas: ' + ', '.join(catalog['areas_art']) + '.'
        source = item.get('norma', catalog['cobertura']) if art else item['sitio']
        official_site = item['sitio']
        checked = bool(logo.get('file'))
        rows.append({
            'Organización / marca': name,
            'Nombre normalizado': key,
            'Sector': catalog['categoria_art'] if art else 'Organismo público',
            'Origen': 'Argentina',
            'Alcance': 'Nacional',
            'Presencia en Argentina': 'Sí',
            'Tipo': 'Aseguradora de riesgos del trabajo' if art else 'Organismo público',
            'Sitio web oficial': official_site,
            'Fuente pública utilizada': source,
            'Servicios digitales / contexto': context,
            'Autorización para simulaciones': 'Autorizado',
            'URL de logo / ícono': logo.get('source_url'),
            'Fuente visual oficial': logo.get('source_url'),
            'ID marca': existing.get(key) or str(uuid5(NAMESPACE_URL, f'hooklight:art-ar:{item.get("srt", "organismo")}')),
            'Contexto declarado': context,
            'Fuentes encontradas': f'{source}\n{official_site}',
            'Nivel de confianza': 'Fuente y logo verificados' if checked else 'Pendiente de verificación visual',
        })
    return rows


def save_aliases(cur, data, brand_id):
    names = [data['corto'], data['oficial'], *data.get('alias', [])]
    for alias in names:
        normalized = normalize_brand_name(alias)
        result = cur.execute('''
            INSERT INTO brand_aliases (id, brand_id, alias, normalized_alias)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (normalized_alias) DO NOTHING
            RETURNING brand_id
        ''', (uuid5(NAMESPACE_URL, f'hooklight:catalog-aliased:{normalized}'), brand_id, alias, normalized)).fetchone()
        if not result:
            result = cur.execute('SELECT brand_id FROM brand_aliases WHERE normalized_alias = %s', (normalized,)).fetchone()
        if str(result['brand_id']) != brand_id:
            raise ValueError(f'El alias {alias} pertenece a otra ficha.')


def save_serena_family(cur, item, brand_id, date):
    family = 'serena-art'
    source = item['sitio']
    cur.execute('''INSERT INTO brand_domain_families VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING''', (family, item['corto'], source, date))
    cur.execute('''INSERT INTO brand_family_members (brand_id, family_id, source_url) VALUES (%s, %s, %s)
        ON CONFLICT (brand_id) DO NOTHING''', (brand_id, family, source))
    domains = {urlsplit(source).hostname.removeprefix('www.'): source, **item['dominios_adicionales']}
    for domain, evidence in domains.items():
        cur.execute('''INSERT INTO brand_family_domains (family_id, domain, purpose, source_url, verified_on)
            VALUES (%s, %s, 'identity', %s, %s) ON CONFLICT (family_id, domain) DO NOTHING''', (family, domain, evidence, date))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path, help='Copia fechada de la planilla')
    parser.add_argument('workbook', type=Path, help='Destino de la planilla QA')
    parser.add_argument('manifest', type=Path, help='Caché de logos de QA')
    args = parser.parse_args()
    if 'datos-locales' in {part.lower() for part in args.workbook.resolve().parts}:
        parser.error('Usá una copia de trabajo de QA.')
    dsn = os.environ['HOOKLIGHT_DATABASE_URL']
    endpoint = conninfo_to_dict(dsn)
    if endpoint.get('dbname') != 'qa_art' or endpoint.get('user') != 'qa_art' or endpoint.get('host') not in {'127.0.0.1', '/var/run/postgresql'}:
        parser.error('La carga requiere la conexión aislada qa_art.')

    catalog = json.loads(Path(__file__).with_name('catalogo_art_ar.json').read_text(encoding='utf-8'))
    manifest = json.loads(args.manifest.read_text(encoding='utf-8'))
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(20261119)")
            current = cur.execute('SELECT normalized_name, id::text FROM brand_catalog').fetchall()
            prepared = prepare_rows(catalog, manifest, {row['normalized_name']: row['id'] for row in current})
            export_brand_catalog_rows(args.backup, args.workbook, prepared)
            workbook_brands = {b['id']: b for b in parse_brand_catalog(args.workbook.read_bytes())}
            brands = [workbook_brands[row['ID marca']] for row in prepared]
            save_brand_rows(cur, brands)
            for entity, brand in zip(catalog['entidades'], brands, strict=True):
                save_aliases(cur, entity, brand['id'])
                if entity['corto'] == 'Serena ART':
                    save_serena_family(cur, entity, brand['id'], catalog['consultado'])
    print(json.dumps({'fichas': len(brands), 'art': sum('srt' in b for b in catalog['entidades']), 'organismos': 1}))


if __name__ == '__main__':
    main()
