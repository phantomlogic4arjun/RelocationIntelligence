"""Import NOAA nClimDiv monthly county climate observations."""

import argparse
import calendar
from collections import Counter
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relocation_intelligence.data_sources.noaa.nclimdiv import (
    ELEMENTS,
    FILES,
    iter_nclimdiv_records,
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

SOURCE_CODE = "noaa_nclimdiv"
DATASET_CODE = "nclimdiv_county_monthly"
SOURCE_URL = "https://www.ncei.noaa.gov/pub/data/cirs/climdiv/"
VINTAGE = "20261105"
BATCH_SIZE = 5000


def register_dataset(session: Session) -> Dataset:
    source_values = {
        "code": SOURCE_CODE,
        "name": "NOAA nClimDiv",
        "publisher": "National Oceanic and Atmospheric Administration",
        "base_url": SOURCE_URL,
        "description": (
            "Monthly county-level divisional temperature and precipitation "
            "observations derived from gridded climate data."
        ),
        "is_active": True,
    }

    source = session.scalar(select(DataSource).where(DataSource.code == SOURCE_CODE))

    if source is None:
        source = DataSource(**source_values)
        session.add(source)
        session.flush()
    else:
        for field, value in source_values.items():
            setattr(source, field, value)

    dataset_values = {
        "data_source_id": source.id,
        "dataset_code": DATASET_CODE,
        "name": "NOAA nClimDiv Monthly County Climate",
        "vintage": VINTAGE,
        "geography_type": "county",
        "period_start": date(1895, 1, 1),
        "period_end": date(2026, 12, 31),
        "source_url": SOURCE_URL,
        "coverage_notes": (
            "Monthly county and county-equivalent temperature and "
            "precipitation observations for the 50 states. Nine source "
            "GEOIDs do not match the current 2026 Census county geography "
            "vintage and are excluded from this import."
        ),
        "metadata_json": {
            "import_method": "noaa_nclimdiv_importer",
            "release": VINTAGE,
            "source_files": list(FILES.values()),
            "frequency": "monthly",
            "source_record_frequency": "annual_with_monthly_values",
            "geography_vintage": "2026",
            "batch_size": BATCH_SIZE,
        },
    }

    dataset = session.scalar(
        select(Dataset).where(
            Dataset.data_source_id == source.id,
            Dataset.dataset_code == DATASET_CODE,
            Dataset.vintage == VINTAGE,
        )
    )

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


def flush_batch(
    session: Session,
    dataset_id,
    rows: list[dict],
) -> int:
    if not rows:
        return 0

    statement = insert(IndicatorObservation).values(
        [{"dataset_id": dataset_id, **row} for row in rows]
    )

    statement = statement.on_conflict_do_update(
        index_elements=[
            "dataset_id",
            "geography_id",
            "indicator_code",
            "period_start",
            "period_end",
        ],
        set_={
            field: getattr(statement.excluded, field)
            for field in (
                "value",
                "unit",
                "suppression_status",
                "metadata_json",
            )
        }
        | {"updated_at": func.now()},
    )

    session.execute(statement)
    return len(rows)


def process_file(
    session: Session,
    path: Path,
    element_code: str,
    geography_ids: dict[str, object],
    dataset_id=None,
    execute: bool = False,
) -> dict:
    element = ELEMENTS[element_code]
    batch = []
    stats = Counter()
    unmatched_geoids = set()

    for record in iter_nclimdiv_records(path, element_code):
        geography_id = geography_ids.get(record.geoid)

        if geography_id is None:
            stats["unmatched_county_years"] += 1
            stats["unmatched_months"] += 12
            unmatched_geoids.add(record.geoid)
            continue

        stats["matched_county_years"] += 1

        for month, value in enumerate(record.values, start=1):
            period_start = date(record.year, month, 1)
            period_end = date(
                record.year,
                month,
                calendar.monthrange(record.year, month)[1],
            )

            if value is None:
                stats["missing_months"] += 1
            else:
                stats["available_months"] += 1

            stats["monthly_observations"] += 1

            if not execute:
                continue

            batch.append(
                {
                    "geography_id": geography_id,
                    "indicator_code": element["indicator_code"],
                    "value": value,
                    "unit": element["unit"],
                    "period_start": period_start,
                    "period_end": period_end,
                    "suppression_status": "missing" if value is None else None,
                    "metadata_json": {},
                }
            )

            if len(batch) >= BATCH_SIZE:
                stats["written_observations"] += flush_batch(
                    session,
                    dataset_id,
                    batch,
                )
                batch.clear()

    if batch:
        stats["written_observations"] += flush_batch(
            session,
            dataset_id,
            batch,
        )

    stats["unmatched_geoids"] = sorted(unmatched_geoids)
    return dict(stats)


def main():
    repository_root = Path(__file__).resolve().parents[5]
    default_data_dir = repository_root / "data/reference/noaa/nclimdiv"

    parser = argparse.ArgumentParser(
        description="Import NOAA nClimDiv monthly county observations."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir,
        help="Directory containing NOAA nClimDiv source files.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write validated observations to PostgreSQL.",
    )
    args = parser.parse_args()

    for filename in FILES.values():
        path = args.data_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"NOAA source file not found: {path}")

    session = get_session_factory()()

    try:
        geographies = session.scalars(
            select(Geography).where(
                Geography.geography_type == "county",
                Geography.vintage == "2026",
            )
        ).all()

        geography_ids = {geography.geoid: geography.id for geography in geographies}

        print(f"2026 county geographies loaded: {len(geography_ids):,}")
        print(f"Import mode: {'EXECUTE' if args.execute else 'DRY RUN'}")

        if args.execute:
            session.rollback()
            with session.begin():
                dataset = register_dataset(session)

                for name, filename in FILES.items():
                    element_code = "02" if name == "temperature" else "01"
                    print(f"\nProcessing {name}: {filename}")

                    stats = process_file(
                        session,
                        args.data_dir / filename,
                        element_code,
                        geography_ids,
                        dataset.id,
                        execute=True,
                    )

                    print_stats(name, stats)

            print("\nNOAA import transaction committed successfully.")

        else:
            for name, filename in FILES.items():
                element_code = "02" if name == "temperature" else "01"
                print(f"\nValidating {name}: {filename}")

                stats = process_file(
                    session,
                    args.data_dir / filename,
                    element_code,
                    geography_ids,
                )

                print_stats(name, stats)

            print("\nDry run only. No database records have been changed.")

    finally:
        session.close()


def print_stats(name: str, stats: dict):
    print(f"\n{name.upper()} import statistics")
    print(f"Matched county-year records: {stats['matched_county_years']:,}")
    print(f"Unmatched county-year records: {stats.get('unmatched_county_years', 0):,}")
    print(f"Monthly observations: {stats['monthly_observations']:,}")
    print(f"Available monthly values: {stats.get('available_months', 0):,}")
    print(f"Missing monthly values: {stats.get('missing_months', 0):,}")

    if "written_observations" in stats:
        print(f"Inserted or updated: {stats['written_observations']:,}")

    unmatched = stats["unmatched_geoids"]
    print(f"Unmatched GEOIDs: {len(unmatched)}")

    if unmatched:
        print(f"  {', '.join(unmatched)}")


if __name__ == "__main__":
    main()
