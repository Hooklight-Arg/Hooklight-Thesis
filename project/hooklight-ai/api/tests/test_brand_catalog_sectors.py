from uuid import UUID

import pytest

from app.brand_catalog_sectors import catalog_group


@pytest.mark.parametrize(("sector", "label"), [
    ("Riesgos del trabajo (ART)", "Seguros y ART"),
    (" organismo PÚBLICO ", "Organismos públicos"),
    ("Contable e impositivo", "Organismos públicos"),
    ("Energía y combustibles", "Servicios públicos y energía"),
    ("Tecnología / mensajería", "Redes sociales y mensajería"),
    ("Educación", "Educación"),
    ("Consumo masivo", "Otros"),
    ("Sector futuro", "Otros"),
    (None, "Otros"),
])
def test_catalog_sector_groups(sector, label):
    assert catalog_group(sector) == label


def test_editorial_corrections_only_apply_to_legacy_sectors():
    water = UUID("935474df-df84-48f5-9dc3-761bf1346de9")
    payments = UUID("04624e67-48df-4cf6-b9a7-228549d18dfd")
    assert catalog_group("Gobierno y servicios públicos", water) == "Servicios públicos y energía"
    assert catalog_group("Bancario y financiero", payments) == "Billeteras y pagos"
    assert catalog_group("Bancos", payments) == "Bancos"
