from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from relocation_intelligence.geography.types import GeographyRelationshipType


class GeographyRelationshipCreate(BaseModel):
    source_geography_id: UUID
    target_geography_id: UUID
    relationship_type: GeographyRelationshipType
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class GeographyRelationshipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_geography_id: UUID
    target_geography_id: UUID
    relationship_type: str
    metadata_json: dict[str, Any]


class GeographyRelationshipListResponse(BaseModel):
    items: list[GeographyRelationshipResponse]
    total: int
    limit: int
    offset: int
