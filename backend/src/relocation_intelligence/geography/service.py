from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relocation_intelligence.geography.schemas import GeographyCreate
from relocation_intelligence.geography.types import GeographyType
from relocation_intelligence.infrastructure.database.models import Geography


class GeographyNotFoundError(Exception):
    pass


class GeographyConflictError(Exception):
    pass


class GeographyValidationError(Exception):
    pass


PARENT_TYPES: dict[GeographyType, set[GeographyType]] = {
    GeographyType.STATE: {GeographyType.COUNTRY},
    GeographyType.COUNTY: {GeographyType.STATE},
    GeographyType.COUNTY_SUBDIVISION: {GeographyType.COUNTY},
    GeographyType.PLACE: {GeographyType.STATE},
    GeographyType.CENSUS_DESIGNATED_PLACE: {GeographyType.STATE},
    GeographyType.METROPOLITAN_STATISTICAL_AREA: {GeographyType.COUNTRY},
    GeographyType.MICROPOLITAN_STATISTICAL_AREA: {GeographyType.COUNTRY},
    GeographyType.CENSUS_TRACT: {GeographyType.COUNTY},
}


def get_geography(session: Session, geography_id: UUID) -> Geography:
    geography = session.get(Geography, geography_id)
    if geography is None:
        raise GeographyNotFoundError("Geography not found")
    return geography


def create_geography(
    session: Session,
    data: GeographyCreate,
) -> Geography:
    if data.parent_id is not None:
        parent = session.get(Geography, data.parent_id)
        if parent is None:
            raise GeographyNotFoundError("Parent geography not found")

        allowed_parents = PARENT_TYPES.get(data.geography_type)
        if allowed_parents is not None and parent.geography_type not in {
            item.value for item in allowed_parents
        }:
            raise GeographyValidationError(
                f"{data.geography_type.value} cannot have a {parent.geography_type} parent"
            )

    geography = Geography(
        name=data.name,
        geography_type=data.geography_type.value,
        geoid=data.geoid,
        vintage=data.vintage,
        parent_id=data.parent_id,
        state_fips=data.state_fips,
        county_fips=data.county_fips,
        latitude=data.latitude,
        longitude=data.longitude,
        metadata_json=data.metadata_json,
    )

    session.add(geography)

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise GeographyConflictError(
            "A geography with this type, GEOID, and vintage already exists"
        ) from exc

    session.refresh(geography)
    return geography


def list_geographies(
    session: Session,
    *,
    geography_type: GeographyType | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Geography], int]:
    statement = select(Geography)
    count_statement = select(func.count()).select_from(Geography)

    if geography_type is not None:
        statement = statement.where(Geography.geography_type == geography_type.value)
        count_statement = count_statement.where(Geography.geography_type == geography_type.value)

    if search:
        search_pattern = f"%{search.strip()}%"
        statement = statement.where(Geography.name.ilike(search_pattern))
        count_statement = count_statement.where(Geography.name.ilike(search_pattern))

    total = session.scalar(count_statement) or 0

    items = list(session.scalars(statement.order_by(Geography.name).limit(limit).offset(offset)))

    return items, total
