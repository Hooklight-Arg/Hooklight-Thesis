from io import BytesIO

from fastapi import HTTPException
from openpyxl import load_workbook
from .demographics import AGE_BANDS


EXPECTED_HEADERS = {
    "Nombre *": "first_name",
    "Apellido *": "last_name",
    "Correo institucional *": "email",
    "Área *": "area",
    "Rol o puesto *": "role",
    "Rango de edad *": "age",
    "Sede o localidad": "location",
}


def parse_participants_workbook(content: bytes) -> list[dict[str, str | int | None]]:
    if not content:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="El archivo supera el límite permitido de 5 MB.")
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="No se pudo leer el archivo. Utilice la plantilla Excel provista por Hooklight.") from exc
    if "Participantes" not in workbook.sheetnames:
        raise HTTPException(status_code=400, detail="El archivo no contiene la hoja Participantes.")

    sheet = workbook["Participantes"]
    headers = [sheet.cell(row=5, column=column).value for column in range(1, 8)]
    site_column = headers[6] == 'Sede'
    if site_column:
        headers[6] = 'Sede o localidad'
    # Keep previously downloaded templates importable; new exports use the current label.
    if headers[5] == "Banda etaria *":
        headers[5] = "Rango de edad *"
    if headers != list(EXPECTED_HEADERS):
        raise HTTPException(status_code=400, detail="La estructura de la plantilla fue modificada. Descargue una copia nueva y conserve los encabezados.")

    participants: list[dict[str, str | int | None]] = []
    seen = {}
    for row_number, values in enumerate(sheet.iter_rows(min_row=6, max_col=7, values_only=True), start=6):
        if not any(value not in (None, "") for value in values):
            continue
        row = dict(zip(EXPECTED_HEADERS.values(), values))
        email = str(row.get("email") or "").strip().lower()
        if email and email in seen:
            raise HTTPException(status_code=400, detail=f'El correo "{email}" está repetido en las filas {seen[email]} y {row_number} de la hoja Participantes. Revisá esas filas y dejá cada dirección una sola vez antes de volver a subir el archivo. No se incorporó este archivo.')
        age = str(row.get("age") or "").strip()
        if age not in AGE_BANDS:
            raise HTTPException(status_code=400, detail=f"El rango de edad de la fila {row_number} es obligatorio y debe ser uno de: {', '.join(AGE_BANDS)}.")
        required = ("first_name", "last_name", "email", "area", "role", "age")
        if any(row.get(field) in (None, "") for field in required):
            raise HTTPException(status_code=400, detail=f"La fila {row_number} tiene campos obligatorios sin completar.")
        if "@" not in email or "." not in email.split("@")[-1]:
            raise HTTPException(status_code=400, detail=f"El correo institucional de la fila {row_number} no es válido.")
        seen[email] = row_number
        participants.append({
            "first_name": str(row["first_name"]).strip(),
            "last_name": str(row["last_name"]).strip(),
            "email": email,
            "area": str(row["area"]).strip(),
            "role": str(row["role"]).strip(),
            "age": age,
            "source_row": row_number,
            "site_name" if site_column else "location": str(row["location"]).strip() if row.get("location") not in (None, "") else None,
        })
    if not participants:
        raise HTTPException(status_code=400, detail="La plantilla no contiene personas para incorporar.")
    if len(participants) > 1000:
        raise HTTPException(status_code=400, detail="La plantilla no puede contener más de 1000 personas.")
    return participants
