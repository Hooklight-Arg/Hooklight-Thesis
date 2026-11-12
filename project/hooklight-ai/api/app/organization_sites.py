"""Workplace sites; personal consent addresses never supply these dimensions."""
from uuid import UUID, uuid4
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IntakeSiteInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=1, max_length=120)
    country: str = Field(min_length=1, max_length=80)
    province: str = Field(min_length=1, max_length=120)
    department: str = Field(min_length=1, max_length=120)
    locality: str = Field(min_length=1, max_length=120)

    @field_validator('name', 'country', 'province', 'department', 'locality')
    @classmethod
    def visible(cls, value):
        if value is None:
            return value
        value = value.strip()
        if not value or any(unicodedata.category(c).startswith('C') for c in value):
            raise ValueError('Complete un valor visible para la sede.')
        return value


def site_snapshot(row):
    """A frozen dimension travels with recipients without consulting residence."""
    if not row.get('site_id'):
        return None
    return dict(id=str(row['site_id']), **{
        key: row.get('site_' + key) for key in ('name', 'country', 'province', 'department', 'locality')})


