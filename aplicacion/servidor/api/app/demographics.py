"""One demographic vocabulary; numeric conversion is for historical reads only."""
from typing import Literal, get_args

AgeBand = Literal["18-25", "26-35", "36-45", "46-55", "56+"]
AGE_BANDS = get_args(AgeBand)


def historical_age_band(value) -> str | None:
    if value in AGE_BANDS:
        return value
    if str(value).isdigit() and 18 <= int(value) <= 100:
        age = int(value)
        return next(band for maximum, band in zip((25, 35, 45, 55, 100), AGE_BANDS) if age <= maximum)
    return None
