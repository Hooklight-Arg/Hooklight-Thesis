from io import BytesIO

from fastapi import HTTPException
from openpyxl import load_workbook


EXPECTED_HEADERS = {
    "Nombre *": "first_name",
    "Apellido *": "last_name",
    "Correo institucional *": "email",
    "Área *": "area",
    "Rol o puesto *": "role",
    "Edad *": "age",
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
    if headers != list(EXPECTED_HEADERS):
        raise HTTPException(status_code=400, detail="La estructura de la plantilla fue modificada. Descargue una copia nueva y conserve los encabezados.")

    participants: list[dict[str, str | int | None]] = []
    for row_number, values in enumerate(sheet.iter_rows(min_row=6, max_col=7, values_only=True), start=6):
        if not any(value not in (None, "") for value in values):
            continue
        row = dict(zip(EXPECTED_HEADERS.values(), values))
        required = ("first_name", "last_name", "email", "area", "role", "age")
        if any(row.get(field) in (None, "") for field in required):
            raise HTTPException(status_code=400, detail=f"La fila {row_number} tiene campos obligatorios sin completar.")
        try:
            age = int(row["age"])
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"La edad indicada en la fila {row_number} no es válida.") from exc
        if age < 18 or age > 100:
            raise HTTPException(status_code=400, detail=f"La edad indicada en la fila {row_number} debe estar entre 18 y 100 años.")
        email = str(row["email"]).strip()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise HTTPException(status_code=400, detail=f"El correo institucional de la fila {row_number} no es válido.")
        participants.append({
            "first_name": str(row["first_name"]).strip(),
            "last_name": str(row["last_name"]).strip(),
            "email": email,
            "area": str(row["area"]).strip(),
            "role": str(row["role"]).strip(),
            "age": age,
            "location": str(row["location"]).strip() if row.get("location") not in (None, "") else None,
        })
    if not participants:
        raise HTTPException(status_code=400, detail="La plantilla no contiene personas para incorporar.")
    if len(participants) > 1000:
        raise HTTPException(status_code=400, detail="La plantilla no puede contener más de 1000 personas.")
    return participants
