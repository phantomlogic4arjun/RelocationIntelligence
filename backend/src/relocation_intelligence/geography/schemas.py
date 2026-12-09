from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from relocation_intelligence.geography.types import GeographyType


class GeographyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    geography_type: GeographyType
    geoid: str = Field(min_length=1, max_length=30)
    vintage: str = Field(default="unspecified", min_length=1, max_length=30)
    parent_id: UUID | None = None
    state_fips: str | None = Field(default=None, min_length=2, max_length=2)
    county_fips: str | None = Field(default=None, min_length=3, max_length=3)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    metadata_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name", "geoid", "vintage")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class GeographyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    geography_type: str
    geoid: str
    vintage: str
    parent_id: UUID | None
    state_fips: str | None
    county_fips: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    metadata_json: dict[str, Any]


class GeographyListResponse(BaseModel):
    items: list[GeographyResponse]
    total: int
    limit: int
    offset: int
