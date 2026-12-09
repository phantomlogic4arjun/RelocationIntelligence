"""Parser for NOAA nClimDiv monthly county climate data."""

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

TEMPERATURE_ELEMENT = "02"
PRECIPITATION_ELEMENT = "01"

TEMPERATURE_MISSING = "-99.90"
PRECIPITATION_MISSING = "-9.99"

MONTHS = tuple(range(1, 13))
RECORD_LENGTH = 98

FILES = {
    "temperature": "climdiv-tmpccy-v1.0.0-20261105",
    "precipitation": "climdiv-pcpncy-v1.0.0-20261105",
}

ELEMENTS = {
    TEMPERATURE_ELEMENT: {
        "indicator_code": "NOAA_TMPCCY",
        "unit": "degrees_fahrenheit",
        "missing_value": TEMPERATURE_MISSING,
    },
    PRECIPITATION_ELEMENT: {
        "indicator_code": "NOAA_PCPNCY",
        "unit": "inches",
        "missing_value": PRECIPITATION_MISSING,
    },
}

# NOAA state codes differ from Census state FIPS codes.
NOAA_STATE_TO_FIPS = {
    "01": "01",
    "02": "04",
    "03": "05",
    "04": "06",
    "05": "08",
    "06": "09",
    "07": "10",
    "08": "12",
    "09": "13",
    "10": "16",
    "11": "17",
    "12": "18",
    "13": "19",
    "14": "20",
    "15": "21",
    "16": "22",
    "17": "23",
    "18": "24",
    "19": "25",
    "20": "26",
    "21": "27",
    "22": "28",
    "23": "29",
    "24": "30",
    "25": "31",
    "26": "32",
    "27": "33",
    "28": "34",
    "29": "35",
    "30": "36",
    "31": "37",
    "32": "38",
    "33": "39",
    "34": "40",
    "35": "41",
    "36": "42",
    "37": "44",
    "38": "45",
    "39": "46",
    "40": "47",
    "41": "48",
    "42": "49",
    "43": "50",
    "44": "51",
    "45": "53",
    "46": "54",
    "47": "55",
    "48": "56",
    "49": "15",
    "50": "02",
}


class NClimDivSourceError(ValueError):
    """Raised when NOAA nClimDiv data is malformed or inconsistent."""


@dataclass(frozen=True)
class NClimDivRecord:
    state_fips: str
    county_fips: str
    geoid: str
    element_code: str
    year: int
    values: tuple[Decimal | None, ...]


def parse_nclimdiv_record(
    line: str,
    expected_element: str,
    line_number: int = 1,
) -> NClimDivRecord:
    """Parse one fixed-width county-year record."""
    record = line.rstrip("\r\n")

    if len(record) != RECORD_LENGTH:
        raise NClimDivSourceError(
            f"Line {line_number}: expected {RECORD_LENGTH} characters, received {len(record)}"
        )

    noaa_state_code = record[0:2]
    county_fips = record[2:5]
    element_code = record[5:7]
    year_text = record[7:11]

    if noaa_state_code not in NOAA_STATE_TO_FIPS:
        raise NClimDivSourceError(
            f"Line {line_number}: unknown NOAA state code {noaa_state_code!r}"
        )

    if not county_fips.isdigit():
        raise NClimDivSourceError(f"Line {line_number}: invalid county code {county_fips!r}")

    if element_code != expected_element or element_code not in ELEMENTS:
        raise NClimDivSourceError(
            f"Line {line_number}: expected element {expected_element}, received {element_code}"
        )

    if not year_text.isdigit():
        raise NClimDivSourceError(f"Line {line_number}: invalid year {year_text!r}")

    year = int(year_text)
    if not 1895 <= year <= 2100:
        raise NClimDivSourceError(f"Line {line_number}: year outside supported range: {year}")

    missing_value = ELEMENTS[element_code]["missing_value"]
    values = []

    for month in MONTHS:
        start = 11 + (month - 1) * 7
        raw_value = record[start : start + 7].strip()

        if not raw_value:
            raise NClimDivSourceError(f"Line {line_number}: missing field for month {month}")

        if raw_value == missing_value:
            values.append(None)
            continue

        try:
            values.append(Decimal(raw_value))
        except InvalidOperation as exc:
            raise NClimDivSourceError(
                f"Line {line_number}: invalid value {raw_value!r} for month {month}"
            ) from exc

    state_fips = NOAA_STATE_TO_FIPS[noaa_state_code]

    return NClimDivRecord(
        state_fips=state_fips,
        county_fips=county_fips,
        geoid=state_fips + county_fips,
        element_code=element_code,
        year=year,
        values=tuple(values),
    )


def iter_nclimdiv_records(
    path: str | Path,
    expected_element: str,
) -> Iterator[NClimDivRecord]:
    """Stream validated county-year records from an nClimDiv file."""
    if expected_element not in ELEMENTS:
        raise NClimDivSourceError(f"Unsupported NOAA element code: {expected_element}")

    source_path = Path(path)

    try:
        with source_path.open(encoding="ascii") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue

                yield parse_nclimdiv_record(
                    line,
                    expected_element,
                    line_number,
                )
    except OSError as exc:
        raise NClimDivSourceError(f"Cannot read NOAA file {source_path}: {exc}") from exc
