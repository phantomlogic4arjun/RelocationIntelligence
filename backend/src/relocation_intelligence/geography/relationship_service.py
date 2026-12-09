from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relocation_intelligence.geography.relationship_schemas import (
    GeographyRelationshipCreate,
)
from relocation_intelligence.geography.types import (
    GeographyRelationshipType,
    GeographyType,
)
from relocation_intelligence.infrastructure.database.models import (
    Geography,
    GeographyRelationship,
)


class GeographyRelationshipNotFoundError(Exception):
    pass


class GeographyRelationshipConflictError(Exception):
    pass


class GeographyRelationshipValidationError(Exception):
    pass


def create_geography_relationship(
    session: Session,
    data: GeographyRelationshipCreate,
) -> GeographyRelationship:
    source = session.get(Geography, data.source_geography_id)
    target = session.get(Geography, data.target_geography_id)

    if source is None or target is None:
        raise GeographyRelationshipNotFoundError

    if source.id == target.id:
        raise GeographyRelationshipValidationError(
            "A geography cannot have a relationship with itself."
        )

    if data.relationship_type == GeographyRelationshipType.CONTAINS:
        valid_metro_relationship = (
            source.geography_type
            in {
                GeographyType.METROPOLITAN_STATISTICAL_AREA.value,
                GeographyType.MICROPOLITAN_STATISTICAL_AREA.value,
            }
            and target.geography_type == GeographyType.COUNTY.value
        )

        if not valid_metro_relationship:
            raise GeographyRelationshipValidationError(
                "The contains relationship currently supports "
                "metropolitan or micropolitan areas containing counties."
            )

    relationship = GeographyRelationship(
        source_geography_id=data.source_geography_id,
        target_geography_id=data.target_geography_id,
        relationship_type=data.relationship_type.value,
        metadata_json=data.metadata_json,
    )

    session.add(relationship)

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise GeographyRelationshipConflictError(
            "This geography relationship already exists or violates a database constraint."
        ) from exc

    session.refresh(relationship)
    return relationship


def list_geography_relationships(
    session: Session,
    *,
    source_geography_id: UUID | None = None,
    target_geography_id: UUID | None = None,
    relationship_type: GeographyRelationshipType | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[GeographyRelationship], int]:
    statement = select(GeographyRelationship)
    count_statement = select(func.count()).select_from(GeographyRelationship)

    if source_geography_id is not None:
        statement = statement.where(
            GeographyRelationship.source_geography_id == source_geography_id
        )
        count_statement = count_statement.where(
            GeographyRelationship.source_geography_id == source_geography_id
        )

    if target_geography_id is not None:
        statement = statement.where(
            GeographyRelationship.target_geography_id == target_geography_id
        )
        count_statement = count_statement.where(
            GeographyRelationship.target_geography_id == target_geography_id
        )

    if relationship_type is not None:
        statement = statement.where(
            GeographyRelationship.relationship_type == relationship_type.value
        )
        count_statement = count_statement.where(
            GeographyRelationship.relationship_type == relationship_type.value
        )

    total = session.scalar(count_statement) or 0

    items = list(
        session.scalars(
            statement.order_by(GeographyRelationship.created_at.desc()).limit(limit).offset(offset)
        )
    )

    return items, total
