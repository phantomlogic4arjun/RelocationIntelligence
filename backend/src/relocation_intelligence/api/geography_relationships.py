from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from relocation_intelligence.geography.relationship_schemas import (
    GeographyRelationshipCreate,
    GeographyRelationshipListResponse,
    GeographyRelationshipResponse,
)
from relocation_intelligence.geography.relationship_service import (
    GeographyRelationshipConflictError,
    GeographyRelationshipNotFoundError,
    GeographyRelationshipValidationError,
    create_geography_relationship,
    list_geography_relationships,
)
from relocation_intelligence.geography.types import GeographyRelationshipType
from relocation_intelligence.infrastructure.database.dependencies import get_db

router = APIRouter(prefix="/geography-relationships", tags=["geography-relationships"])

DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "",
    response_model=GeographyRelationshipResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_geography_relationship_endpoint(
    data: GeographyRelationshipCreate,
    session: DatabaseSession,
):
    try:
        return create_geography_relationship(session, data)
    except GeographyRelationshipNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source or target geography was not found.",
        ) from None
    except GeographyRelationshipConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The geography relationship already exists or conflicts with a database constraint."
            ),
        ) from None
    except GeographyRelationshipValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from None


@router.get("", response_model=GeographyRelationshipListResponse)
def list_geography_relationships_endpoint(
    session: DatabaseSession,
    source_geography_id: UUID | None = None,
    target_geography_id: UUID | None = None,
    relationship_type: GeographyRelationshipType | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    items, total = list_geography_relationships(
        session,
        source_geography_id=source_geography_id,
        target_geography_id=target_geography_id,
        relationship_type=relationship_type,
        limit=limit,
        offset=offset,
    )

    return GeographyRelationshipListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )
