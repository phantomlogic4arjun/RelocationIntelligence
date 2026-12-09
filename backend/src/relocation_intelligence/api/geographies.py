from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from relocation_intelligence.geography.schemas import (
    GeographyCreate,
    GeographyListResponse,
    GeographyResponse,
)
from relocation_intelligence.geography.service import (
    GeographyConflictError,
    GeographyNotFoundError,
    GeographyValidationError,
    create_geography,
    get_geography,
    list_geographies,
)
from relocation_intelligence.geography.types import GeographyType
from relocation_intelligence.infrastructure.database.dependencies import get_db

router = APIRouter(prefix="/geographies", tags=["geographies"])

DatabaseSession = Annotated[Session, Depends(get_db)]


@router.post(
    "",
    response_model=GeographyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_geography_endpoint(
    data: GeographyCreate,
    session: DatabaseSession,
) -> GeographyResponse:
    try:
        return create_geography(session, data)
    except GeographyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GeographyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except GeographyValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("", response_model=GeographyListResponse)
def list_geographies_endpoint(
    session: DatabaseSession,
    geography_type: GeographyType | None = None,
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> GeographyListResponse:
    items, total = list_geographies(
        session,
        geography_type=geography_type,
        search=search,
        limit=limit,
        offset=offset,
    )
    return GeographyListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{geography_id}", response_model=GeographyResponse)
def get_geography_endpoint(
    geography_id: UUID,
    session: DatabaseSession,
) -> GeographyResponse:
    try:
        return get_geography(session, geography_id)
    except GeographyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
