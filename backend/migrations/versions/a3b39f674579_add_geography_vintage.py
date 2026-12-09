"""add geography vintage

Revision ID: a3b39f674579
Revises: a76fb290d1c8
Create Date: 2026-11-25 22:21:15.391478
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3b39f674579"
down_revision: str | Sequence[str] | None = "a76fb290d1c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add the column as nullable so existing rows can be backfilled.
    op.add_column(
        "geographies",
        sa.Column("vintage", sa.String(length=30), nullable=True),
    )

    # Preserve source vintages already recorded in geography metadata.
    op.execute(
        """
        UPDATE geographies
        SET vintage = COALESCE(
            NULLIF(metadata_json ->> 'vintage', ''),
            'unspecified'
        )
        """
    )

    # Enforce the new non-null field and its default for future inserts.
    op.alter_column(
        "geographies",
        "vintage",
        existing_type=sa.String(length=30),
        nullable=False,
        server_default="unspecified",
    )

    op.drop_constraint(
        "uq_geographies_type_geoid",
        "geographies",
        type_="unique",
    )

    op.create_unique_constraint(
        "uq_geographies_type_geoid_vintage",
        "geographies",
        ["geography_type", "geoid", "vintage"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_geographies_type_geoid_vintage",
        "geographies",
        type_="unique",
    )

    op.create_unique_constraint(
        "uq_geographies_type_geoid",
        "geographies",
        ["geography_type", "geoid"],
    )

    op.drop_column("geographies", "vintage")
