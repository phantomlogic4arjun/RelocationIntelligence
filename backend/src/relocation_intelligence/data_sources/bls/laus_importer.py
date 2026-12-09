"""Import BLS Local Area Unemployment Statistics into PostgreSQL."""

import argparse
import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relocation_intelligence.data_sources.bls.laus import (
    LAUSCatalog,
    _parse_footnote_codes,
    load_laus_catalog,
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

SOURCE_CODE = "bls_laus"
DATASET_CODE = "laus_area_statistics"
SOURCE_URL = "https://download.bls.gov/pub/time.series/la/"

SUPPORTED_AREA_TYPES = {
    "A": "state",
    "B": "metropolitan_statistical_area",
    "D": "micropolitan_statistical_area",
    "F": "county",
}

GEOGRAPHY_VINTAGES = {
    "state": "2026",
    "county": "2026",
    "metropolitan_statistical_area": "2023",
    "micropolitan_statistical_area": "2023",
}

MEASURE_UNITS = {
    "03": "percent",
    "04": "thousands_of_persons",
    "05": "thousands_of_persons",
    "06": "thousands_of_persons",
    "07": "percent",
    "08": "percent",
    "09": "thousands_of_persons",
}

MEASURE_NAMES = {
    "03": "unemployment_rate",
    "04": "unemployment",
    "05": "employment",
    "06": "labor_force",
    "07": "employment_population_ratio",
    "08": "labor_force_participation_rate",
    "09": "civilian_noninstitutional_population",
}

OBSERVATION_HEADERS = (
    "series_id",
    "year",
    "period",
    "value",
    "footnote_codes",
)


class LAUSImportError(ValueError):
    """Raised when LAUS observations cannot be safely imported."""


@dataclass(frozen=True)
class LAUSObservation:
    series_id: str
    year: int
    period: str
    value: Decimal | None
    footnote_codes: tuple[str, ...]
    source_file: str
    source_line: int


STATE_LAUS_FILE_NAMES = frozenset(
    """
    Alabama Alaska Arizona Arkansas California Colorado Connecticut
    Delaware DistrictOfColumbia Florida Georgia Hawaii Idaho Illinois
    Indiana Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts
    Michigan Minnesota Mississippi Missouri Montana Nebraska Nevada
    NewHampshire NewJersey NewMexico NewYork NorthCarolina NorthDakota
    Ohio Oklahoma Oregon Pennsylvania RhodeIsland SouthCarolina
    SouthDakota Tennessee Texas Utah Vermont Virginia Washington
    WestVirginia Wisconsin Wyoming PuertoRico
    """.split()
)


def discover_state_data_files(directory: str | Path) -> list[Path]:
    """Find state-specific BLS files, excluding national aggregate files."""
    root = Path(directory)
    pattern = re.compile(r"^la\.data\.\d{2}\.(?P<state>[A-Za-z]+)$")

    files = sorted(
        path
        for path in root.glob("la.data.*")
        if path.is_file()
        and (match := pattern.fullmatch(path.name))
        and match.group("state") in STATE_LAUS_FILE_NAMES
    )

    if not files:
        raise LAUSImportError(
            f"No state-specific LAUS observation files found in {root}. "
            "Expected files such as la.data.45.Pennsylvania."
        )

    return files


def read_laus_observations(path: str | Path):
    """Stream and validate observations from one BLS tab-separated file."""
    source_path = Path(path)

    try:
        with source_path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source, delimiter="\t")

            if reader.fieldnames is None:
                raise LAUSImportError(f"{source_path.name} is empty")

            reader.fieldnames = [field.strip().lstrip("\ufeff") for field in reader.fieldnames]

            if len(reader.fieldnames) != len(set(reader.fieldnames)):
                raise LAUSImportError(f"{source_path.name} contains duplicate headers")

            missing = set(OBSERVATION_HEADERS).difference(reader.fieldnames)
            if missing:
                raise LAUSImportError(f"{source_path.name} is missing columns: {sorted(missing)}")

            for line_number, row in enumerate(reader, start=2):
                if None in row:
                    raise LAUSImportError(
                        f"{source_path.name} line {line_number} "
                        "contains more fields than its header"
                    )

                normalized = {
                    key.strip(): (value or "").strip().lstrip("\ufeff")
                    for key, value in row.items()
                }

                if not any(normalized.values()):
                    continue

                series_id = normalized["series_id"]
                period = normalized["period"]

                if not series_id:
                    raise LAUSImportError(
                        f"{source_path.name} line {line_number} has an empty series_id"
                    )

                try:
                    year = int(normalized["year"])
                except ValueError as exc:
                    raise LAUSImportError(
                        f"{source_path.name} line {line_number} "
                        f"has invalid year {normalized['year']!r}"
                    ) from exc

                raw_value = normalized["value"]
                if raw_value in {"", "-"}:
                    value = None
                else:
                    try:
                        value = Decimal(raw_value)
                    except InvalidOperation as exc:
                        raise LAUSImportError(
                            f"{source_path.name} line {line_number} has invalid value {raw_value!r}"
                        ) from exc

                    if not value.is_finite() or value < 0:
                        raise LAUSImportError(
                            f"{source_path.name} line {line_number} "
                            f"has invalid negative or non-finite value"
                        )

                yield LAUSObservation(
                    series_id=series_id,
                    year=year,
                    period=period,
                    value=value,
                    footnote_codes=_parse_footnote_codes(normalized["footnote_codes"]),
                    source_file=source_path.name,
                    source_line=line_number,
                )

    except OSError as exc:
        raise LAUSImportError(f"Cannot read {source_path}: {exc}") from exc


def resolve_laus_geography(area, geographies: dict):
    """Resolve supported BLS area codes to exact Census geography vintages."""
    area_type = area.area_type_code
    area_code = area.area_code

    if area_type not in SUPPORTED_AREA_TYPES:
        return None

    if len(area_code) != 15:
        raise LAUSImportError(f"Unexpected BLS area code length: {area_code}")

    if area_type == "A":
        if not area_code.startswith("ST") or not area_code[4:] == "0" * 11:
            raise LAUSImportError(f"Malformed BLS state area code: {area_code}")
        geography_type = "state"
        geoid = area_code[2:4]

    elif area_type == "F":
        if not area_code.startswith("CN") or not area_code[7:] == "0" * 8:
            raise LAUSImportError(f"Malformed BLS county area code: {area_code}")
        geography_type = "county"
        geoid = area_code[2:7]

    else:
        expected_prefix = "MT" if area_type == "B" else "MC"
        if not area_code.startswith(expected_prefix) or not area_code[9:] == "0" * 6:
            raise LAUSImportError(f"Malformed BLS metro/micro area code: {area_code}")

        geography_type = SUPPORTED_AREA_TYPES[area_type]
        geoid = area_code[4:9]

    if not geoid.isdigit():
        raise LAUSImportError(f"Invalid GEOID in BLS area code: {area_code}")

    vintage = GEOGRAPHY_VINTAGES[geography_type]
    geography = geographies.get((geography_type, geoid, vintage))

    if geography is None:
        return None

    return geography


def _period_dates(year: int, period: str):
    if period == "M13":
        return date(year, 1, 1), date(year, 12, 31), "annual_average"

    if not re.fullmatch(r"M(?:0[1-9]|1[0-2])", period):
        raise LAUSImportError(f"Invalid LAUS observation period: {period}")

    month = int(period[1:])
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)

    return date(year, month, 1), date.fromordinal(next_month.toordinal() - 1), "monthly"


def build_observation_rows(
    observations,
    catalog: LAUSCatalog,
    geographies: dict,
):
    """Build validated database rows and report coverage/duplicate counts."""
    rows = []
    stats = Counter()
    seen = {}

    for observation in observations:
        stats["input_rows"] += 1
        key = (
            observation.series_id,
            observation.year,
            observation.period,
        )
        fingerprint = (
            observation.value,
            observation.footnote_codes,
        )

        if key in seen:
            if seen[key] != fingerprint:
                raise LAUSImportError(
                    f"Conflicting duplicate LAUS observation: {key} in {observation.source_file}"
                )
            stats["identical_duplicates"] += 1
            continue

        seen[key] = fingerprint

        series = catalog.series.get(observation.series_id)
        if series is None:
            stats["unknown_series"] += 1
            continue

        if series.area_type_code not in SUPPORTED_AREA_TYPES:
            stats["unsupported_area_type"] += 1
            continue

        area = catalog.areas[series.area_code]
        geography = resolve_laus_geography(area, geographies)

        if geography is None:
            stats["unmatched_geography"] += 1
            continue

        if observation.period not in catalog.periods:
            raise LAUSImportError(
                f"Unknown period {observation.period} for series {observation.series_id}"
            )

        if not (
            (observation.year, int(observation.period[1:]))
            >= (series.begin_year, int(series.begin_period[1:]))
            and (observation.year, int(observation.period[1:]))
            <= (series.end_year, int(series.end_period[1:]))
        ):
            raise LAUSImportError(
                f"Observation {key} falls outside the catalog's "
                f"series date range for {observation.series_id}"
            )

        unknown_footnotes = set(observation.footnote_codes).difference(catalog.footnotes)
        if unknown_footnotes:
            raise LAUSImportError(
                f"Observation {key} has unknown footnotes: {sorted(unknown_footnotes)}"
            )

        period_start, period_end, period_type = _period_dates(
            observation.year,
            observation.period,
        )

        footnotes = [
            {
                "code": code,
                "text": catalog.footnotes[code].footnote_text,
            }
            for code in observation.footnote_codes
        ]

        rows.append(
            {
                "id": uuid4(),
                "geography_id": geography.id,
                "indicator_code": (f"LAUS_{series.measure_code}_{series.seasonal}"),
                "value": observation.value,
                "unit": MEASURE_UNITS[series.measure_code],
                "period_start": period_start,
                "period_end": period_end,
                "margin_of_error": None,
                "suppression_status": ("not_available" if observation.value is None else None),
                "metadata_json": {
                    "source": "Bureau of Labor Statistics",
                    "series_id": series.series_id,
                    "series_title": series.series_title,
                    "area_code": area.area_code,
                    "area_name": area.area_text,
                    "area_type_code": area.area_type_code,
                    "measure_code": series.measure_code,
                    "measure_name": MEASURE_NAMES[series.measure_code],
                    "seasonal_adjustment": (
                        "seasonally_adjusted"
                        if series.seasonal == "S"
                        else "not_seasonally_adjusted"
                    ),
                    "period_code": observation.period,
                    "period_type": period_type,
                    "footnote_codes": list(observation.footnote_codes),
                    "footnotes": footnotes,
                    "source_file": observation.source_file,
                    "source_line": observation.source_line,
                    "geography_mapping": {
                        "geography_type": geography.geography_type,
                        "geoid": geography.geoid,
                        "vintage": geography.vintage,
                        "boundary_equivalence_verified": False,
                    },
                },
            }
        )
        stats["matched_observations"] += 1
        stats[f"matched_{geography.geography_type}"] += 1

    stats["prepared_rows"] = len(rows)
    return rows, stats


def register_laus_dataset(
    session: Session,
    snapshot_date: date,
    period_start: date | None,
    period_end: date | None,
    source_files: list[str],
):
    """Register a retrieval-date-specific LAUS dataset snapshot."""
    source_values = {
        "code": SOURCE_CODE,
        "name": "Local Area Unemployment Statistics",
        "publisher": "U.S. Bureau of Labor Statistics",
        "base_url": SOURCE_URL,
        "description": (
            "Monthly and annual local labor force, employment, unemployment, and related estimates."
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

    dataset = session.scalar(
        select(Dataset).where(
            Dataset.data_source_id == source.id,
            Dataset.dataset_code == DATASET_CODE,
            Dataset.vintage == snapshot_date.isoformat(),
        )
    )

    dataset_values = {
        "data_source_id": source.id,
        "dataset_code": DATASET_CODE,
        "name": f"LAUS observation snapshot {snapshot_date.isoformat()}",
        "vintage": snapshot_date.isoformat(),
        "geography_type": None,
        "period_start": period_start,
        "period_end": period_end,
        "source_url": SOURCE_URL,
        "coverage_notes": (
            "State-specific BLS files; supported geographies are states, "
            "counties, metropolitan statistical areas, and micropolitan "
            "statistical areas. LAUS estimates are place-of-residence "
            "estimates, not job-location counts or live job vacancies."
        ),
        "metadata_json": {
            "import_method": "bls_laus_importer",
            "snapshot_date": snapshot_date.isoformat(),
            "canonical_source_policy": "state_specific_files_only",
            "source_files": source_files,
            "supported_area_types": list(SUPPORTED_AREA_TYPES),
            "geography_mapping_boundary_equivalence_verified": False,
            "annual_average_period_code": "M13",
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


def main():
    repository_root = Path(__file__).resolve().parents[5]
    default_data_dir = repository_root / "data/reference/bls/laus"

    parser = argparse.ArgumentParser(
        description="Import BLS LAUS observations. Defaults to a dry run."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir,
        help="Directory containing LAUS catalogs and state observation files.",
    )
    parser.add_argument(
        "--snapshot-date",
        type=date.fromisoformat,
        default=date.today(),
        help="Retrieval snapshot date in YYYY-MM-DD format.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write the validated snapshot to PostgreSQL.",
    )
    args = parser.parse_args()

    catalog = load_laus_catalog(args.data_dir)
    data_files = discover_state_data_files(args.data_dir)

    print("Reading state-specific LAUS observation files...")
    observations = []
    for path in data_files:
        batch = list(read_laus_observations(path))
        print(f"  {path.name}: {len(batch):,} rows")
        observations.extend(batch)

    print(f"\nTotal input observations: {len(observations):,}")

    session = get_session_factory()()
    try:
        geographies = {
            (item.geography_type, item.geoid, item.vintage): item
            for item in session.scalars(select(Geography)).all()
        }

        rows, stats = build_observation_rows(
            observations,
            catalog,
            geographies,
        )

        print("\nLAUS import validation")
        print("----------------------")
        for key in (
            "input_rows",
            "prepared_rows",
            "matched_observations",
            "unmatched_geography",
            "unsupported_area_type",
            "unknown_series",
            "identical_duplicates",
        ):
            print(f"{key.replace('_', ' ').title()}: {stats[key]:,}")

        for geography_type in (
            "state",
            "county",
            "metropolitan_statistical_area",
            "micropolitan_statistical_area",
        ):
            print(f"  {geography_type}: {stats[f'matched_{geography_type}']:,} matched")

        if not rows:
            raise LAUSImportError("No LAUS observations matched existing geographies")

        period_start = min(row["period_start"] for row in rows)
        period_end = max(row["period_end"] for row in rows)

        print(f"Observation period: {period_start} through {period_end}")
        print(f"Retrieval snapshot: {args.snapshot_date.isoformat()}")

        if not args.execute:
            print("\nDry run only. No database records have been changed.")
            return

        session.rollback()
        with session.begin():
            dataset = register_laus_dataset(
                session,
                args.snapshot_date,
                period_start,
                period_end,
                [path.name for path in data_files],
            )
            total = upsert_observations(session, dataset, rows)

        print("\nLAUS import completed")
        print("----------------------")
        print(f"Observations inserted or updated: {total:,}")

    finally:
        session.close()


if __name__ == "__main__":
    main()
