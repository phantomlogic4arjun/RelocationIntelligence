"""Parser and validator for the BLS Local Area Unemployment Statistics catalogs."""

import csv
from dataclasses import dataclass
from pathlib import Path

CATALOG_FILES = (
    "la.area",
    "la.area_type",
    "la.series",
    "la.measure",
    "la.period",
    "la.footnote",
)

SEASONAL_CODES = frozenset({"S", "U"})

EXPECTED_HEADERS = {
    "la.area": (
        "area_type_code",
        "area_code",
        "area_text",
        "display_level",
        "selectable",
        "sort_sequence",
    ),
    "la.area_type": ("area_type_code", "areatype_text"),
    "la.series": (
        "series_id",
        "area_type_code",
        "area_code",
        "measure_code",
        "seasonal",
        "srd_code",
        "series_title",
        "footnote_codes",
        "begin_year",
        "begin_period",
        "end_year",
        "end_period",
    ),
    "la.measure": ("measure_code", "measure_text"),
    "la.period": ("period", "period_abbr", "period_name"),
    "la.footnote": ("footnote_code", "footnote_text"),
}


class LAUSSourceError(ValueError):
    """Raised when a BLS LAUS catalog is malformed or inconsistent."""


@dataclass(frozen=True)
class LAUSArea:
    area_type_code: str
    area_code: str
    area_text: str
    display_level: int
    selectable: str
    sort_sequence: int


@dataclass(frozen=True)
class LAUSAreaType:
    area_type_code: str
    areatype_text: str


@dataclass(frozen=True)
class LAUSMeasure:
    measure_code: str
    measure_text: str


@dataclass(frozen=True)
class LAUSPeriod:
    period: str
    period_abbr: str
    period_name: str


@dataclass(frozen=True)
class LAUSFootnote:
    footnote_code: str
    footnote_text: str


@dataclass(frozen=True)
class LAUSSeries:
    series_id: str
    area_type_code: str
    area_code: str
    measure_code: str
    seasonal: str
    srd_code: str
    series_title: str
    footnote_codes: tuple[str, ...]
    begin_year: int
    begin_period: str
    end_year: int
    end_period: str


@dataclass(frozen=True)
class LAUSCatalog:
    areas: dict[str, LAUSArea]
    area_types: dict[str, LAUSAreaType]
    series: dict[str, LAUSSeries]
    measures: dict[str, LAUSMeasure]
    periods: dict[str, LAUSPeriod]
    footnotes: dict[str, LAUSFootnote]


def _read_tsv(path: Path, filename: str) -> list[dict[str, str]]:
    expected = EXPECTED_HEADERS[filename]

    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, delimiter="\t")
            raw_headers = next(reader, None)

            if raw_headers is None:
                raise LAUSSourceError(f"{filename} is empty")

            headers = [value.strip().lstrip("\ufeff") for value in raw_headers]

            if len(headers) != len(set(headers)):
                raise LAUSSourceError(f"{filename} contains duplicate column names")

            missing = set(expected).difference(headers)
            if missing:
                raise LAUSSourceError(f"{filename} is missing columns: {sorted(missing)}")

            rows = []
            for line_number, raw_row in enumerate(reader, start=2):
                if not raw_row or not any(value.strip() for value in raw_row):
                    continue

                if len(raw_row) != len(headers):
                    raise LAUSSourceError(
                        f"{filename} line {line_number} has "
                        f"{len(raw_row)} fields; expected {len(headers)}"
                    )

                rows.append(
                    {
                        header: value.strip().lstrip("\ufeff")
                        for header, value in zip(headers, raw_row, strict=True)
                    }
                )

            return rows
    except OSError as exc:
        raise LAUSSourceError(f"Cannot read {filename}: {exc}") from exc


def _unique_index(rows, key, filename):
    indexed = {}
    for row in rows:
        identifier = row[key]
        if not identifier:
            raise LAUSSourceError(f"{filename} contains an empty {key}")
        if identifier in indexed:
            raise LAUSSourceError(f"{filename} contains duplicate {key}: {identifier}")
        indexed[identifier] = row
    return indexed


def _integer(value, field, filename):
    try:
        return int(value)
    except ValueError as exc:
        raise LAUSSourceError(f"{filename} contains invalid {field}: {value!r}") from exc


def _parse_footnote_codes(value):
    """Split the catalog's compact footnote field into individual codes."""
    if not value:
        return ()

    normalized = value.replace(",", " ").replace(";", " ")
    return tuple(dict.fromkeys(normalized.split()))


def _period_sort_key(year, period, periods):
    if period not in periods:
        raise LAUSSourceError(f"Unknown LAUS period code: {period}")
    return year, int(period[1:])


def load_laus_catalog(directory: str | Path) -> LAUSCatalog:
    """Load all six LAUS catalogs and validate their cross-references."""
    root = Path(directory)
    loaded = {}

    for filename in CATALOG_FILES:
        rows = _read_tsv(root / filename, filename)
        loaded[filename] = rows

    area_type_rows = _unique_index(loaded["la.area_type"], "area_type_code", "la.area_type")
    area_rows = _unique_index(loaded["la.area"], "area_code", "la.area")
    measure_rows = _unique_index(loaded["la.measure"], "measure_code", "la.measure")
    period_rows = _unique_index(loaded["la.period"], "period", "la.period")
    footnote_rows = _unique_index(loaded["la.footnote"], "footnote_code", "la.footnote")
    series_rows = _unique_index(loaded["la.series"], "series_id", "la.series")

    area_types = {code: LAUSAreaType(**row) for code, row in area_type_rows.items()}
    areas = {}

    for code, row in area_rows.items():
        if row["area_type_code"] not in area_types:
            raise LAUSSourceError(
                f"Area {code} references unknown area type {row['area_type_code']}"
            )

        areas[code] = LAUSArea(
            area_type_code=row["area_type_code"],
            area_code=row["area_code"],
            area_text=row["area_text"],
            display_level=_integer(row["display_level"], "display_level", "la.area"),
            selectable=row["selectable"],
            sort_sequence=_integer(row["sort_sequence"], "sort_sequence", "la.area"),
        )

    measures = {code: LAUSMeasure(**row) for code, row in measure_rows.items()}
    periods = {code: LAUSPeriod(**row) for code, row in period_rows.items()}
    footnotes = {code: LAUSFootnote(**row) for code, row in footnote_rows.items()}

    series = {}
    for identifier, row in series_rows.items():
        area_code = row["area_code"]
        area_type_code = row["area_type_code"]
        measure_code = row["measure_code"]
        seasonal = row["seasonal"]

        if area_code not in areas:
            raise LAUSSourceError(f"Series {identifier} references unknown area {area_code}")
        if areas[area_code].area_type_code != area_type_code:
            raise LAUSSourceError(f"Series {identifier} area type does not match its area")
        if measure_code not in measures:
            raise LAUSSourceError(f"Series {identifier} references unknown measure {measure_code}")
        if seasonal not in SEASONAL_CODES:
            raise LAUSSourceError(f"Series {identifier} has unknown seasonal code {seasonal}")

        footnote_codes = _parse_footnote_codes(row["footnote_codes"])
        unknown_footnotes = set(footnote_codes).difference(footnotes)
        if unknown_footnotes:
            raise LAUSSourceError(
                f"Series {identifier} references unknown footnotes: {sorted(unknown_footnotes)}"
            )

        begin_year = _integer(row["begin_year"], "begin_year", "la.series")
        end_year = _integer(row["end_year"], "end_year", "la.series")
        begin_period = row["begin_period"]
        end_period = row["end_period"]

        begin_key = _period_sort_key(begin_year, begin_period, periods)
        end_key = _period_sort_key(end_year, end_period, periods)

        if end_key < begin_key:
            raise LAUSSourceError(f"Series {identifier} ends before it begins")

        series[identifier] = LAUSSeries(
            series_id=identifier,
            area_type_code=area_type_code,
            area_code=area_code,
            measure_code=measure_code,
            seasonal=seasonal,
            srd_code=row["srd_code"],
            series_title=row["series_title"],
            footnote_codes=footnote_codes,
            begin_year=begin_year,
            begin_period=begin_period,
            end_year=end_year,
            end_period=end_period,
        )

    return LAUSCatalog(
        areas=areas,
        area_types=area_types,
        series=series,
        measures=measures,
        periods=periods,
        footnotes=footnotes,
    )
