"""One-time LOCAL seed for the academic catalog; later updates use the panel."""

import json
import os
import sys
from pathlib import Path

import psycopg

from app.brand_catalog_repository import save_brand_rows
from app.runtime_config import is_local_environment
from app.simulation_workbook import parse_brand_catalog


def main() -> None:
    if not is_local_environment():
        raise SystemExit("El catálogo académico solo se importa en LOCAL.")
    if len(sys.argv) != 2:
        raise SystemExit("Indicá la ruta al archivo Información de simulación.xlsx.")
    brands = parse_brand_catalog(Path(sys.argv[1]).read_bytes())
    with psycopg.connect(os.environ["HOOKLIGHT_DATABASE_URL"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM brand_catalog")
            before = cursor.fetchone()[0]
            save_brand_rows(cursor, brands)
            cursor.execute("SELECT COUNT(*) FROM brand_catalog")
            after = cursor.fetchone()[0]
    print(json.dumps({"catalog_rows_in_file": len(brands), "database_before": before, "database_after": after}))


if __name__ == "__main__":
    main()
