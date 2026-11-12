"""Read the academic brand catalog without executing spreadsheet content."""

from io import BytesIO
from uuid import UUID

from openpyxl import load_workbook

from .brand_matching import normalize_brand_name


class SimulationWorkbookError(ValueError):
    pass


REQUIRED_HEADERS = (
    "Organización / marca",
    "Sector",
    "Sitio web oficial",
    "Fuente pública utilizada",
    "Servicios digitales / contexto",
    "Autorización para simulaciones",
    "ID marca",
)


def parse_brand_catalog(content: bytes) -> list[dict[str, str | None]]:
    if not content or len(content) > 5 * 1024 * 1024:
        raise SimulationWorkbookError("Seleccioná un archivo .xlsx de hasta 5 MB.")
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        if "Catálogo de marcas" not in workbook.sheetnames:
            raise SimulationWorkbookError("Falta la hoja Catálogo de marcas.")
        sheet = workbook["Catálogo de marcas"]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows, ())
        positions = {str(value).strip(): index for index, value in enumerate(headers) if value is not None}
        if any(header not in positions for header in REQUIRED_HEADERS):
            raise SimulationWorkbookError("La hoja Catálogo de marcas no conserva sus columnas requeridas.")

        def cell(row, header):
            index = positions.get(header)
            value = row[index] if index is not None and index < len(row) else None
            return str(value).strip() if value is not None else None

        brands = []
        seen = set()
        for number, row in enumerate(rows, start=2):
            name = cell(row, "Organización / marca")
            if not name:
                continue
            if number > 1001:
                raise SimulationWorkbookError("El catálogo supera las 1000 filas permitidas.")
            normalized = normalize_brand_name(name)
            if not normalized or normalized in seen:
                raise SimulationWorkbookError(f"Marca duplicada o inválida en la fila {number}.")
            seen.add(normalized)
            if (cell(row, "Autorización para simulaciones") or "").casefold() != "autorizado":
                raise SimulationWorkbookError(f"La fila {number} no indica Autorizado.")
            brand_id = cell(row, "ID marca")
            try:
                brand_id = str(UUID(brand_id or ""))
            except ValueError as exc:
                raise SimulationWorkbookError(f"ID marca inválido en la fila {number}.") from exc
            brands.append({
                "id": brand_id,
                "canonical_name": name,
                "normalized_name": normalized,
                "sector": cell(row, "Sector"),
                "origin": cell(row, "Origen"),
                "scope": cell(row, "Alcance"),
                "organization_type": cell(row, "Tipo"),
                "official_website": cell(row, "Sitio web oficial"),
                "official_source": cell(row, "Fuente pública utilizada"),
                "visual_source": cell(row, "Fuente visual oficial"),
                "official_email": cell(row, "Correo oficial"),
                "local_context": cell(row, "Servicios digitales / contexto"),
            })
        if not brands:
            raise SimulationWorkbookError("El catálogo no contiene marcas.")
        return brands
    except SimulationWorkbookError:
        raise
    except Exception as exc:
        raise SimulationWorkbookError("No se pudo leer la planilla .xlsx.") from exc


def parse_company_systems(content: bytes) -> list[dict[str, str | None]]:
    if not content or len(content) > 5 * 1024 * 1024:
        raise SimulationWorkbookError("Seleccioná un archivo .xlsx de hasta 5 MB.")
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        if "Sistemas por empresa" not in workbook.sheetnames:
            raise SimulationWorkbookError("Falta la hoja Sistemas por empresa.")
        rows = workbook["Sistemas por empresa"].iter_rows(values_only=True)
        headers = next(rows, ())
        positions = {str(value).strip(): index for index, value in enumerate(headers) if value is not None}
        required = ("Empresa", "Sistema o marca", "Tipo", "Uso declarado", "Contexto local")
        if any(header not in positions for header in required):
            raise SimulationWorkbookError("La hoja Sistemas por empresa no conserva sus columnas requeridas.")

        def cell(row, header):
            index = positions.get(header)
            value = row[index] if index is not None and index < len(row) else None
            return str(value).strip() if value is not None else None

        systems = []
        seen = set()
        for number, row in enumerate(rows, start=2):
            name = cell(row, "Sistema o marca")
            if not name:
                continue
            if number > 1001:
                raise SimulationWorkbookError("La hoja Sistemas por empresa supera las 1000 filas permitidas.")
            company = cell(row, "Empresa")
            if not company:
                raise SimulationWorkbookError(f"Falta la empresa en la fila {number} de Sistemas por empresa.")
            key = (normalize_brand_name(company), normalize_brand_name(name))
            if not all(key) or key in seen:
                raise SimulationWorkbookError(f"Sistema duplicado o inválido en la fila {number}.")
            seen.add(key)
            kind = normalize_brand_name(cell(row, "Tipo") or "")
            visibility = (
                "public" if kind in {"publico", "publica"} else
                "custom_internal" if "propio" in kind or "interno personalizado" in kind else
                "commercial_internal_use"
            )
            systems.append({
                "company_name": company,
                "name": name,
                "normalized_name": key[1],
                "sector": cell(row, "Rubro"),
                "visibility": visibility,
                "declared_usage": cell(row, "Uso declarado"),
                "local_context": cell(row, "Contexto local"),
                "effective_context": cell(row, "Contexto efectivo"),
            })
        return systems
    except SimulationWorkbookError:
        raise
    except Exception as exc:
        raise SimulationWorkbookError("No se pudo leer la hoja Sistemas por empresa.") from exc
