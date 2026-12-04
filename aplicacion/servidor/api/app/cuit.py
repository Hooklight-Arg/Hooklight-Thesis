"""Canonical representation of the optional organization CUIT."""
import re

from pydantic import BeforeValidator
from typing import Annotated


def normalize_cuit(value):
    if value is None or isinstance(value, str) and not value.strip():
        return None
    if isinstance(value, str):
        value = value.strip()
        if re.fullmatch(r"30-[0-9]{8}-[0-9]", value):
            value = value.replace("-", "")
        if re.fullmatch(r"30[0-9]{9}", value):
            weights = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
            remainder = sum(int(digit) * weight for digit, weight in zip(value[:10], weights)) % 11
            if (11 - remainder) % 11 == int(value[-1]):
                return value
    raise ValueError("Ingresá un CUIT de persona jurídica válido, con prefijo 30.")


OrganizationCUIT = Annotated[str | None, BeforeValidator(normalize_cuit)]
