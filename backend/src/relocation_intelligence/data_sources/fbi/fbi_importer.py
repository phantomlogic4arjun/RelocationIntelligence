"""Import monthly FBI Crime Data Explorer agency observations."""

import argparse
import calendar
from collections import Counter
from datetime import date, datetime
from decimal import Decimal

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relocation_intelligence.config.settings import get_settings
from relocation_intelligence.infrastructure.database.models import (
    Dataset,
    DataSource,
    Geography,
    IndicatorObservation,
)
from relocation_intelligence.infrastructure.database.session import (
    get_session_factory,
)

API_BASE = "https://api.usa.gov/crime/fbi/cde"
SOURCE_CODE = "fbi_cde"
DATASET_CODE = "fbi_cde_agency_monthly_violent_crime"
SOURCE_URL = "https://cde.ucr.cjis.gov/"
CATEGORY = "violent-crime"
GEOGRAPHY_TYPE = "law_enforcement_agency"
VINTAGE = "2026-11"
BATCH_SIZE = 1000

INDICATORS = {
    "count": ("FBI_VIOLENT_CRIME_COUNT", "offenses"),
    "rate": ("FBI_VIOLENT_CRIME_RATE", "offenses_per_100000"),
    "population": ("FBI_VIOLENT_CRIME_POPULATION", "people"),
    "participated_population": (
        "FBI_VIOLENT_CRIME_PARTICIPATED_POPULATION",
        "people",
    ),
}


class FBIImportError(ValueError):
    """Raised when FBI API data cannot be safely imported."""


def get_client() -> httpx.Client:
    api_key = get_settings().fbi_api_key

    if not api_key:
        raise FBIImportError("FBI_API_KEY is missing. Configure it in the backend .env file.")

    return httpx.Client(
        base_url=API_BASE,
        headers={"X-Api-Key": api_key},
        timeout=60,
    )


def fetch_agencies(client: httpx.Client, state: str) -> list[dict]:
    response = client.get(f"/agency/byStateAbbr/{state}")
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, dict):
        raise FBIImportError(f"Unexpected agency response for {state}")

    agencies = []

    for county, county_agencies in payload.items():
        if not isinstance(county_agencies, list):
            continue

        for agency in county_agencies:
            if not isinstance(agency, dict):
                continue

            normalized = dict(agency)
            normalized.setdefault("counties", county)
            agencies.append(normalized)

    return agencies


def fetch_summary(
    client: httpx.Client,
    ori: str,
    from_month: str,
    to_month: str,
) -> dict:
    response = client.get(
        f"/summarized/agency/{ori}/{CATEGORY}",
        params={"from": from_month, "to": to_month},
    )
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, dict) or "offenses" not in payload:
        raise FBIImportError(f"Unexpected summary response for agency {ori}")

    return payload


def decimal_value(value) -> Decimal | None:
    if value is None or value == "":
        return None

    return Decimal(str(value))


def parse_month(label: str) -> tuple[date, date]:
    try:
        parsed = datetime.strptime(label, "%m-%Y")
    except ValueError as exc:
        raise FBIImportError(f"Unrecognized FBI month label: {label!r}") from exc

    start = date(parsed.year, parsed.month, 1)
    end = date(
        parsed.year,
        parsed.month,
        calendar.monthrange(parsed.year, parsed.month)[1],
    )
    return start, end


def series_value(series: dict, name: str, month: str):
    values = series.get(name, {})
    if not isinstance(values, dict):
        return None
    return decimal_value(values.get(month))


def agency_monthly_rows(
    agency: dict,
    summary: dict,
    geography_id,
) -> tuple[list[dict], Counter]:
    agency_name = agency["agency_name"]
    offenses_name = f"{agency_name} Offenses"

    offenses = summary.get("offenses", {})
    actuals = offenses.get("actuals", {})
    rates = offenses.get("rates", {})
    populations = summary.get("populations", {})
    population_series = populations.get("population", {})
    participated_series = populations.get("participated_population", {})

    months = set()

    for series in (
        actuals.get(offenses_name, {}),
        rates.get(offenses_name, {}),
        population_series.get(agency_name, {}),
        participated_series.get(agency_name, {}),
    ):
        if isinstance(series, dict):
            months.update(series)

    rows = []
    stats = Counter()

    for month in sorted(months, key=lambda value: parse_month(value)[0]):
        period_start, period_end = parse_month(month)

        values = {
            "count": series_value(actuals, offenses_name, month),
            "rate": series_value(rates, offenses_name, month),
            "population": series_value(population_series, agency_name, month),
            "participated_population": series_value(
                participated_series,
                agency_name,
                month,
            ),
        }

        for measure, value in values.items():
            indicator_code, unit = INDICATORS[measure]

            if value is None:
                stats[f"missing_{measure}"] += 1
            else:
                stats[f"available_{measure}"] += 1

            rows.append(
                {
                    "geography_id": geography_id,
                    "indicator_code": indicator_code,
                    "value": value,
                    "unit": unit,
                    "period_start": period_start,
                    "period_end": period_end,
                    "suppression_status": ("missing" if value is None else None),
                    "metadata_json": {
                        "source_month_label": month,
                        "crime_category": CATEGORY,
                    },
                }
            )

    stats["monthly_periods"] = len(months)
    stats["observations"] = len(rows)
    return rows, stats


def register_source_and_dataset(
    session: Session,
    from_month: str,
    to_month: str,
) -> Dataset:
    source_values = {
        "code": SOURCE_CODE,
        "name": "FBI Crime Data Explorer",
        "publisher": "Federal Bureau of Investigation",
        "base_url": API_BASE,
        "description": (
            "Monthly agency-level crime counts, rates, population, "
            "and participating population from the FBI Crime Data Explorer."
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

    start, _ = parse_month(from_month)
    _, end = parse_month(to_month)

    dataset_values = {
        "data_source_id": source.id,
        "dataset_code": DATASET_CODE,
        "name": "FBI Monthly Agency Violent Crime",
        "vintage": VINTAGE,
        "geography_type": GEOGRAPHY_TYPE,
        "period_start": start,
        "period_end": end,
        "source_url": SOURCE_URL,
        "coverage_notes": (
            "Agency-reported monthly violent crime. Agency county associations "
            "are source metadata and do not establish exclusive county coverage. "
            "Missing observations are not interpreted as zero. Reporting "
            "participation varies by agency and month."
        ),
        "metadata_json": {
            "category": CATEGORY,
            "frequency": "monthly",
            "geography_type": GEOGRAPHY_TYPE,
            "api_endpoint": "/summarized/agency/{ori}/violent-crime",
            "indicators": {code: {"unit": unit} for code, unit in INDICATORS.values()},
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


def register_agency(
    session: Session,
    agency: dict,
) -> Geography:
    ori = agency.get("ori")
    name = agency.get("agency_name")

    if not ori or not name:
        raise FBIImportError("Agency record is missing ORI or agency name")

    geography = session.scalar(
        select(Geography).where(
            Geography.geography_type == GEOGRAPHY_TYPE,
            Geography.geoid == ori,
            Geography.vintage == VINTAGE,
        )
    )

    metadata = {
        "ori": ori,
        "agency_type_name": agency.get("agency_type_name"),
        "counties": agency.get("counties"),
        "state_abbr": agency.get("state_abbr"),
        "state_name": agency.get("state_name"),
        "is_nibrs": agency.get("is_nibrs"),
        "nibrs_start_date": agency.get("nibrs_start_date"),
    }

    values = {
        "name": name,
        "geography_type": GEOGRAPHY_TYPE,
        "geoid": ori,
        "vintage": VINTAGE,
        "latitude": decimal_value(agency.get("latitude")),
        "longitude": decimal_value(agency.get("longitude")),
        "metadata_json": metadata,
    }

    if geography is None:
        geography = Geography(**values)
        session.add(geography)
        session.flush()
    else:
        for field, value in values.items():
            setattr(geography, field, value)

    return geography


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


def import_state(
    session: Session,
    client: httpx.Client,
    state: str,
    from_month: str,
    to_month: str,
    limit: int | None,
    offset: int,
    execute: bool,
) -> Counter:
    agencies = fetch_agencies(client, state)
    agencies = sorted(agencies, key=lambda item: item.get("ori", ""))

    agencies = agencies[offset:]
    if limit is not None:
        agencies = agencies[:limit]

    print(f"Agencies selected for {state}: {len(agencies):,}")

    stats = Counter()
    batch = []
    dataset = None

    if execute:
        dataset = register_source_and_dataset(session, from_month, to_month)

    for index, agency in enumerate(agencies, start=1):
        ori = agency.get("ori")
        name = agency.get("agency_name", "Unknown agency")

        if not ori or not name:
            stats["invalid_agencies"] += 1
            continue

        print(f"[{index}/{len(agencies)}] {name} ({ori})")

        summary = fetch_summary(client, ori, from_month, to_month)

        if execute:
            geography = register_agency(session, agency)
            rows, agency_stats = agency_monthly_rows(
                agency,
                summary,
                geography.id,
            )
            batch.extend({"dataset_id": dataset.id, **row} for row in rows)

            if len(batch) >= BATCH_SIZE:
                stats["written_observations"] += flush_batch(
                    session,
                    dataset.id,
                    batch,
                )
                batch.clear()
        else:
            rows, agency_stats = agency_monthly_rows(
                agency,
                summary,
                None,
            )

        stats["agencies_processed"] += 1
        stats.update(agency_stats)

    if execute and batch:
        stats["written_observations"] += flush_batch(
            session,
            dataset.id,
            batch,
        )

    return stats


def main():
    parser = argparse.ArgumentParser(
        description="Import FBI monthly agency violent-crime observations."
    )
    parser.add_argument("--state", default="PA", help="Two-letter state abbreviation.")
    parser.add_argument(
        "--from-month",
        default="01-2020",
        help="First month in MM-YYYY format.",
    )
    parser.add_argument(
        "--to-month",
        default="12-2024",
        help="Last month in MM-YYYY format.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of agencies to process.",
    )

    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Number of agencies to skip after sorting.",
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Write agencies and observations to PostgreSQL.",
    )
    args = parser.parse_args()

    if args.offset < 0:
        parser.error("--offset must be zero or greater")

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be greater than zero")

    parse_month(args.from_month)
    parse_month(args.to_month)

    if datetime.strptime(args.from_month, "%m-%Y") > datetime.strptime(
        args.to_month,
        "%m-%Y",
    ):
        parser.error("--from-month must not be later than --to-month")

    session = get_session_factory()()

    try:
        with get_client() as client:
            print(f"State: {args.state.upper()}")
            print(f"Period: {args.from_month} through {args.to_month}")
            print(f"Import mode: {'EXECUTE' if args.execute else 'DRY RUN'}")

            if args.execute:
                session.rollback()
                with session.begin():
                    stats = import_state(
                        session,
                        client,
                        args.state.upper(),
                        args.from_month,
                        args.to_month,
                        args.limit,
                        args.offset,
                        True,
                    )
            else:
                stats = import_state(
                    session,
                    client,
                    args.state.upper(),
                    args.from_month,
                    args.to_month,
                    args.limit,
                    args.offset,
                    False,
                )

            print("\nFBI import statistics")
            for key, value in sorted(stats.items()):
                print(f"{key.replace('_', ' ').title()}: {value:,}")

            if args.execute:
                print("\nFBI import transaction committed successfully.")
            else:
                print("\nDry run only. No database records have been changed.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
