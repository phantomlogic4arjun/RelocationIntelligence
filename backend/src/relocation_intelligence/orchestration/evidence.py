from collections import defaultdict
from datetime import date
from statistics import fmean
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relocation_intelligence.infrastructure.database.models import (
    Dataset,
    DataSource,
    Geography,
    IndicatorObservation,
)


class EvidenceItem(BaseModel):
    evidence_id: str
    evidence_type: str
    observation_id: str | None = None

    geography_id: str
    geography_name: str
    geography_type: str
    geography_vintage: str

    indicator_code: str
    value: float | None = None
    unit: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    margin_of_error: float | None = None
    suppression_status: str | None = None

    annual_values: list[dict[str, Any]] = Field(default_factory=list)
    monthly_averages: list[dict[str, Any]] = Field(default_factory=list)

    source_observation_ids: list[str] = Field(default_factory=list)
    source_observation_count: int = 0

    dataset_code: str
    dataset_name: str
    vintage: str
    source_code: str
    source_name: str
    source_url: str | None = None


def _as_evidence_item(
    observation: IndicatorObservation,
    dataset: Dataset,
    source: DataSource,
    geography: Geography,
) -> EvidenceItem:
    observation_id = str(observation.id)

    return EvidenceItem(
        evidence_id=observation_id,
        evidence_type="observation",
        observation_id=observation_id,
        geography_id=str(observation.geography_id),
        geography_name=geography.name,
        geography_type=geography.geography_type,
        geography_vintage=geography.vintage,
        indicator_code=observation.indicator_code,
        value=(float(observation.value) if observation.value is not None else None),
        unit=observation.unit,
        period_start=(observation.period_start.isoformat() if observation.period_start else None),
        period_end=(observation.period_end.isoformat() if observation.period_end else None),
        margin_of_error=(
            float(observation.margin_of_error) if observation.margin_of_error is not None else None
        ),
        suppression_status=observation.suppression_status,
        source_observation_count=1,
        dataset_code=dataset.dataset_code,
        dataset_name=dataset.name,
        vintage=dataset.vintage,
        source_code=source.code,
        source_name=source.name,
        source_url=dataset.source_url or source.base_url,
    )


def _build_climate_summaries(
    rows: list[
        tuple[
            IndicatorObservation,
            Dataset,
            DataSource,
            Geography,
        ]
    ],
    complete_years: int = 10,
) -> list[EvidenceItem]:
    """Build traceable county-level NOAA summaries from monthly observations.

    Only calendar years with 12 valid monthly observations are included.
    Precipitation is summed; temperature is averaged.
    """

    grouped: dict[
        tuple[str, str],
        list[tuple[IndicatorObservation, Dataset, DataSource, Geography]],
    ] = defaultdict(list)

    for row in rows:
        observation, _, _, geography = row
        grouped[(str(geography.id), observation.indicator_code)].append(row)

    summaries: list[EvidenceItem] = []

    for (_, indicator_code), group_rows in grouped.items():
        valid_by_year: dict[
            int,
            dict[
                int,
                tuple[
                    IndicatorObservation,
                    Dataset,
                    DataSource,
                    Geography,
                ],
            ],
        ] = defaultdict(dict)

        for row in group_rows:
            observation = row[0]

            if observation.period_start is None or observation.value is None:
                continue

            if observation.suppression_status == "missing":
                continue

            valid_by_year[observation.period_start.year][observation.period_start.month] = row

        complete_year_list = [
            year
            for year, months in valid_by_year.items()
            if len(months) == 12 and all(month in months for month in range(1, 13))
        ]

        selected_years = sorted(complete_year_list)[-max(1, complete_years) :]

        if not selected_years:
            continue

        first_row = group_rows[0]
        _, dataset, source, geography = first_row

        annual_values: list[dict[str, Any]] = []
        monthly_values: dict[int, list[float]] = {month: [] for month in range(1, 13)}
        source_ids: list[str] = []

        for year in selected_years:
            monthly_rows = valid_by_year[year]
            values = [float(monthly_rows[month][0].value) for month in range(1, 13)]

            if indicator_code == "NOAA_PCPNCY":
                annual_value = sum(values)
                annual_method = "sum of 12 monthly precipitation values"
            elif indicator_code == "NOAA_TMPCCY":
                annual_value = fmean(values)
                annual_method = "mean of 12 monthly temperature values"
            else:
                annual_value = fmean(values)
                annual_method = "mean of 12 monthly values"

            annual_values.append(
                {
                    "year": year,
                    "value": round(annual_value, 4),
                    "unit": monthly_rows[1][0].unit,
                    "valid_months": 12,
                    "method": annual_method,
                }
            )

            for month in range(1, 13):
                observation = monthly_rows[month][0]
                monthly_values[month].append(float(observation.value))
                source_ids.append(str(observation.id))

        monthly_averages = [
            {
                "month": month,
                "value": round(fmean(values), 4),
                "unit": group_rows[0][0].unit,
                "valid_years": len(values),
            }
            for month, values in monthly_values.items()
            if values
        ]

        start_date = date(selected_years[0], 1, 1)
        end_date = date(selected_years[-1], 12, 31)

        summary_id = (
            f"summary:noaa_nclimdiv:{geography.id}:"
            f"{indicator_code}:{selected_years[0]}-{selected_years[-1]}"
        )

        summaries.append(
            EvidenceItem(
                evidence_id=summary_id,
                evidence_type="climate_summary",
                geography_id=str(geography.id),
                geography_name=geography.name,
                geography_type=geography.geography_type,
                geography_vintage=geography.vintage,
                indicator_code=indicator_code,
                unit=group_rows[0][0].unit,
                period_start=start_date.isoformat(),
                period_end=end_date.isoformat(),
                annual_values=annual_values,
                monthly_averages=monthly_averages,
                source_observation_ids=source_ids,
                source_observation_count=len(source_ids),
                dataset_code=dataset.dataset_code,
                dataset_name=dataset.name,
                vintage=dataset.vintage,
                source_code=source.code,
                source_name=source.name,
                source_url=dataset.source_url or source.base_url,
            )
        )

    return summaries


def retrieve_evidence(
    session: Session,
    geography_ids: list[str],
    indicator_codes: list[str] | None = None,
    source_codes: list[str] | None = None,
    limit: int = 5000,
) -> list[EvidenceItem]:
    if not geography_ids:
        return []

    try:
        parsed_ids = list(dict.fromkeys(UUID(value) for value in geography_ids))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("Evidence geography IDs must be valid UUIDs.") from exc

    selected_geographies = session.scalars(
        select(Geography).where(Geography.id.in_(parsed_ids))
    ).all()

    state_ids = [
        geography.id for geography in selected_geographies if geography.geography_type == "state"
    ]

    county_ids = []
    if state_ids:
        county_ids = session.scalars(
            select(Geography.id).where(
                Geography.parent_id.in_(state_ids),
                Geography.geography_type == "county",
            )
        ).all()

    retrieval_ids = list(dict.fromkeys([*parsed_ids, *county_ids]))

    available_sources = session.scalars(
        select(DataSource.code)
        .join(Dataset, Dataset.data_source_id == DataSource.id)
        .join(
            IndicatorObservation,
            IndicatorObservation.dataset_id == Dataset.id,
        )
        .where(IndicatorObservation.geography_id.in_(retrieval_ids))
        .distinct()
    ).all()

    if source_codes is not None:
        requested_sources = set(source_codes)
        available_sources = [code for code in available_sources if code in requested_sources]

    evidence: list[EvidenceItem] = []

    for source_code in available_sources:
        base_filters = [
            IndicatorObservation.geography_id.in_(retrieval_ids),
            DataSource.code == source_code,
        ]

        if indicator_codes:
            base_filters.append(IndicatorObservation.indicator_code.in_(indicator_codes))

        statement = (
            select(IndicatorObservation, Dataset, DataSource, Geography)
            .join(Dataset, IndicatorObservation.dataset_id == Dataset.id)
            .join(DataSource, Dataset.data_source_id == DataSource.id)
            .join(Geography, IndicatorObservation.geography_id == Geography.id)
            .where(*base_filters)
        )

        if source_code == "noaa_nclimdiv":
            latest_period = session.scalar(
                select(func.max(IndicatorObservation.period_start))
                .join(Dataset, IndicatorObservation.dataset_id == Dataset.id)
                .join(DataSource, Dataset.data_source_id == DataSource.id)
                .where(*base_filters)
            )

            if latest_period is None:
                continue

            # Fetch enough history to identify the latest ten complete years.
            cutoff = date(latest_period.year - 15, 1, 1)

            climate_rows = session.execute(
                statement.where(IndicatorObservation.period_start >= cutoff).order_by(
                    Geography.name,
                    IndicatorObservation.indicator_code,
                    IndicatorObservation.period_start,
                )
            ).all()

            evidence.extend(_build_climate_summaries(climate_rows))
        else:
            raw_rows = session.execute(
                statement.order_by(
                    IndicatorObservation.indicator_code,
                    Geography.name,
                    IndicatorObservation.period_start.desc(),
                ).limit(max(1, limit))
            ).all()

            evidence.extend(
                _as_evidence_item(
                    observation,
                    dataset,
                    source,
                    geography,
                )
                for observation, dataset, source, geography in raw_rows
            )

    return evidence
