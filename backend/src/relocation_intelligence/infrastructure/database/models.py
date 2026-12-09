from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from relocation_intelligence.infrastructure.database.base import Base


class UUIDPrimaryKey:
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Geography(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "geographies"
    __table_args__ = (
        UniqueConstraint(
            "geography_type",
            "geoid",
            "vintage",
            name="uq_geographies_type_geoid_vintage",
        ),
        Index("ix_geographies_name", "name"),
        Index("ix_geographies_parent", "parent_id"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    geography_type: Mapped[str] = mapped_column(String(40), nullable=False)
    geoid: Mapped[str] = mapped_column(String(30), nullable=False)
    vintage: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="unspecified",
        server_default="unspecified",
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="RESTRICT"),
        nullable=True,
    )
    state_fips: Mapped[str | None] = mapped_column(String(2))
    county_fips: Mapped[str | None] = mapped_column(String(3))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    metadata_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class DataSource(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "data_sources"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    publisher: Mapped[str] = mapped_column(String(200), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(1000))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )


class Dataset(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint(
            "data_source_id",
            "dataset_code",
            "vintage",
            name="uq_datasets_source_code_vintage",
        ),
        Index("ix_datasets_period", "period_start", "period_end"),
    )

    data_source_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    dataset_code: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    vintage: Mapped[str] = mapped_column(String(30), nullable=False)
    geography_type: Mapped[str | None] = mapped_column(String(40))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    source_url: Mapped[str | None] = mapped_column(String(1000))
    coverage_notes: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class IndicatorObservation(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "indicator_observations"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "geography_id",
            "indicator_code",
            "period_start",
            "period_end",
            name="uq_observations_dataset_geo_indicator_period",
        ),
        Index("ix_observations_indicator", "indicator_code"),
        Index("ix_observations_geography", "geography_id"),
    )

    dataset_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    )
    geography_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    indicator_code: Mapped[str] = mapped_column(String(100), nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    unit: Mapped[str | None] = mapped_column(String(50))
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    margin_of_error: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    sample_size: Mapped[int | None] = mapped_column(Integer)
    suppression_status: Mapped[str | None] = mapped_column(String(50))
    metadata_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class Assessment(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "assessments"
    __table_args__ = (Index("ix_assessments_status_created", "status", "created_at"),)

    name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="draft",
    )
    input_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class AssessmentCandidate(UUIDPrimaryKey, Base):
    __tablename__ = "assessment_candidates"
    __table_args__ = (
        UniqueConstraint(
            "assessment_id",
            "geography_id",
            name="uq_assessment_candidates_assessment_geography",
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    geography_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    display_order: Mapped[int | None] = mapped_column(Integer)


class ScoringCriterion(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "scoring_criteria"
    __table_args__ = (
        CheckConstraint(
            "default_weight >= 0 AND default_weight <= 1",
            name="ck_scoring_criteria_weight_range",
        ),
        Index("ix_scoring_criteria_dimension", "dimension"),
    )

    code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    dimension: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    default_weight: Mapped[Decimal] = mapped_column(
        Numeric(8, 4),
        nullable=False,
        default=Decimal("0.0"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )


class AssessmentPreference(UUIDPrimaryKey, Base):
    __tablename__ = "assessment_preferences"
    __table_args__ = (
        UniqueConstraint(
            "assessment_id",
            "criterion_id",
            name="uq_assessment_preferences_criterion",
        ),
        CheckConstraint(
            "weight >= 0 AND weight <= 1",
            name="ck_assessment_preferences_weight_range",
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    criterion_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scoring_criteria.id", ondelete="RESTRICT"),
        nullable=False,
    )
    weight: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    target_value: Mapped[dict | None] = mapped_column(JSON)
    preference_notes: Mapped[str | None] = mapped_column(Text)


class AgentExecution(UUIDPrimaryKey, Base):
    __tablename__ = "agent_executions"
    __table_args__ = (
        Index("ix_agent_executions_assessment", "assessment_id"),
        Index("ix_agent_executions_agent_status", "agent_name", "status"),
    )

    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    geography_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="RESTRICT"),
    )
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
    )
    model_provider: Mapped[str | None] = mapped_column(String(50))
    model_name: Mapped[str | None] = mapped_column(String(150))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    output_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))


class AssessmentResult(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "assessment_results"
    __table_args__ = (
        UniqueConstraint(
            "assessment_id",
            "geography_id",
            name="uq_assessment_results_assessment_geography",
        ),
        CheckConstraint(
            "overall_score IS NULL OR (overall_score >= 0 AND overall_score <= 100)",
            name="ck_assessment_results_score_range",
        ),
        Index("ix_assessment_results_rank", "assessment_id", "rank"),
    )

    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    geography_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    overall_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    rank: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    result_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class ScoreComponent(UUIDPrimaryKey, Base):
    __tablename__ = "score_components"
    __table_args__ = (
        UniqueConstraint(
            "result_id",
            "criterion_id",
            name="uq_score_components_result_criterion",
        ),
        CheckConstraint(
            "raw_score IS NULL OR (raw_score >= 0 AND raw_score <= 100)",
            name="ck_score_components_raw_range",
        ),
        CheckConstraint(
            "normalized_score IS NULL OR (normalized_score >= 0 AND normalized_score <= 100)",
            name="ck_score_components_normalized_range",
        ),
        Index("ix_score_components_criterion", "criterion_id"),
    )

    result_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessment_results.id", ondelete="CASCADE"),
        nullable=False,
    )
    criterion_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scoring_criteria.id", ondelete="RESTRICT"),
        nullable=False,
    )
    raw_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    normalized_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 4))
    weighted_score: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))
    rationale: Mapped[str | None] = mapped_column(Text)
    evidence_summary: Mapped[str | None] = mapped_column(Text)


class ScoreEvidence(UUIDPrimaryKey, Base):
    __tablename__ = "score_evidence"
    __table_args__ = (
        UniqueConstraint(
            "score_component_id",
            "observation_id",
            name="uq_score_evidence_component_observation",
        ),
    )

    score_component_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("score_components.id", ondelete="CASCADE"),
        nullable=False,
    )
    observation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("indicator_observations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    evidence_note: Mapped[str | None] = mapped_column(Text)


class GeographyRelationship(UUIDPrimaryKey, TimestampMixin, Base):
    __tablename__ = "geography_relationships"
    __table_args__ = (
        UniqueConstraint(
            "source_geography_id",
            "target_geography_id",
            "relationship_type",
            name="uq_geography_relationships_source_target_type",
        ),
        CheckConstraint(
            "source_geography_id <> target_geography_id",
            name="ck_geography_relationships_no_self_reference",
        ),
        Index(
            "ix_geography_relationships_target",
            "target_geography_id",
        ),
    )

    source_geography_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_geography_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("geographies.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )
    metadata_json: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )


class InvestigationEvent(UUIDPrimaryKey, Base):
    __tablename__ = "investigation_events"
    __table_args__ = (
        Index(
            "ix_investigation_events_assessment_created",
            "assessment_id",
            "created_at",
        ),
    )

    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assessments.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
