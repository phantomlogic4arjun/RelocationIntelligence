import argparse
from collections import Counter
from datetime import date
from uuid import uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relocation_intelligence.config.settings import get_settings
from relocation_intelligence.data_sources.census.acs import (
    ACS_DATASET_CODE,
    ACS_PERIOD_END,
    ACS_PERIOD_START,
    ACS_SOURCE_CODE,
    ACS_VINTAGE,
    VARIABLES,
    ACSRecord,
    fetch_acs_records,
)
from relocation_intelligence.infrastructure.database.models import (
    Dataset,
    DataSource,
    Geography,
    IndicatorObservation,
)
from relocation_intelligence.infrastructure.database.session import (
    get_session_factory,
)

GEOGRAPHY_TYPE_CANDIDATES = {
    "state": ("state",),
    "county": ("county",),
    "place": ("place", "census_designated_place"),
    "metropolitan_statistical_area": (
        "metropolitan_statistical_area",
        "micropolitan_statistical_area",
    ),
}

GEOGRAPHY_VINTAGES = {
    "state": "2024",
    "county": "2024",
    "place": "2024",
    "metropolitan_statistical_area": "2023",
}

INDICATOR_UNITS = {
    "B01003_001": "persons",
    "B01002_001": "years",
    "B19013_001": "USD",
    "B25064_001": "USD/month",
    "B25077_001": "USD",
    "B15003_001": "persons",
    "B15003_022": "persons",
    "B15003_023": "persons",
    "B15003_024": "persons",
    "B15003_025": "persons",
    "B17001_001": "persons",
    "B17001_002": "persons",
}

BACHELORS_COMPONENTS = (
    "B15003_022",
    "B15003_023",
    "B15003_024",
    "B15003_025",
)


class ACSImportError(ValueError):
    """Raised when ACS records cannot be safely imported."""


def resolve_geography(record: ACSRecord, geographies: dict):
    candidates = GEOGRAPHY_TYPE_CANDIDATES.get(record.geography_type)

    if candidates is None:
        raise ACSImportError(f"Unsupported ACS geography type: {record.geography_type}")

    vintage = GEOGRAPHY_VINTAGES[record.geography_type]

    for geography_type in candidates:
        geography = geographies.get((geography_type, record.geoid, vintage))

        if geography is not None:
            return geography

    return None


def build_derived_values(record: ACSRecord):
    values = record.values
    derived = []

    education_universe = values["B15003_001"].value
    education_components = [values[code].value for code in BACHELORS_COMPONENTS]

    if education_universe is not None and education_universe > 0:
        if all(value is not None for value in education_components):
            bachelors_count = sum(education_components, start=0)

            if bachelors_count > education_universe:
                raise ACSImportError(
                    "Bachelor's-or-higher count exceeds the "
                    f"education universe for geography {record.geoid}: "
                    f"{bachelors_count} > {education_universe}"
                )

            derived.append(
                {
                    "indicator_code": "B15003_BA_PLUS_PCT",
                    "value": bachelors_count / education_universe * 100,
                    "unit": "percent",
                    "metadata_json": {
                        "derived": True,
                        "method": "sum_of_bachelors_masters_professional_doctorate",
                        "component_indicators": list(BACHELORS_COMPONENTS),
                        "denominator_indicator": "B15003_001",
                        "margin_of_error_calculated": False,
                    },
                }
            )

    poverty_universe = values["B17001_001"].value
    below_poverty = values["B17001_002"].value

    if poverty_universe is not None and poverty_universe > 0 and below_poverty is not None:
        if below_poverty > poverty_universe:
            raise ACSImportError(
                "Below-poverty count exceeds the poverty universe "
                f"for geography {record.geoid}: "
                f"{below_poverty} > {poverty_universe}"
            )

        derived.append(
            {
                "indicator_code": "B17001_BELOW_POVERTY_PCT",
                "value": below_poverty / poverty_universe * 100,
                "unit": "percent",
                "metadata_json": {
                    "derived": True,
                    "method": "below_poverty_count_divided_by_poverty_universe",
                    "component_indicators": ["B17001_002"],
                    "denominator_indicator": "B17001_001",
                    "margin_of_error_calculated": False,
                },
            }
        )

    return derived


def build_observation_rows(records: list[ACSRecord], geographies: dict):
    rows = []
    missing = Counter()
    matched = Counter()
    seen = set()

    period_start = date.fromisoformat(ACS_PERIOD_START)
    period_end = date.fromisoformat(ACS_PERIOD_END)

    for record in records:
        record_key = (record.geography_type, record.geoid)

        if record_key in seen:
            raise ACSImportError(f"Duplicate ACS geography record: {record_key}")

        seen.add(record_key)

        geography = resolve_geography(record, geographies)

        if geography is None:
            missing[record.geography_type] += 1
            continue

        matched[record.geography_type] += 1

        for variable in VARIABLES:
            estimate = record.values[variable]
            moe = record.values[f"{variable}_MOE"]

            rows.append(
                {
                    "id": uuid4(),
                    "geography_id": geography.id,
                    "indicator_code": variable,
                    "value": estimate.value,
                    "unit": INDICATOR_UNITS[variable],
                    "period_start": period_start,
                    "period_end": period_end,
                    "margin_of_error": moe.value,
                    "suppression_status": estimate.special_status,
                    "metadata_json": {
                        "acs_estimate_variable": f"{variable}E",
                        "acs_moe_variable": f"{variable}M",
                        "estimate_special_status": estimate.special_status,
                        "moe_special_status": moe.special_status,
                        "geography_name_from_source": record.name,
                    },
                }
            )

        for item in build_derived_values(record):
            rows.append(
                {
                    "id": uuid4(),
                    "geography_id": geography.id,
                    "indicator_code": item["indicator_code"],
                    "value": item["value"],
                    "unit": item["unit"],
                    "period_start": period_start,
                    "period_end": period_end,
                    "margin_of_error": None,
                    "suppression_status": None,
                    "metadata_json": {
                        **item["metadata_json"],
                        "geography_name_from_source": record.name,
                    },
                }
            )

    return rows, matched, missing


def register_acs_dataset(session: Session):
    source = session.scalar(select(DataSource).where(DataSource.code == ACS_SOURCE_CODE))

    source_values = {
        "code": ACS_SOURCE_CODE,
        "name": "American Community Survey",
        "publisher": "U.S. Census Bureau",
        "base_url": "https://api.census.gov/data/2024/acs/acs5",
        "description": "2024 ACS 5-year detailed estimates and margins of error.",
        "is_active": True,
    }

    if source is None:
        source = DataSource(**source_values)
        session.add(source)
        session.flush()
    else:
        for field, value in source_values.items():
            setattr(source, field, value)

    dataset = session.scalar(
        select(Dataset).where(
            Dataset.data_source_id == source.id,
            Dataset.dataset_code == ACS_DATASET_CODE,
            Dataset.vintage == ACS_VINTAGE,
        )
    )

    dataset_values = {
        "data_source_id": source.id,
        "dataset_code": ACS_DATASET_CODE,
        "name": "2024 ACS 5-Year Detailed Tables",
        "vintage": ACS_VINTAGE,
        "geography_type": None,
        "period_start": date.fromisoformat(ACS_PERIOD_START),
        "period_end": date.fromisoformat(ACS_PERIOD_END),
        "source_url": "https://api.census.gov/data/2024/acs/acs5",
        "coverage_notes": (
            "States, counties, incorporated places, census-designated places, "
            "metropolitan statistical areas, and micropolitan statistical areas."
        ),
        "metadata_json": {
            "import_method": "census_acs_importer",
            "estimate_type": "5-year",
            "supported_geography_types": list(GEOGRAPHY_TYPE_CANDIDATES),
        },
    }

    if dataset is None:
        dataset = Dataset(**dataset_values)
        session.add(dataset)
    else:
        for field, value in dataset_values.items():
            if field == "metadata_json":
                dataset.metadata_json = {
                    **(dataset.metadata_json or {}),
                    **value,
                }
            else:
                setattr(dataset, field, value)

    session.flush()
    return dataset


def upsert_observations(
    session: Session,
    dataset: Dataset,
    observation_rows: list[dict],
):
    if not observation_rows:
        return 0

    total = 0
    batch_size = 1000

    update_fields = (
        "value",
        "unit",
        "margin_of_error",
        "suppression_status",
        "metadata_json",
    )

    for start in range(0, len(observation_rows), batch_size):
        batch = observation_rows[start : start + batch_size]

        values = [{"dataset_id": dataset.id, **row} for row in batch]

        statement = insert(IndicatorObservation).values(values)

        statement = statement.on_conflict_do_update(
            index_elements=[
                "dataset_id",
                "geography_id",
                "indicator_code",
                "period_start",
                "period_end",
            ],
            set_={field: getattr(statement.excluded, field) for field in update_fields}
            | {"updated_at": func.now()},
        )

        session.execute(statement)
        total += len(batch)

    return total


def fetch_all_acs_records(client: httpx.Client, api_key: str):
    records = []

    for geography_type in GEOGRAPHY_TYPE_CANDIDATES:
        batch = fetch_acs_records(client, api_key, geography_type)
        print(f"{geography_type}: {len(batch):,} ACS records")
        records.extend(batch)

    return records


def main():
    parser = argparse.ArgumentParser(
        description="Import 2024 ACS 5-year estimates into PostgreSQL."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write observations to PostgreSQL. Default is a dry run.",
    )
    args = parser.parse_args()

    api_key = get_settings().census_api_key

    print("Fetching 2024 ACS 5-year data...")

    with httpx.Client(timeout=httpx.Timeout(60.0)) as client:
        records = fetch_all_acs_records(client, api_key)

    print(f"\nTotal ACS geography records fetched: {len(records):,}")

    session = get_session_factory()()

    try:
        geographies = {
            (item.geography_type, item.geoid, item.vintage): item
            for item in session.scalars(select(Geography)).all()
        }

        observation_rows, matched, missing = build_observation_rows(
            records,
            geographies,
        )

        print("\nACS import validation")
        print("---------------------")
        print(f"Existing geography matches: {sum(matched.values()):,}")
        print(f"Unmatched ACS geographies: {sum(missing.values()):,}")

        for geography_type in GEOGRAPHY_TYPE_CANDIDATES:
            print(
                f"  {geography_type}: "
                f"{matched[geography_type]:,} matched, "
                f"{missing[geography_type]:,} unmatched"
            )

        print(f"Observation rows prepared: {len(observation_rows):,}")

        if not args.execute:
            print("\nDry run only. No database records have been changed.")
            return

        session.rollback()
        with session.begin():
            dataset = register_acs_dataset(session)
            total = upsert_observations(
                session,
                dataset,
                observation_rows,
            )

        print("\nACS import completed")
        print("---------------------")
        print(f"Observations inserted or updated: {total:,}")

    finally:
        session.close()


if __name__ == "__main__":
    main()
