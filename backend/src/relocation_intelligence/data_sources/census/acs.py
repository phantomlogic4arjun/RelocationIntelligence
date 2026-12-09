from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

ACS_VINTAGE = "2024"
ACS_PERIOD_START = "2020-01-01"
ACS_PERIOD_END = "2024-12-31"

ACS_BASE_URL = "https://api.census.gov/data/2024/acs/acs5"

ACS_SOURCE_CODE = "census_acs"
ACS_DATASET_CODE = "acs_5year_detailed_tables"

SPECIAL_VALUES = {
    "-999999999": "insufficient_sample_cases",
    "-888888888": "not_applicable",
    "-666666666": "estimate_unavailable",
    "-555555555": "controlled_estimate_moe_unavailable",
    "-333333333": "median_open_ended_interval",
    "-222222222": "moe_unavailable",
}

VARIABLES = (
    "B01003_001",
    "B01002_001",
    "B19013_001",
    "B25064_001",
    "B25077_001",
    "B15003_001",
    "B15003_022",
    "B15003_023",
    "B15003_024",
    "B15003_025",
    "B17001_001",
    "B17001_002",
)

API_VARIABLES = (
    "NAME",
    *(f"{variable}E" for variable in VARIABLES),
    *(f"{variable}M" for variable in VARIABLES),
)

GEOGRAPHY_QUERIES = {
    "state": {"for": "state:*"},
    "county": {"for": "county:*", "in": "state:*"},
    "place": {"for": "place:*", "in": "state:*"},
    "metropolitan_statistical_area": {
        "for": "metropolitan statistical area/micropolitan statistical area:*"
    },
}


class ACSSourceError(ValueError):
    """Raised when Census ACS data cannot be retrieved or validated."""


@dataclass(frozen=True)
class ParsedValue:
    value: Decimal | None
    special_status: str | None


@dataclass(frozen=True)
class ACSRecord:
    geography_type: str
    geoid: str
    name: str
    values: dict[str, ParsedValue]


def parse_census_value(raw_value: Any) -> ParsedValue:
    if raw_value is None or raw_value == "":
        return ParsedValue(None, "missing")

    text = str(raw_value).strip()

    if text in SPECIAL_VALUES:
        return ParsedValue(None, SPECIAL_VALUES[text])

    try:
        return ParsedValue(Decimal(text), None)
    except InvalidOperation as exc:
        raise ACSSourceError(f"Invalid Census numeric value: {raw_value!r}") from exc


def build_geoid(geography_type: str, row: dict[str, str]) -> str:
    if geography_type == "state":
        return row["state"]

    if geography_type == "county":
        return row["state"] + row["county"]

    if geography_type == "place":
        return row["state"] + row["place"]

    if geography_type == "metropolitan_statistical_area":
        return row["metropolitan statistical area/micropolitan statistical area"]

    raise ACSSourceError(f"Unsupported ACS geography type: {geography_type}")


def parse_acs_response(
    payload: list[list[str]],
    geography_type: str,
) -> list[ACSRecord]:
    if not isinstance(payload, list) or len(payload) < 2:
        raise ACSSourceError("ACS response contains no data rows")

    headers = payload[0]

    if len(headers) != len(set(headers)):
        raise ACSSourceError("ACS response contains duplicate column names")

    required = {"NAME", *API_VARIABLES[1:]}

    geography_fields = {
        "state": {"state"},
        "county": {"state", "county"},
        "place": {"state", "place"},
        "metropolitan_statistical_area": {
            "metropolitan statistical area/micropolitan statistical area"
        },
    }

    required.update(geography_fields.get(geography_type, set()))

    missing = required.difference(headers)
    if missing:
        raise ACSSourceError(f"ACS response is missing columns: {sorted(missing)}")

    records = []

    for raw_row in payload[1:]:
        if len(raw_row) != len(headers):
            raise ACSSourceError("ACS response contains a malformed data row")

        row = dict(zip(headers, raw_row, strict=True))

        values = {variable: parse_census_value(row[f"{variable}E"]) for variable in VARIABLES}

        for variable in VARIABLES:
            moe = parse_census_value(row[f"{variable}M"])
            estimate = values[variable]

            if moe.special_status and estimate.special_status is None:
                values[f"{variable}_MOE"] = moe
            else:
                values[f"{variable}_MOE"] = moe

        records.append(
            ACSRecord(
                geography_type=geography_type,
                geoid=build_geoid(geography_type, row),
                name=row["NAME"],
                values=values,
            )
        )

    return records


def fetch_acs_records(
    client: httpx.Client,
    api_key: str,
    geography_type: str,
) -> list[ACSRecord]:
    if not api_key.strip():
        raise ACSSourceError("CENSUS_API_KEY is not configured")

    geography = GEOGRAPHY_QUERIES.get(geography_type)

    if geography is None:
        raise ACSSourceError(f"Unsupported ACS geography type: {geography_type}")

    params = {
        "get": ",".join(API_VARIABLES),
        **geography,
        "key": api_key.strip(),
    }

    try:
        response = client.get(ACS_BASE_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ACSSourceError(f"ACS API request failed for {geography_type}: {exc}") from exc

    if isinstance(payload, dict):
        raise ACSSourceError(f"ACS API returned an error: {payload}")

    return parse_acs_response(payload, geography_type)
